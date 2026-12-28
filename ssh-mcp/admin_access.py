"""Administrative lease client and own Supervisor options for the SSH MCP Forja add-on."""
from __future__ import annotations

import json
import http.client
import socket
import os
import re
import subprocess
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


_OWN_KEYS = frozenset({"mode", "host", "ssh_user", "ssh_port", "admin_access", "admin_access_duration",
                       "admin_access_indefinite"})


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
    # Options saved before this version have no indefinite flag: never the default.
    if isinstance(opts, dict):
        opts = {"admin_access_indefinite": False, **opts}
    # Unknown fields or masked/invalid data must not be echoed back.
    if (not isinstance(opts, dict) or set(opts) != _OWN_KEYS
            or type(opts.get("admin_access")) is not bool
            or type(opts.get("admin_access_indefinite")) is not bool
            or opts.get("mode") not in {"qualification", "universal"}
            or type(opts.get("ssh_port")) is not int or not 1 <= opts["ssh_port"] <= 65535
            or any(type(opts.get(k)) is not str or "!secret" in opts[k] or "***" in opts[k]
                   for k in ("host", "ssh_user"))):
        raise AdminAccessError("supervisor_self_options_invalid")
    return {**opts, "admin_access_duration": str(validate_duration(opts["admin_access_duration"]))}


def supervisor_apply_options(before, after, requester=None):
    """Compare, write once, read back. Only the owner's window switches may change;
    an ambiguous write is never repeated here."""
    requester = requester or _supervisor_request
    switches = {"admin_access", "admin_access_duration", "admin_access_indefinite"}
    if any(before[k] != after[k] for k in _OWN_KEYS - switches) or set(after) != _OWN_KEYS:
        raise AdminAccessError("supervisor_self_options_invalid")
    # Re-read immediately before POST: do not overwrite an intervening owner change.
    if supervisor_read_options(requester) != before:
        raise AdminAccessError("supervisor_self_options_changed")
    if after != before:
        requester("POST", "/addons/self/options", {"options": after})
    if supervisor_read_options(requester) != after:
        raise AdminAccessError("supervisor_self_options_unconfirmed")
