"""Home Assistant add-on entrypoint with fail-closed temporary admin lease handling."""
import ipaddress
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from admin_access import (
    AdminAccessError,
    duration_minutes,
    enable_command,
    lease_matches,
    new_pending,
    parse_remote_status,
    read_state,
    remove_state,
    supervisor_post,
    write_state,
)
from ssh_start import HOME

DATA = Path("/data")
SSH = HOME / ".ssh"
CONFIG = Path("/config")
LEASE_FILE = DATA / "admin-lease.json"
PROFILE_FILE = DATA / "ssh-profile.json"
UID = 10001
GID = 10001
TUNNEL = "/usr/local/bin/tunnel-client"
TUNNEL_KEY = CONFIG / "tunnel-api-key"
SUPERVISOR_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")
STOP = threading.Event()
ACTIVE_LEASE = None


def log(message):
    print("SSH_MCP: " + message, flush=True)


def own_directory(path):
    path.mkdir(parents=True, exist_ok=True)
    os.chown(path, UID, GID)
    os.chmod(path, 0o700)


def own_file(path, mode=0o600):
    os.chown(path, UID, GID)
    os.chmod(path, mode)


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


def remote_admin_command(host, command, port):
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
            ssh, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdminAccessError("remote_admin_command_unavailable") from exc
    if result.returncode != 0:
        raise AdminAccessError("remote_admin_command_rejected")
    return parse_remote_status(result.stdout)


def remote_disable(host, port):
    try:
        state = remote_admin_command(host, "ssh-mcp-admin-disable", port)
        return state.get("state") == "inactive"
    except AdminAccessError:
        return False


def mark_expired(duration, reason):
    value = {
        "schema": 1,
        "state": "expired",
        "duration_minutes": int(duration),
        "reason": reason,
        "recorded_at": int(time.time()),
    }
    write_state(LEASE_FILE, value)


def prepare_admin_access(host, port, enabled, duration):
    duration = duration_minutes(duration)
    local = read_state(LEASE_FILE)
    now = int(time.time())

    if not enabled:
        if local and local.get("state") in ("pending", "active", "revocation_pending"):
            if remote_disable(host, port):
                remove_state(LEASE_FILE)
                log("ADMIN_ACCESS_REVOKE=PASS")
            else:
                write_state(LEASE_FILE, {
                    "schema": 1, "state": "revocation_pending",
                    "recorded_at": now, "duration_minutes": local.get("duration_minutes", duration),
                })
                log("ADMIN_ACCESS_REVOKE=PENDING")
        write_profile("restricted")
        return None

    if local and local.get("state") in ("expired", "revocation_pending"):
        remote_disable(host, port)
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_STALE_STATE")
        return None

    if local is None:
        try:
            remote = remote_admin_command(host, "ssh-mcp-admin-status", port)
            if remote.get("state") == "active":
                remote_disable(host, port)
                mark_expired(duration, "unknown_remote_lease")
                set_admin_option_false()
                write_profile("restricted")
                log("ADMIN_ACCESS=DENIED_UNKNOWN_LEASE")
                return None
        except AdminAccessError:
            mark_expired(duration, "remote_helper_unavailable")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_REMOTE_HELPER")
            return None
        local = new_pending(duration, now)
        write_state(LEASE_FILE, local)
        try:
            remote = remote_admin_command(host, enable_command(duration), port)
        except AdminAccessError:
            remote_disable(host, port)
            mark_expired(duration, "activation_failed")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_ACTIVATION")
            return None
        if not lease_matches(local, remote, int(time.time())):
            remote_disable(host, port)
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
            remote = remote_admin_command(host, "ssh-mcp-admin-status", port)
        except AdminAccessError:
            remote_disable(host, port)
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
        remote_disable(host, port)
        mark_expired(duration, "pending_receipt_mismatch")
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_PENDING_MISMATCH")
        return None

    if local.get("state") == "active":
        if int(local.get("expires_at", 0)) <= now:
            remote_disable(host, port)
            mark_expired(duration, "lease_expired")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=EXPIRED")
            return None
        try:
            remote = remote_admin_command(host, "ssh-mcp-admin-status", port)
        except AdminAccessError:
            remote_disable(host, port)
            mark_expired(duration, "resume_status_unavailable")
            set_admin_option_false()
            write_profile("restricted")
            log("ADMIN_ACCESS=DENIED_RESUME_STATUS")
            return None
        if lease_matches(local, remote, now):
            write_profile("admin", local["expires_at"])
            log("ADMIN_ACCESS=RESUMED expires_at=" + str(local["expires_at"]))
            return local
        remote_disable(host, port)
        mark_expired(duration, "lease_mismatch")
        set_admin_option_false()
        write_profile("restricted")
        log("ADMIN_ACCESS=DENIED_LEASE_MISMATCH")
        return None

    mark_expired(duration, "invalid_local_state")
    remote_disable(host, port)
    set_admin_option_false()
    write_profile("restricted")
    log("ADMIN_ACCESS=DENIED_INVALID_STATE")
    return None


