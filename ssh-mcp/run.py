"""Home Assistant add-on entrypoint with fail-closed temporary admin lease handling."""
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from admin_access import (
    AdminAccessError, duration_minutes, enable_command, lease_matches,
    pending_state, parse_remote_status, read_state, remove_state,
    supervisor_post, write_state,
)
from ssh_start import HOME

DATA = Path("/data")
CFG = Path("/config")
SSH = HOME / ".ssh"
LEASE_FILE = DATA / "admin-access" / "lease.json"
PROFILE_FILE = DATA / "ssh-profile.json"
UID = 10001
GID = 10001
TUNNEL = "/usr/local/bin/tunnel-client"
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
STOP = threading.Event()
ACTIVE_LEASE = None
os.umask(0o077)


def log(message):
    print("SSH MCP: " + message, flush=True)


def fail(message):
    raise SystemExit("SSH MCP: " + message)


def own_directory(path):
    path.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        fail("invalid_private_directory")
    os.chown(path, UID, GID)
    path.chmod(0o700)


def own_file(path, content):
    if path.is_symlink():
        fail("unexpected_symlink")
    path.write_text(content)
    os.chown(path, UID, GID)
    path.chmod(0o600)


def write_profile(profile, expires_at=None):
    payload = {"schema": 1, "profile": profile}
    if profile == "admin":
        payload["expires_at"] = int(expires_at or 0)
    fd, temporary = tempfile.mkstemp(prefix=".ssh-profile-", dir=str(DATA))
    try:
        os.fchmod(fd, 0o600)
        os.fchown(fd, 0, 0)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, PROFILE_FILE)
    finally:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def set_admin_option_false():
    # /addons/self/options is the add-on's scoped Supervisor endpoint.
    # It does not require hassio_api or broader Supervisor permissions.
    try:
        supervisor_post(
            "/addons/self/options",
            {"options": {"admin_access": False}},
            SUPERVISOR_TOKEN,
        )
        log("ADMIN_ACCESS_OPTION_RESET=PASS")
        return True
    except AdminAccessError:
        log("ADMIN_ACCESS_OPTION_RESET=PENDING")
        return False


