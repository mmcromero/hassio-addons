"""Launch the upstream server with a fixed restricted or leased admin profile."""
import ipaddress
import os
import sys
from pathlib import Path

BIN = "/usr/local/bin/ssh-mcp"
HOME = Path("/data/ssh-home")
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
ADMIN_COMMAND_ALLOWLIST = "(?s).*"


def arguments(cidr, directory, profile="restricted"):
    network = ipaddress.IPv4Network(cidr, strict=True)
    if network.prefixlen != 32:
        raise ValueError("Exactly one IPv4 host is required")
    if profile not in {"restricted", "admin"}:
        raise ValueError("Unknown SSH MCP profile")
    result = [
        BIN,
        "--host-allowlist", str(network),
        "--known-hosts", str(directory / "known_hosts"),
        "--ssh-config", str(directory / "config"),
    ]
    if profile == "restricted":
        result.extend([
            "--command-allowlist", COMMAND_ALLOWLIST,
            "--max-connections", "1",
            "--rate-limit", "10",
            "--command-timeout", "20s",
            "--max-output-size", "32768",
            "--disable-tools", ",".join(RESTRICTED_DISABLED),
        ])
        return result
    result.extend([
        "--command-allowlist", ADMIN_COMMAND_ALLOWLIST,
        "--enable-sudo",
        "--enable-terminal",
        "--max-terminals", "1",
        "--max-connections", "1",
        "--rate-limit", "30",
        "--rate-limit-file-ops",
        "--command-timeout", "900s",
        "--max-output-size", "262144",
        "--disable-tools", ",".join(ADMIN_DISABLED),
    ])
    return result


def selected_profile(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        return "restricted"
    if argv == ["--profile=restricted"]:
        return "restricted"
    if argv == ["--profile=admin"]:
        return "admin"
    raise ValueError("Invalid SSH MCP profile arguments")


if __name__ == "__main__":
    host = Path("/data/allowed-host").read_text().strip()
    profile = selected_profile()
    args = arguments(host, HOME / ".ssh", profile)
    environment = {"HOME": str(HOME), "USER": "sshmcp",
                   "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin"}
    os.execve("/sbin/su-exec", ["su-exec", "10001:10001", *args], environment)
