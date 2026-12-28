"""Time-limited administrative lease client for the SSH MCP Forja add-on."""
from __future__ import annotations

import json
import http.client
import socket
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path

ALLOWED_DURATIONS = frozenset({15, 30, 60})
STATUS_PREFIX = "SSH_MCP_ADMIN_LEASE="
LEASE_ID = re.compile(r"^[0-9a-f]{32}$")
REMOTE_COMMANDS = frozenset({
    "ssh-mcp-admin-status",
    "ssh-mcp-admin-disable",
    "ssh-mcp-admin-enable-15",
    "ssh-mcp-admin-enable-30",
    "ssh-mcp-admin-enable-60",
})


class AdminAccessError(RuntimeError):
    """An administrative lease operation failed closed."""


def validate_duration(value: object) -> int:
    if isinstance(value, bool):
        raise AdminAccessError("admin_access_duration_invalid")
    try:
        duration = int(value)
    except (TypeError, ValueError) as exc:
        raise AdminAccessError("admin_access_duration_invalid") from exc
    if duration not in ALLOWED_DURATIONS:
        raise AdminAccessError("admin_access_duration_invalid")
    return duration


def parse_remote_status(output: str) -> dict:
    payload = None
    for line in reversed(output.splitlines()):
        if line.startswith(STATUS_PREFIX):
            try:
                payload = json.loads(line[len(STATUS_PREFIX):])
            except (ValueError, TypeError) as exc:
                raise AdminAccessError("admin_lease_status_invalid") from exc
            break
    if not isinstance(payload, dict):
        raise AdminAccessError("admin_lease_status_missing")
    state = payload.get("status")
    if state == "inactive":
        return {"status": "inactive"}
    if state != "active":
        raise AdminAccessError("admin_lease_status_invalid")
    lease_id = payload.get("lease_id")
    expires_at = payload.get("expires_at")
    duration = payload.get("duration_minutes")
    if not isinstance(lease_id, str) or not LEASE_ID.fullmatch(lease_id):
        raise AdminAccessError("admin_lease_id_invalid")
    if isinstance(expires_at, bool) or not isinstance(expires_at, int) or expires_at <= 0:
        raise AdminAccessError("admin_lease_expiry_invalid")
    if isinstance(duration, bool) or duration not in ALLOWED_DURATIONS:
        raise AdminAccessError("admin_lease_duration_invalid")
    return {
        "status": "active",
        "lease_id": lease_id,
        "expires_at": expires_at,
        "duration_minutes": duration,
    }


def _ssh_args(host: str, ssh_config: Path, command: str) -> list[str]:
    if command not in REMOTE_COMMANDS:
        raise AdminAccessError("admin_lease_command_not_allowed")
    if not re.fullmatch(r"[0-9a-fA-F:.]+", host):
        raise AdminAccessError("admin_lease_host_invalid")
    return [
        "/usr/bin/ssh",
        "-F", str(ssh_config),
        "-o", "BatchMode=yes",
        "-o", "IdentitiesOnly=yes",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "UserKnownHostsFile="+str(ssh_config.parent/"known_hosts"),
        "-o", "ConnectTimeout=8",
        "-o", "ServerAliveInterval=5",
        "-o", "ServerAliveCountMax=2",
        "-T", host,
        command,
    ]


def remote_call(host: str, ssh_config: Path, command: str, timeout: int = 15,
                runner=subprocess.run) -> dict:
    result = runner(
        _ssh_args(host, ssh_config, command),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
        env={
            "HOME": "/data/ssh-home",
            "PATH": "/usr/bin:/bin",
            "LANG": "C",
            "LC_ALL": "C",
        },
    )
    if result.returncode != 0:
        raise AdminAccessError("admin_lease_remote_command_failed")
    return parse_remote_status(result.stdout)


def remote_status(host: str, ssh_config: Path, runner=subprocess.run) -> dict:
    return remote_call(host, ssh_config, "ssh-mcp-admin-status", runner=runner)


def remote_enable(host: str, ssh_config: Path, duration: object,
                  runner=subprocess.run) -> dict:
    minutes = validate_duration(duration)
    result = remote_call(
        host, ssh_config, "ssh-mcp-admin-enable-" + str(minutes), runner=runner
    )
    if result.get("status") != "active" or result.get("duration_minutes") != minutes:
        raise AdminAccessError("admin_lease_activation_unconfirmed")
    if result["expires_at"] <= int(time.time()):
        raise AdminAccessError("admin_lease_expired_during_activation")
    return result


def remote_disable(host: str, ssh_config: Path, runner=subprocess.run) -> dict:
    try:
        result = remote_call(host, ssh_config, "ssh-mcp-admin-disable", runner=runner)
    except AdminAccessError:
        # Revocation may close the SSH session before the client receives its
        # response. Confirm through a fresh connection before treating it as done.
        result = remote_status(host, ssh_config, runner=runner)
    if result.get("status") != "inactive":
        raise AdminAccessError("admin_lease_revocation_unconfirmed")
    return result


