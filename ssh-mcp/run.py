"""Home Assistant packaging glue; default mode has no tunnel and no remote connection."""
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
from pathlib import Path
from ssh_start import HOME

DATA = Path("/data")
CFG = Path("/config")
SSH = HOME / ".ssh"
UID = 10001
os.umask(0o077)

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

def main():
    opts = json.loads((DATA / "options.json").read_text())
    run_checked(["timeout", "60", "/usr/bin/python3", "/opt/ssh-mcp/smoke.py"])
    own_directory(HOME)
    own_directory(SSH)
    key = SSH / "id_ed25519"
    if key.is_symlink():
        fail("Invalid private key")
    if not key.exists():
        run_checked(["/sbin/su-exec", "10001:10001", "ssh-keygen", "-q", "-t", "ed25519",
                     "-N", "", "-C", "ha-ssh-mcp", "-f", str(key)])
    key.chmod(0o600)
    if key.stat().st_uid != UID:
        fail("Unexpected SSH key owner")
    public = key.with_suffix(".pub")
    print("SSH PUBLIC KEY (not secret): " + public.read_text().strip(), flush=True)
    mode = opts.get("mode")
    if mode == "qualification":
        print("READY FOR CONFIGURATION: no tunnel, no remote connection, no listening port", flush=True)
        signal.signal(signal.SIGTERM, lambda *_: exit(0))
        signal.signal(signal.SIGINT, lambda *_: exit(0))
        while True:
            signal.pause()
    if mode != "active":
        fail("Unknown mode")
    ip = ipaddress.IPv4Address(opts["host"])
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
    if not any(ip in ipaddress.IPv4Network(n) for n in networks):
        fail("Host must use a private IPv4 or Tailscale address")
    user = opts["ssh_user"]
    port = int(opts["ssh_port"])
    tid = opts["tunnel_id"]
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", user) or user == "root" or not 1 <= port <= 65535:
        fail("Dedicated non-root account and valid port required")
    if not re.fullmatch(r"tunnel_[a-zA-Z0-9]+", tid):
        fail("Dedicated tunnel ID required")
    trusted = CFG / "known_hosts"
    secret = CFG / "tunnel-api-key"
    if not trusted.is_file() or trusted.is_symlink():
        fail("Verified SSH host key file required")
    if not secret.is_file() or secret.is_symlink():
        fail("Dedicated tunnel runtime credential file required")
    info = secret.stat()
    if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077 or info.st_size == 0:
        fail("Runtime credential must be root-owned and mode 0600 (or stricter)")
    target = str(ip) if port == 22 else f"[{ip}]:{port}"
    run_checked(["ssh-keygen", "-F", target, "-f", str(trusted)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    own_file(SSH / "known_hosts", trusted.read_text())
    own_file(SSH / "config", f"Host {ip}\n  HostName {ip}\n  User {user}\n  Port {port}\n  IdentityFile {key}\n")
    (DATA / "allowed-host").write_text(f"{ip}/32\n")
    print("Starting dedicated outbound MCP tunnel (restricted SSH profile)", flush=True)
    binary = "/usr/local/bin/tunnel-client"
    args = [binary, "run", "--control-plane.api-key=file:/config/tunnel-api-key",
            "--control-plane.tunnel-id=" + tid,
            "--mcp.command=/usr/bin/python3 /opt/ssh-mcp/ssh_start.py",
            "--health.listen-addr=127.0.0.1:0"]
    os.execve(binary, args, {"PATH":"/usr/local/bin:/usr/bin:/bin:/sbin","HOME":"/data"})

if __name__ == "__main__":
    main()