def remote_admin_command(host, command):
    env = {
        "HOME": str(HOME),
        "USER": "sshmcp",
        "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin",
    }
    ssh = [
        "/sbin/su-exec", f"{UID}:{GID}", "/usr/bin/ssh",
        "-F", str(SSH / "config"),
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes",
        "-o", f"UserKnownHostsFile={SSH / 'known_hosts'}",
        "-o", "ConnectTimeout=8",
        "-o", "ServerAliveInterval=5",
        host, command,
    ]
    try:
        result = subprocess.run(
            ssh, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdminAccessError("remote_admin_command_unavailable") from exc
    if result.returncode != 0:
        raise AdminAccessError("remote_admin_command_rejected")
    return parse_remote_status(result.stdout)


def remote_disable(host):
    try:
        state = remote_admin_command(host, "ssh-mcp-admin-disable")
        return state.get("state") == "inactive"
    except AdminAccessError:
        return False


def mark_expired(duration, reason):
    write_state(LEASE_FILE, {
        "schema": 1,
        "state": "expired",
        "duration_minutes": int(duration),
        "reason": reason,
        "recorded_at": int(time.time()),
    })


def prepare_admin_access(host, enabled, duration):
    duration = duration_minutes(duration)
    try:
        local = read_state(LEASE_FILE)
    except AdminAccessError:
        remote_disable(host)
        mark_expired(duration, "untrusted_local_state")
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_UNTRUSTED_STATE")
        return None

    now = int(time.time())
    if not enabled:
        if local and local.get("state") in ("pending", "active", "revocation_pending"):
            if remote_disable(host):
                remove_state(LEASE_FILE)
                log("ADMIN_ACCESS_REVOKE=PASS")
            else:
                write_state(LEASE_FILE, {
                    "schema": 1, "state": "revocation_pending",
                    "recorded_at": now,
                    "duration_minutes": local.get("duration_minutes", duration),
                })
                log("ADMIN_ACCESS_REVOKE=PENDING")
        elif local and local.get("state") == "expired":
            remove_state(LEASE_FILE)
        write_profile("restricted")
        return None

    if local and local.get("state") in ("expired", "revocation_pending"):
        remote_disable(host)
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_STALE_STATE")
        return None

    if local is None:
        try:
            remote = remote_admin_command(host, "ssh-mcp-admin-status")
        except AdminAccessError:
            mark_expired(duration, "remote_helper_unavailable")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_REMOTE_HELPER")
            return None
        if remote.get("state") == "active":
            remote_disable(host)
            mark_expired(duration, "unknown_remote_lease")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_UNKNOWN_LEASE")
            return None
        local = pending_state(duration, now)
        write_state(LEASE_FILE, local)
        try:
            remote = remote_admin_command(host, enable_command(duration))
        except AdminAccessError:
            remote_disable(host)
            mark_expired(duration, "activation_failed")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_ACTIVATION")
            return None
        if not lease_matches(local, remote, int(time.time())):
            remote_disable(host)
            mark_expired(duration, "activation_receipt_mismatch")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_RECEIPT")
            return None
        active = dict(remote)
        write_state(LEASE_FILE, active)
        write_profile("admin", active["expires_at"])
        log("ADMIN_ACCESS=ACTIVE expires_at=" + str(active["expires_at"]))
        return active

    if local.get("state") == "pending":
        try:
            remote = remote_admin_command(host, "ssh-mcp-admin-status")
        except AdminAccessError:
            remote_disable(host)
            mark_expired(duration, "pending_status_unavailable")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_PENDING_STATUS")
            return None
        if lease_matches(local, remote, int(time.time())):
            active = dict(remote)
            write_state(LEASE_FILE, active)
            write_profile("admin", active["expires_at"])
            log("ADMIN_ACCESS=RESUMED expires_at=" + str(active["expires_at"]))
            return active
        remote_disable(host)
        mark_expired(duration, "pending_receipt_mismatch")
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_PENDING_MISMATCH")
        return None

    if local.get("state") == "active":
        if int(local.get("expires_at", 0)) <= now:
            remote_disable(host)
            mark_expired(duration, "lease_expired")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=EXPIRED")
            return None
        try:
            remote = remote_admin_command(host, "ssh-mcp-admin-status")
        except AdminAccessError:
            remote_disable(host)
            mark_expired(duration, "resume_status_unavailable")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_RESUME_STATUS")
            return None
        if lease_matches(local, remote, now):
            write_profile("admin", local["expires_at"])
            log("ADMIN_ACCESS=RESUMED expires_at=" + str(local["expires_at"]))
            return local
        remote_disable(host)
        mark_expired(duration, "lease_mismatch")
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_LEASE_MISMATCH")
        return None

    mark_expired(duration, "invalid_local_state")
    remote_disable(host)
    set_admin_option_false()
    write_profile("restricted")
    log("ADMIN_ACCESS=DENIED_INVALID_STATE")
    return None


def make_tunnel_args(tunnel_id):
    binary = TUNNEL
    return [
        binary, "run",
        "--control-plane.api-key=file:/config/tunnel-api-key",
        "--control-plane.tunnel-id=" + tunnel_id,
        "--mcp.command=/usr/bin/python3 /opt/ssh-mcp/ssh_start.py",
        "--health.listen-addr=127.0.0.1:0",
    ]


def launch_tunnel(tunnel_id):
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin",
        "HOME": "/data",
    }
    return subprocess.Popen(make_tunnel_args(tunnel_id), env=env)


