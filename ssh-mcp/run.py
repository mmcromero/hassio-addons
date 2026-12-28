"""Home Assistant packaging for the restricted, native private HTTP profile.

The legacy transport remains available only via the previous version.
No external tunnel binary, account or API credential is required here.
"""
import ipaddress
import json
import os
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

from admin_access import AdminAccessError
from listener import Listener
from owner_window import ForjaLease, OwnerWindow
from panel import create_panel
from ssh_start import HOME
from universal_http import read_token

DATA = Path("/data")
CFG = Path("/config")
SSH = HOME / ".ssh"
STATE = DATA / "owner-window.json"
OLD_STATE = DATA / "admin-lease.json"
POLL_SECONDS = 5
UID = 10001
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



def selected_mode(opts):
    mode=opts.get("mode")
    if mode not in ("qualification","universal"):
        fail("Only qualification or native universal mode is supported; use previous version for rollback")
    if mode=="qualification" and opts.get("admin_access",False):
        fail("Administrative lease requires operational native mode")
    return mode


def handle_signal(signum, _frame):
    global _stop_requested
    _stop_requested = True



def dedicated_key(*,allow_create=False):
    own_directory(HOME)
    own_directory(SSH)
    key=SSH/"id_ed25519"
    if key.is_symlink():
        fail("Invalid private key")
    if not key.exists():
        if not allow_create:
            fail("Existing dedicated SSH key required; use qualification locally if this is a fresh install")
        run_checked(["/sbin/su-exec","10001:10001","ssh-keygen","-q","-t","ed25519",
            "-N","","-C","ha-ssh-mcp","-f",str(key)])
    info=key.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=UID or info.st_nlink!=1:
        fail("Unexpected SSH key identity")
    key.chmod(0o600)
    public=key.with_suffix(".pub")
    if not public.is_file() or public.is_symlink():
        fail("Existing public key file required")
    return key


def setup_ssh(opts):
    key=dedicated_key()
    ip=ipaddress.IPv4Address(opts["host"])
    networks=("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","100.64.0.0/10")
    if not any(ip in ipaddress.IPv4Network(n) for n in networks):
        fail("Host must use a private IPv4 or Tailscale address")
    user=opts["ssh_user"]
    port=int(opts["ssh_port"])
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}",user) or user=="root" or not 1<=port<=65535:
        fail("Dedicated non-root account and valid port required")
    trusted=CFG/"known_hosts"
    if not trusted.is_file() or trusted.is_symlink():
        fail("Verified SSH host key file required")
    target=str(ip) if port==22 else f"[{ip}]:{port}"
    run_checked(["ssh-keygen","-F",target,"-f",str(trusted)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    own_file(SSH/"known_hosts",trusted.read_text())
    own_file(SSH/"config",f"Host {ip}\n  HostName {ip}\n  User {user}\n  Port {port}\n  IdentityFile {key}\n")
    (DATA/"allowed-host").write_text(f"{ip}/32\n")
    return str(ip)


def main():
    global _stop_requested
    opts=read_options()
    mode=selected_mode(opts)
    # Docker build checks protocol and exact catalog; runtime rechecks the
    # native restricted transport, without contacting the remote SSH target.
    run_checked(["timeout","60","/usr/bin/python3","-m","unittest","-q","test_universal_http","test_independent_runtime","test_admin_access","test_owner_window"],cwd="/opt/ssh-mcp")
    signal.signal(signal.SIGTERM,handle_signal)
    signal.signal(signal.SIGINT,handle_signal)
    if mode=="qualification":
        dedicated_key(allow_create=True)
        print("READY FOR CONFIGURATION: dedicated public key available locally; no remote connection, no persistent listening port",flush=True)
        while not _stop_requested:
            time.sleep(0.5)
        return 0
    token=read_token(CFG/"universal-http-token")
    host=setup_ssh(opts)
    # Receipt of the versions before the owner window; they left the switch off on stop.
    OLD_STATE.unlink(missing_ok=True)
    listener=Listener(host,token)
    window=OwnerWindow(opts,ForjaLease(host,SSH/"config"),listener,STATE)
    listener.start()
    try:
        with create_panel(window) as panel:
            threading.Thread(target=panel.serve_forever,daemon=True).start()
            last,next_check=None,0.0
            while not _stop_requested:
                code=listener.failed()
                if code is not None:
                    return code
                if time.monotonic()>=next_check:
                    window.tick()
                    next_check=time.monotonic()+POLL_SECONDS
                    view=window.view()
                    now=(view["estado"],view.get("prazo",""),view.get("problema",""))
                    if now!=last:
                        print("SSH MCP ADMIN_WINDOW="+" ".join(x or "-" for x in now),flush=True)
                        last=now
                time.sleep(0.5)
        return 0
    finally:
        window.stop()
        listener.close()


if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyError,ValueError,OSError,AdminAccessError,subprocess.CalledProcessError) as exc:
        # Do not include arguments, file contents or credentials.
        fail("Configuration or transport check failed: "+type(exc).__name__)


