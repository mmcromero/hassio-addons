"""Home Assistant packaging glue for restricted and time-limited admin profiles."""
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from admin_access import (
    AdminAccessError,
    matches_local_lease,
    read_local_state,
    remote_disable,
    remote_enable,
    remote_status,
    remove_local_state,
    supervisor_set_admin_access,
    validate_duration,
    write_local_state,
)
from ssh_start import HOME
from universal_http import launch_http, read_token

DATA = Path("/data")
CFG = Path("/config")
SSH = HOME / ".ssh"
STATE = DATA / "admin-lease.json"
UID = 10001
POLL_SECONDS = 5
os.umask(0o077)
_stop_requested = False


def fail(message):
    raise SystemExit("SSH MCP: " + message)


def own_directory(path):
    path.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        fail("Invalid private directory")
    os.chown(path, UID, UID)
    path.chmod(0o700)


def own_file(path, content):
    if path.is_symlink():
        fail("Unexpected symlink")
    path.write_text(content)
    os.chown(path, UID, UID)
    path.chmod(0o600)


def run_checked(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def read_options():
    return json.loads((DATA / "options.json").read_text())


def supervisor_disable_admin():
    try:
        supervisor_set_admin_access(False)
        print("SSH MCP ADMIN_ACCESS_OPTION=DISABLED", flush=True)
        return True
    except AdminAccessError as exc:
        print("SSH MCP ADMIN_ACCESS_OPTION_UPDATE=FAILED code=" + str(exc), flush=True)
        return False


def mark_state(status, lease=None):
    write_local_state(STATE, status, lease)


def revoke_remote(host):
    result = remote_disable(host, SSH / "config")
    print("SSH MCP ADMIN_LEASE=REVOKED", flush=True)
    return result


def prepare_profile(opts, host):
    """Return (admin_enabled, blocked_until_user_toggles_off)."""
    requested = bool(opts.get("admin_access", False))
    try:
        local = read_local_state(STATE)
    except AdminAccessError as exc:
        try:
            remote_disable(host, SSH / "config")
        except AdminAccessError:
            pass
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=LOCAL_STATE_UNTRUSTED code=" + str(exc), flush=True)
        return False, True

    if not requested:
        try:
            remote = remote_status(host, SSH / "config")
            if remote.get("status") == "active":
                revoke_remote(host)
        except AdminAccessError as exc:
            print("SSH MCP ADMIN_LEASE=STATUS_UNAVAILABLE code=" + str(exc), flush=True)
        remove_local_state(STATE)
        return False, False

    if local is not None:
        if local.get("status") in {"expired", "revoked"}:
            supervisor_disable_admin()
            return False, True
        try:
            remote = remote_status(host, SSH / "config")
        except AdminAccessError as exc:
            mark_state("expired")
            supervisor_disable_admin()
            print("SSH MCP ADMIN_LEASE=FAIL_CLOSED code=" + str(exc), flush=True)
            return False, True
        if matches_local_lease(local, remote):
            print("SSH MCP ADMIN_LEASE=RESUMED expires_at=" + str(local["expires_at"]), flush=True)
            return True, False
        mark_state("expired")
        try:
            if remote.get("status") == "active":
                revoke_remote(host)
        except AdminAccessError:
            pass
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=EXPIRED_OR_MISMATCH", flush=True)
        return False, True

    # No local receipt means this is not a resumable lease. An active remote
    # lease is orphaned and must be revoked rather than silently extended.
    try:
        remote = remote_status(host, SSH / "config")
    except AdminAccessError as exc:
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=FAIL_CLOSED code=" + str(exc), flush=True)
        return False, True
    if remote.get("status") == "active":
        try:
            revoke_remote(host)
        except AdminAccessError:
            pass
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=ORPHAN_REVOKED", flush=True)
        return False, True

    try:
        duration = validate_duration(opts.get("admin_access_duration", 30))
        lease = remote_enable(host, SSH / "config", duration)
        mark_state("active", lease)
        print("SSH MCP ADMIN_LEASE=ACTIVE duration_minutes=" + str(duration)
              + " expires_at=" + str(lease["expires_at"]), flush=True)
        return True, False
    except AdminAccessError as exc:
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=ACTIVATION_FAILED code=" + str(exc), flush=True)
        return False, True


def launch_tunnel(binary, tunnel_id, admin_enabled):
    profile = "admin" if admin_enabled else "restricted"
    args = [
        binary,
        "run",
        "--control-plane.api-key=file:/config/tunnel-api-key",
        "--control-plane.tunnel-id=" + tunnel_id,
        "--mcp.command=/usr/bin/python3 /opt/ssh-mcp/ssh_start.py --profile=" + profile,
        "--health.listen-addr=127.0.0.1:0",
    ]
    return subprocess.Popen(
        args,
        env={"PATH": "/usr/local/bin:/usr/bin:/bin:/sbin", "HOME": "/data"},
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )


def stop_tunnel(proc):
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=8)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


def handle_signal(signum, _frame):
    global _stop_requested
    _stop_requested = True


