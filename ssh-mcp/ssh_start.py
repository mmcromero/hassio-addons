"""Launch the pinned upstream SSH MCP server with a validated access profile."""
import ipaddress
import json
import os
import stat
import time
from pathlib import Path

BIN = "/usr/local/bin/ssh-mcp"
HOME = Path("/data/ssh-home")
DATA = Path("/data")
PROFILE_FILE = DATA / "ssh-profile.json"

RESTRICTED_DISABLED = (
    "ssh_upload", "ssh_download", "ssh_edit_file", "ssh_read_file",
    "ssh_open_terminal", "ssh_send_input", "ssh_read_output", "ssh_close_terminal",
    "ssh_tunnel_create", "ssh_tunnel_list", "ssh_tunnel_close",
)
ADMIN_DISABLED = ("ssh_tunnel_create", "ssh_tunnel_list", "ssh_tunnel_close")
TOOLS = {"ssh_connect", "ssh_execute", "ssh_disconnect", "ssh_list_sessions"}
ADMIN_TOOLS = TOOLS | {
    "ssh_upload", "ssh_download", "ssh_edit_file", "ssh_read_file",
    "ssh_open_terminal", "ssh_send_input", "ssh_read_output", "ssh_close_terminal",
}
COMMAND_ALLOWLIST = "hostname|id|uname -m|publisher-inspect|publisher-upgrade"


def load_profile(path=PROFILE_FILE, now=None):
    """Read only a root-owned profile file; every malformed state fails closed."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(str(path), flags)
    except (FileNotFoundError, OSError):
        return "restricted"
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 4096):
            return "restricted"
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = -1
            payload = json.load(handle)
    except (ValueError, OSError):
        return "restricted"
    finally:
        if fd >= 0:
            os.close(fd)
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        return "restricted"
    if payload.get("profile") != "admin":
        return "restricted"
    try:
        expires_at = int(payload.get("expires_at", 0))
    except (TypeError, ValueError):
        return "restricted"
    current = int(time.time() if now is None else now)
    return "admin" if expires_at > current else "restricted"


def arguments(cidr, directory, profile="restricted"):
    network = ipaddress.IPv4Network(cidr, strict=True)
    if network.prefixlen != 32:
        raise ValueError("Exactly one IPv4 host is required")
    if profile not in ("restricted", "admin"):
        raise ValueError("Unknown SSH MCP profile")
    result = [
        BIN,
        "--host-allowlist", str(network),
        "--known-hosts", str(directory / "known_hosts"),
        "--ssh-config", str(directory / "config"),
        "--max-connections", "1",
    ]
    if profile == "restricted":
        result.extend((
            "--command-allowlist", COMMAND_ALLOWLIST,
            "--rate-limit", "10",
            "--command-timeout", "20s",
            "--max-output-size", "32768",
            "--disable-tools", ",".join(RESTRICTED_DISABLED),
        ))
    else:
        # Empty command allowlist intentionally enables commands only while
        # the remote root-owned lease guard is active. Host pinning remains.
        result.extend((
            "--rate-limit", "60",
            "--command-timeout", "3600s",
            "--max-output-size", "1048576",
            "--max-file-size", "1073741824",
            "--rate-limit-file-ops",
            "--enable-terminal",
            "--max-terminals", "1",
            "--disable-tools", ",".join(ADMIN_DISABLED),
        ))
    return result


if __name__ == "__main__":
    host = Path("/data/allowed-host").read_text().strip()
    profile = load_profile()
    args = arguments(host, HOME / ".ssh", profile)
    environment = {
        "HOME": str(HOME),
        "USER": "sshmcp",
        "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin",
    }
    print("SSH_MCP_PROFILE=" + profile, flush=True)
    os.execve("/sbin/su-exec", ["su-exec", "10001:10001", *args], environment)