def read_local_state(path: Path) -> dict | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_size > 4096):
        raise AdminAccessError("admin_lease_local_state_untrusted")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise AdminAccessError("admin_lease_local_state_invalid") from exc
    if not isinstance(state, dict) or state.get("schema") != "ssh-mcp-admin-lease-v1":
        raise AdminAccessError("admin_lease_local_state_invalid")
    status = state.get("status")
    if status not in {"active", "expired", "revoked"}:
        raise AdminAccessError("admin_lease_local_state_invalid")
    if status == "active":
        if not isinstance(state.get("lease_id"), str) or not LEASE_ID.fullmatch(state["lease_id"]):
            raise AdminAccessError("admin_lease_local_state_invalid")
        if (isinstance(state.get("expires_at"), bool)
                or not isinstance(state.get("expires_at"), int)
                or state["expires_at"] <= 0):
            raise AdminAccessError("admin_lease_local_state_invalid")
    return state


def write_local_state(path: Path, status: str, lease: dict | None = None) -> None:
    if status not in {"active", "expired", "revoked"}:
        raise AdminAccessError("admin_lease_local_state_invalid")
    value = {"schema": "ssh-mcp-admin-lease-v1", "status": status}
    if status == "active":
        if not isinstance(lease, dict) or lease.get("status") != "active":
            raise AdminAccessError("admin_lease_local_state_invalid")
        value.update({
            "lease_id": lease["lease_id"],
            "expires_at": lease["expires_at"],
            "duration_minutes": lease["duration_minutes"],
        })
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".admin-lease-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        os.fchown(fd, os.geteuid(), os.getegid())
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def remove_local_state(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
        raise AdminAccessError("admin_lease_local_state_untrusted")
    path.unlink()


def matches_local_lease(local: dict | None, remote: dict) -> bool:
    return bool(
        isinstance(local, dict)
        and local.get("schema") == "ssh-mcp-admin-lease-v1"
        and local.get("status") == "active"
        and remote.get("status") == "active"
        and local.get("lease_id") == remote.get("lease_id")
        and local.get("expires_at") == remote.get("expires_at")
        and isinstance(local.get("expires_at"), int)
        and local["expires_at"] > int(time.time())
    )


_OWN_KEYS = frozenset({"mode", "host", "ssh_user", "ssh_port", "admin_access", "admin_access_duration"})


class _SupervisorSocket(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("supervisor", timeout=10)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def _supervisor_request(method, path, payload=None):
    """Only the add-on's own Supervisor endpoints; prefer existing native socket."""
    if (method, path) not in {("GET", "/addons/self/info"), ("POST", "/addons/self/options")}:
        raise AdminAccessError("supervisor_self_endpoint_invalid")
    headers = {"Content-Type": "application/json"}
    native = os.environ.get("SUPERVISOR_SOCKET")
    if native:
        conn = _SupervisorSocket(native)
    else:
        token = os.environ.get("SUPERVISOR_TOKEN")
        if not token:
            raise AdminAccessError("supervisor_self_token_missing")
        headers["Authorization"] = "Bearer " + token
        conn = http.client.HTTPConnection("supervisor", timeout=10)
    try:
        conn.request(method, path, body=None if payload is None else json.dumps(payload).encode(), headers=headers)
        with conn.getresponse() as response:
            if not 200 <= response.status < 300:
                raise AdminAccessError("supervisor_self_options_update_failed")
            body = response.read(131073)
            if not body or len(body) > 131072:
                raise AdminAccessError("supervisor_self_response_invalid")
            result = json.loads(body)
            if not isinstance(result, dict) or result.get("result") != "ok":
                raise AdminAccessError("supervisor_self_response_invalid")
            return result
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise AdminAccessError("supervisor_self_options_update_failed") from exc
    finally:
        conn.close()


def supervisor_read_options(requester=None):
    requester = requester or _supervisor_request
    response = requester("GET", "/addons/self/info")
    data = response.get("data") if isinstance(response, dict) else None
    opts = data.get("options") if isinstance(data, dict) else None
    # Rollback of rc.4: its extra switch has no meaning here and is dropped on write.
    if isinstance(opts, dict):
        opts = {k: v for k, v in opts.items() if k != "admin_access_indefinite"}
    # Unknown fields or masked/invalid data must not be echoed back.
    if (not isinstance(opts, dict) or set(opts) != _OWN_KEYS
            or type(opts.get("admin_access")) is not bool
            or opts.get("mode") not in {"qualification", "universal"}
            or type(opts.get("ssh_port")) is not int or not 1 <= opts["ssh_port"] <= 65535
            or any(type(opts.get(k)) is not str or "!secret" in opts[k] or "***" in opts[k]
                   for k in ("host", "ssh_user"))):
        raise AdminAccessError("supervisor_self_options_invalid")
    validate_duration(opts["admin_access_duration"])
    return dict(opts)


def supervisor_set_admin_access(enabled: bool, requester=None) -> bool:
    """Disable only; never grant access. Supervisor replaces the options object."""
    if enabled is not False:
        raise AdminAccessError("supervisor_self_enable_forbidden")
    requester = requester or _supervisor_request
    before = supervisor_read_options(requester)
    if before["admin_access"] is False:
        return True
    after = {**before, "admin_access": False}
    # Re-read immediately before POST: do not overwrite an intervening owner change.
    if supervisor_read_options(requester) != before:
        raise AdminAccessError("supervisor_self_options_changed")
    requester("POST", "/addons/self/options", {"options": after})
    if supervisor_read_options(requester) != after:
        raise AdminAccessError("supervisor_self_options_unconfirmed")
    return True