def setup_ssh(opts, *, universal=False):
    own_directory(HOME)
    own_directory(SSH)
    key = SSH / "id_ed25519"
    if key.is_symlink():
        fail("Invalid private key")
    if not key.exists():
        if universal:
            fail("Existing dedicated SSH key required; do not generate another")
        run_checked([
            "/sbin/su-exec", "10001:10001", "ssh-keygen", "-q", "-t", "ed25519",
            "-N", "", "-C", "ha-ssh-mcp", "-f", str(key),
        ])
    key.chmod(0o600)
    if key.stat().st_uid != UID:
        fail("Unexpected SSH key owner")
    public = key.with_suffix(".pub")
    print("SSH PUBLIC KEY (not secret): " + public.read_text().strip(), flush=True)

    ip = ipaddress.IPv4Address(opts["host"])
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
    if not any(ip in ipaddress.IPv4Network(n) for n in networks):
        fail("Host must use a private IPv4 or Tailscale address")
    user = opts["ssh_user"]
    port = int(opts["ssh_port"])
    tunnel_id = opts["tunnel_id"]
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user) or user == "root" or not 1 <= port <= 65535:
        fail("Dedicated non-root account and valid port required")
    if not universal and not re.fullmatch(r"tunnel_[a-zA-Z0-9]+", tunnel_id):
        fail("Dedicated tunnel ID required")
    trusted = CFG / "known_hosts"
    secret = CFG / "tunnel-api-key"
    if not trusted.is_file() or trusted.is_symlink():
        fail("Verified SSH host key file required")
    if not universal:
        if not secret.is_file() or secret.is_symlink():
            fail("Dedicated tunnel runtime credential file required")
        info = secret.stat()
        if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077 or info.st_size == 0:
            fail("Runtime credential must be root-owned and mode 0600 (or stricter)")
    target = str(ip) if port == 22 else f"[{ip}]:{port}"
    run_checked(
        ["ssh-keygen", "-F", target, "-f", str(trusted)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    own_file(SSH / "known_hosts", trusted.read_text())
    own_file(
        SSH / "config",
        f"Host {ip}\n  HostName {ip}\n  User {user}\n  Port {port}\n  IdentityFile {key}\n",
    )
    (DATA / "allowed-host").write_text(f"{ip}/32\n")
    return str(ip), tunnel_id


def main():
    global _stop_requested
    opts = read_options()
    run_checked(["timeout", "60", "/usr/bin/python3", "/opt/ssh-mcp/smoke.py"])
    run_checked(["timeout", "60", "/usr/bin/python3", "-m", "unittest",
                 "-v", "test_admin_access"], cwd="/opt/ssh-mcp")
    if opts.get("mode") == "qualification":
        print("READY FOR CONFIGURATION: no tunnel, no remote connection, no listening port", flush=True)
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
        while not _stop_requested:
            signal.pause()
        return 0
    if opts.get("mode") == "universal":
        if opts.get("admin_access", False):
            fail("Universal mode allows only the restricted profile")
        token = read_token(CFG / "universal-http-token")
        host, _ = setup_ssh(opts, universal=True)
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
        proc = launch_http(host, token)
        try:
            while not _stop_requested:
                if proc.poll() is not None:
                    return int(proc.returncode or 0)
                time.sleep(0.5)
        finally:
            stop_tunnel(proc)
        return 0
    if opts.get("mode") != "active":
        fail("Unknown mode")

    host, tunnel_id = setup_ssh(opts)
    binary = "/usr/local/bin/tunnel-client"
    profile, blocked = prepare_profile(opts, host)
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    proc = launch_tunnel(binary, tunnel_id, profile)
    last_status_check = 0.0
    last_options_check = 0.0

    while not _stop_requested:
        if proc.poll() is not None:
            if profile:
                try:
                    revoke_remote(host)
                except AdminAccessError:
                    pass
                mark_state("revoked")
                supervisor_disable_admin()
            return int(proc.returncode or 0)

        now = time.monotonic()
        if now - last_options_check >= POLL_SECONDS:
            last_options_check = now
            try:
                current = read_options()
            except (OSError, ValueError):
                current = opts
            requested = bool(current.get("admin_access", False))
            if profile and not requested:
                try:
                    revoke_remote(host)
                    remove_local_state(STATE)
                except AdminAccessError:
                    mark_state("revoked")
                stop_tunnel(proc)
                profile = False
                blocked = False
                proc = launch_tunnel(binary, tunnel_id, False)
                last_status_check = 0.0
                continue
            if not profile and not requested:
                blocked = False
                try:
                    remove_local_state(STATE)
                except AdminAccessError as exc:
                    print("SSH MCP ADMIN_LOCAL_STATE=FAILED code=" + str(exc), flush=True)
            if not profile and requested and not blocked:
                profile, blocked = prepare_profile(current, host)
                if profile:
                    stop_tunnel(proc)
                    proc = launch_tunnel(binary, tunnel_id, True)
                    last_status_check = 0.0
                    continue

        if profile and now - last_status_check >= POLL_SECONDS:
            last_status_check = now
            try:
                local = read_local_state(STATE)
                remote = remote_status(host, SSH / "config")
                if not matches_local_lease(local, remote):
                    raise AdminAccessError("admin_lease_expired_or_changed")
            except AdminAccessError as exc:
                try:
                    remote_disable(host, SSH / "config")
                except AdminAccessError:
                    pass
                mark_state("expired")
                supervisor_disable_admin()
                print("SSH MCP ADMIN_LEASE=EXPIRED code=" + str(exc), flush=True)
                stop_tunnel(proc)
                profile = False
                blocked = True
                proc = launch_tunnel(binary, tunnel_id, False)
                continue

        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass

    # Graceful add-on stop/restart: revoke now, but keep a receipt so a
    # restart with admin_access still true cannot silently create a new lease.
    if profile:
        try:
            revoke_remote(host)
            mark_state("revoked")
        except AdminAccessError:
            mark_state("revoked")
    else:
        try:
            current = read_options()
            if not current.get("admin_access", False):
                remove_local_state(STATE)
        except (OSError, ValueError, AdminAccessError):
            pass
    stop_tunnel(proc)
    return 0


if __name__ == "__main__":
    sys.exit(main())

