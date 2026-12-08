"""Fail-closed lease and Supervisor helpers for temporary SSH MCP admin access."""
import json
import os
import stat
import tempfile
import urllib.request

DURATIONS = (15, 30, 60)
LEASE_STATES = ("pending", "active", "expired", "revocation_pending")


class AdminAccessError(RuntimeError):
    pass


def duration_minutes(value):
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        raise AdminAccessError("invalid_admin_access_duration")
    if minutes not in DURATIONS:
        raise AdminAccessError("invalid_admin_access_duration")
    return minutes


def enable_command(minutes):
    return "ssh-mcp-admin-enable-" + str(duration_minutes(minutes))


def pending_state(minutes, now):
    return {
        "schema": 1,
        "state": "pending",
        "requested_at": int(now),
        "duration_minutes": duration_minutes(minutes),
    }


def parse_remote_status(output):
    lines = [line.strip() for line in str(output).splitlines() if line.strip()]
    if len(lines) != 1:
        raise AdminAccessError("invalid_remote_admin_status")
    try:
        value = json.loads(lines[0])
    except (TypeError, ValueError):
        raise AdminAccessError("invalid_remote_admin_status")
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise AdminAccessError("invalid_remote_admin_status")
    state = value.get("state")
    if state == "inactive":
        return {"schema": 1, "state": "inactive"}
    if state != "active":
        raise AdminAccessError("invalid_remote_admin_status")
    lease_id = value.get("lease_id")
    if not isinstance(lease_id, str) or len(lease_id) != 32:
        raise AdminAccessError("invalid_remote_admin_status")
    if any(ch not in "0123456789abcdef" for ch in lease_id):
        raise AdminAccessError("invalid_remote_admin_status")
    try:
        started_at = int(value["started_at"])
        expires_at = int(value["expires_at"])
        minutes = duration_minutes(value["duration_minutes"])
    except (KeyError, TypeError, ValueError):
        raise AdminAccessError("invalid_remote_admin_status")
    if expires_at != started_at + minutes * 60:
        raise AdminAccessError("invalid_remote_admin_status")
    return {
        "schema": 1,
        "state": "active",
        "lease_id": lease_id,
        "started_at": started_at,
        "expires_at": expires_at,
        "duration_minutes": minutes,
    }


def lease_matches(local, remote, now):
    if not isinstance(local, dict) or not isinstance(remote, dict):
        return False
    try:
        if remote.get("state") != "active" or int(remote.get("expires_at", 0)) <= int(now):
            return False
        if local.get("state") == "active":
            return (
                local.get("lease_id") == remote.get("lease_id")
                and int(local.get("started_at", 0)) == int(remote.get("started_at", -1))
                and int(local.get("expires_at", 0)) == int(remote.get("expires_at", -1))
                and int(local.get("duration_minutes", 0)) == int(remote.get("duration_minutes", -1))
            )
        if local.get("state") == "pending":
            minutes = duration_minutes(local.get("duration_minutes"))
            requested = int(local.get("requested_at", 0))
            started = int(remote.get("started_at", 0))
            return (
                int(remote.get("duration_minutes", 0)) == minutes
                and requested - 5 <= started <= requested + 30
                and int(remote.get("expires_at", 0)) == started + minutes * 60
            )
        return False
    except (TypeError, ValueError, AdminAccessError):
        return False


def _ensure_state_directory(parent):
    os.makedirs(parent, mode=0o700, exist_ok=True)
    info = os.stat(parent, follow_symlinks=False)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise AdminAccessError("admin_lease_directory_untrusted")


def read_state(path):
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(str(path), flags)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AdminAccessError("admin_lease_state_unavailable") from exc
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 4096):
            raise AdminAccessError("admin_lease_state_untrusted")
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = -1
            value = json.load(handle)
    except (ValueError, OSError) as exc:
        raise AdminAccessError("admin_lease_state_invalid") from exc
    finally:
        if fd >= 0:
            os.close(fd)
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise AdminAccessError("admin_lease_state_invalid")
    if value.get("state") not in LEASE_STATES:
        raise AdminAccessError("admin_lease_state_invalid")
    return value


def write_state(path, value):
    path = os.fspath(path)
    parent = os.path.dirname(path)
    _ensure_state_directory(parent)
    fd, temporary = tempfile.mkstemp(prefix=".admin-lease-", dir=parent)
    try:
        os.fchmod(fd, 0o600)
        os.fchown(fd, 0, 0)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            json.dump(value, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def remove_state(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def supervisor_post(endpoint, payload, token, opener=None):
    if not isinstance(token, str) or not token:
        raise AdminAccessError("supervisor_self_api_token_unavailable")
    request = urllib.request.Request(
        "http://supervisor" + endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    call = opener or urllib.request.urlopen
    try:
        response = call(request, timeout=10)
        status = getattr(response, "status", 200)
        response.read()
        if status < 200 or status >= 300:
            raise AdminAccessError("supervisor_self_api_failed")
        return True
    except AdminAccessError:
        raise
    except Exception as exc:
        raise AdminAccessError("supervisor_self_api_failed") from exc