def make_tunnel_args(tunnel_id):
    return [
        TUNNEL,
        "--access-token-file", str(CONFIG / "tunnel-api-key"),
        "--tunnel-id", tunnel_id,
        "--mcp.command", "/usr/bin/python3 /opt/ssh-mcp/ssh_start.py",
    ]


def launch_tunnel(tunnel_id):
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin",
        "HOME": str(HOME),
        "USER": "sshmcp",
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
    DATA.mkdir(parents=True, exist_ok=True)
    own_directory(HOME)
    own_directory(SSH)

    smoke = subprocess.run(
        ["/usr/bin/python3", "/opt/ssh-mcp/smoke.py"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60,
    )
    if smoke.returncode != 0:
        raise RuntimeError("ssh_mcp_qualification_failed")
    log("QUALIFICATION=PASS")

    key = SSH / "id_ed25519"
    public = SSH / "id_ed25519.pub"
    if not key.exists():
        subprocess.run(
            ["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "",
             "-C", "ha-ssh-mcp", "-f", str(key)],
            check=True, timeout=20,
        )
    own_file(key)
    own_file(public, 0o644)
    print("SSH_MCP_PUBLIC_KEY=" + public.read_text().strip(), flush=True)

    options = json.loads(Path("/data/options.json").read_text())
    mode = options.get("mode", "qualification")
    admin_enabled = bool(options.get("admin_access", False))
    duration = duration_minutes(options.get("admin_access_duration", 30))

    if mode != "active":
        if admin_enabled:
            set_admin_option_false()
            mark_expired(duration, "not_active_mode")
        write_profile("restricted")
        log("MODE=qualification")
        return 0

    host = ipaddress.IPv4Address(options["host"])
    user = options["ssh_user"]
    port = int(options.get("ssh_port", 22))
    tunnel_id = options["tunnel_id"]
    if not user or user == "root" or not tunnel_id or not TUNNEL_KEY.is_file():
        raise RuntimeError("active_mode_configuration_invalid")

    (DATA / "allowed-host").write_text(str(host) + "/32\n")
    os.chmod(DATA / "allowed-host", 0o600)
    config = (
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
    (SSH / "config").write_text(config)
    own_file(SSH / "config")

    ACTIVE_LEASE = prepare_admin_access(host, port, admin_enabled, duration)
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    process = launch_tunnel(tunnel_id)
    try:
        while not STOP.wait(1):
            if process.poll() is not None:
                if ACTIVE_LEASE:
                    remote_disable(host, port)
                    mark_expired(duration, "tunnel_process_exited")
                    set_admin_option_false()
                raise RuntimeError("tunnel_client_exited")
            if ACTIVE_LEASE and int(time.time()) >= int(ACTIVE_LEASE["expires_at"]):
                log("ADMIN_ACCESS=EXPIRED")
                remote_disable(host, port)
                mark_expired(duration, "lease_expired")
                write_profile("restricted")
                stop_tunnel(process)
                ACTIVE_LEASE = None
                set_admin_option_false()
                process = launch_tunnel(tunnel_id)
        if ACTIVE_LEASE:
            if remote_disable(host, port):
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
        stop_tunnel(process)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Do not print exception details that could contain remote command output.
        log("FATAL=" + (str(exc) if str(exc).startswith(("ssh_mcp_", "active_mode_", "tunnel_")) else "runtime_error"))
        raise SystemExit(1)
