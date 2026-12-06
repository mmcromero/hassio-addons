"""Launch the upstream server with a fixed, restricted profile. No MCP implementation."""
import ipaddress
import os
from pathlib import Path

BIN = "/usr/local/bin/ssh-mcp"
HOME = Path("/data/ssh-home")
DISABLED = ("ssh_upload", "ssh_download", "ssh_edit_file", "ssh_read_file",
            "ssh_open_terminal", "ssh_send_input", "ssh_read_output", "ssh_close_terminal",
            "ssh_tunnel_create", "ssh_tunnel_list", "ssh_tunnel_close")
TOOLS = {"ssh_connect", "ssh_execute", "ssh_disconnect", "ssh_list_sessions"}
COMMAND_ALLOWLIST = "hostname|id|uname -m|publisher-inspect|publisher-upgrade"

def arguments(cidr, directory):
    network = ipaddress.IPv4Network(cidr, strict=True)
    if network.prefixlen != 32:
        raise ValueError("Exactly one IPv4 host is required")
    result = [BIN, "--host-allowlist", str(network),
              "--known-hosts", str(directory / "known_hosts"),
              "--ssh-config", str(directory / "config"),
              "--command-allowlist", COMMAND_ALLOWLIST,
              "--max-connections", "1", "--rate-limit", "10",
              "--command-timeout", "20s", "--max-output-size", "32768"]
    result.extend(("--disable-tools", ",".join(DISABLED)))
    return result

if __name__ == "__main__":
    host = Path("/data/allowed-host").read_text().strip()
    args = arguments(host, HOME / ".ssh")
    environment = {"HOME": str(HOME), "USER": "sshmcp",
                   "PATH": "/usr/local/bin:/usr/bin:/bin:/sbin"}
    os.execve("/sbin/su-exec", ["su-exec", "10001:10001", *args], environment)