def stop_tunnel(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def handle_signal(signum, frame):
    STOP.set()


def main():
    global ACTIVE_LEASE
    opts = json.loads((DATA / "options.json").read_text())
    run_checked = lambda command, timeout=60: subprocess.run(
        command, check=True, timeout=timeout,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    run_checked(["/usr/bin/python3", "/opt/ssh-mcp/smoke.py"], timeout=60)
    own_directory(HOME)
    own_directory(SSH)

    key = SSH / "id_ed25519"
    if key.is_symlink():
        fail("invalid_private_key")
    if not key.exists():
        run_checked([
            "/sbin/su-exec", f"{UID}:{GID}", "/usr/bin/ssh-keygen",
            "-q", "-t", "ed25519", "-N", "", "-C", "ha-ssh-mcp", "-f", str(key),
        ], timeout=20)
    key.chmod(0o600)
    if key.stat().st_uid != UID:
        fail("unexpected_ssh_key_owner")
    public = key.with_suffix(".pub")
    print("SSH PUBLIC KEY (not secret): " + public.read_text().strip(), flush=True)

    mode = opts.get("mode")
    admin_enabled = bool(opts.get("admin_access", False))
    duration = duration_minutes(opts.get("admin_access_duration", 30))
    if mode == "qualification":
        if admin_enabled:
            set_admin_option_false()
            mark_expired(duration, "not_active_mode")
        write_profile("restricted")
        log("READY_FOR_CONFIGURATION no_tunnel_no_remote_connection")
        signal.signal(signal.SIGTERM, handle_signal)
        signal.signal(signal.SIGINT, handle_signal)
        while not STOP.wait(1):
            pass
        return 0
    if mode != "active":
        fail("unknown_mode")

    host = ipaddress.IPv4Address(opts["host"])
    networks = (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
    )
    if not any(host in ipaddress.IPv4Network(network) for network in networks):
        fail("host_must_be_private_or_tailscale")
    user = opts["ssh_user"]
    port = int(opts["ssh_port"])
    tunnel_id = opts["tunnel_id"]
    if (not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user)
            or user == "root" or not 1 <= port <= 65535):
        fail("dedicated_non_root_account_and_valid_port_required")
    if not re.fullmatch(r"tunnel_[a-zA-Z0-9]+", tunnel_id):
        fail("dedicated_tunnel_id_required")

    trusted = CFG / "known_hosts"
    secret = CFG / "tunnel-api-key"
    if not trusted.is_file() or trusted.is_symlink():
        fail("verified_ssh_host_key_file_required")
    if not secret.is_file() or secret.is_symlink():
        fail("dedicated_tunnel_runtime_credential_file_required")
    info = secret.stat()
    if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077 or info.st_size == 0:
        fail("runtime_credential_must_be_root_owned_and_private")
    target = str(host) if port == 22 else f"[{host}]:{port}"
    run_checked([
        "/usr/bin/ssh-keygen", "-F", target, "-f", str(trusted),
    ], timeout=10)
    own_file(SSH / "known_hosts", trusted.read_text())
    ssh_config = (
        f"Host {host}\n"
        f"  HostName {host}\n"
        f"  User {user}\n"
        f"  Port {port}\n"
        f"  IdentityFile {key}\n"
        "  IdentitiesOnly yes\n"
        "  BatchMode yes\n"
        "  StrictHostKeyChecking yes\n"
        f"  UserKnownHostsFile {SSH / 'known_hosts'}\n"
        "  ConnectTimeout 8\n"
        "  ServerAliveInterval 5\n"
        "  ServerAliveCountMax 2\n"
        "  ForwardAgent no\n"
        "  ClearAllForwardings yes\n"
        "  RequestTTY no\n"
    )
    own_file(SSH / "config", ssh_config)
    allowed_host = DATA / "allowed-host"
    if allowed_host.is_symlink():
        fail("unexpected_allowed_host_symlink")
    allowed_host.write_text(f"{host}/32\n")
    os.chown(allowed_host, 0, 0)
    allowed_host.chmod(0o600)

    ACTIVE_LEASE = prepare_admin_access(str(host), admin_enabled, duration)
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    process = None
    try:
        process = launch_tunnel(tunnel_id)
        while not STOP.wait(1):
            if process.poll() is not None:
                if ACTIVE_LEASE:
                    remote_disable(str(host))
                    mark_expired(duration, "tunnel_process_exited")
                    write_profile("restricted")
                    set_admin_option_false()
                    ACTIVE_LEASE = None
                fail("tunnel_client_exited")
            if ACTIVE_LEASE and int(time.time()) >= int(ACTIVE_LEASE["expires_at"]):
                log("ADMIN_ACCESS=EXPIRED")
                remote_disable(str(host))
                mark_expired(duration, "lease_expired")
                write_profile("restricted")
                stop_tunnel(process)
                process = None
                ACTIVE_LEASE = None
                set_admin_option_false()
                process = launch_tunnel(tunnel_id)
        if ACTIVE_LEASE:
            if remote_disable(str(host)):
                remove_state(LEASE_FILE)
                log("ADMIN_ACCESS_REVOKE=PASS")
            else:
                write_state(LEASE_FILE, {
                    "schema": 1, "state": "revocation_pending",
                    "recorded_at": int(time.time()),
                    "duration_minutes": ACTIVE_LEASE.get("duration_minutes", duration),
                })
                log("ADMIN_ACCESS_REVOKE=PENDING")
        return 0
    finally:
        if ACTIVE_LEASE:
            if remote_disable(str(host)):
                remove_state(LEASE_FILE)
                log("ADMIN_ACCESS_REVOKE=PASS")
            else:
                write_state(LEASE_FILE, {
                    "schema": 1, "state": "revocation_pending",
                    "recorded_at": int(time.time()),
                    "duration_minutes": ACTIVE_LEASE.get("duration_minutes", duration),
                })
                log("ADMIN_ACCESS_REVOKE=PENDING")
            ACTIVE_LEASE = None
        stop_tunnel(process)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        message = str(exc)
        safe = message if re.fullmatch(r"[a-z0-9_ -]{1,80}", message) else "runtime_error"
        log("FATAL=" + safe)
        raise SystemExit(1)
