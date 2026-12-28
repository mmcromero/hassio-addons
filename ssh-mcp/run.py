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
import time
from pathlib import Path

from admin_access import (AdminAccessError,matches_local_lease,read_local_state,remote_disable,remote_enable,remote_status,remove_local_state,supervisor_read_options,supervisor_set_admin_access,validate_duration,write_local_state)
from ssh_start import HOME
from universal_http import launch_http, read_token

DATA = Path("/data")
CFG = Path("/config")
SSH = HOME / ".ssh"
STATE = DATA / "admin-lease.json"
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



def supervisor_disable_admin():
    try:
        supervisor_set_admin_access(False)
        # A confirmed persisted off state permits a later explicit owner toggle.
        # A stale local options file cannot regrant: prepare_profile checks Supervisor.
        remove_local_state(STATE)
        print("SSH MCP ADMIN_ACCESS_OPTION=DISABLED", flush=True)
        return True
    except AdminAccessError as exc:
        print("SSH MCP ADMIN_ACCESS_OPTION_UPDATE=FAILED code=" + str(exc), flush=True)
        return False


def mark_state(status, lease=None):
    write_local_state(STATE, status, lease)


def revoke_remote(host):
    result = remote_disable(host, SSH / "config")
    print("SSH MCP ADMIN_LEASE=REVOKED", flush=True)
    return result


def prepare_profile(opts, host):
    """Return (admin_enabled, blocked_until_user_toggles_off)."""
    requested = bool(opts.get("admin_access", False))
    if requested:
        try:
            live = supervisor_read_options()
            if not live["admin_access"]:
                requested = False
            elif any(live[k] != opts.get(k) for k in ("mode", "host", "ssh_user", "ssh_port")) or validate_duration(live["admin_access_duration"]) != validate_duration(opts.get("admin_access_duration",30)):
                raise AdminAccessError("owner_options_changed")
        except AdminAccessError as exc:
            try: remote_disable(host, SSH / "config")
            except AdminAccessError: pass
            mark_state("expired")
            print("SSH MCP ADMIN_LEASE=FAIL_CLOSED code=" + str(exc), flush=True)
            return False, True
    try:
        local = read_local_state(STATE)
    except AdminAccessError as exc:
        try:
            remote_disable(host, SSH / "config")
        except AdminAccessError:
            pass
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=LOCAL_STATE_UNTRUSTED code=" + str(exc), flush=True)
        return False, True

    if not requested:
        try:
            remote = remote_status(host, SSH / "config")
            if remote.get("status") == "active":
                revoke_remote(host)
        except AdminAccessError as exc:
            print("SSH MCP ADMIN_LEASE=STATUS_UNAVAILABLE code=" + str(exc), flush=True)
        remove_local_state(STATE)
        return False, False

    if local is not None:
        if local.get("status") in {"expired", "revoked"}:
            supervisor_disable_admin()
            return False, True
        try:
            remote = remote_status(host, SSH / "config")
        except AdminAccessError as exc:
            mark_state("expired")
            supervisor_disable_admin()
            print("SSH MCP ADMIN_LEASE=FAIL_CLOSED code=" + str(exc), flush=True)
            return False, True
        if matches_local_lease(local, remote):
            print("SSH MCP ADMIN_LEASE=RESUMED expires_at=" + str(local["expires_at"]), flush=True)
            return True, False
        mark_state("expired")
        try:
            if remote.get("status") == "active":
                revoke_remote(host)
        except AdminAccessError:
            pass
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=EXPIRED_OR_MISMATCH", flush=True)
        return False, True

    # No local receipt means this is not a resumable lease. An active remote
    # lease is orphaned and must be revoked rather than silently extended.
    try:
        remote = remote_status(host, SSH / "config")
    except AdminAccessError as exc:
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=FAIL_CLOSED code=" + str(exc), flush=True)
        return False, True
    if remote.get("status") == "active":
        try:
            revoke_remote(host)
        except AdminAccessError:
            pass
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=ORPHAN_REVOKED", flush=True)
        return False, True

    try:
        duration = validate_duration(opts.get("admin_access_duration", 30))
        lease = remote_enable(host, SSH / "config", duration)
        mark_state("active", lease)
        print("SSH MCP ADMIN_LEASE=ACTIVE duration_minutes=" + str(duration)
              + " expires_at=" + str(lease["expires_at"]), flush=True)
        return True, False
    except AdminAccessError as exc:
        mark_state("expired")
        supervisor_disable_admin()
        print("SSH MCP ADMIN_LEASE=ACTIVATION_FAILED code=" + str(exc), flush=True)
        return False, True



def selected_mode(opts):
    mode=opts.get("mode")
    if mode not in ("qualification","universal"):
        fail("Only qualification or native universal mode is supported; use previous version for rollback")
    if mode=="qualification" and opts.get("admin_access",False):
        fail("Administrative lease requires operational native mode")
    return mode


def stop_process(proc):
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=8)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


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
    run_checked(["timeout","60","/usr/bin/python3","-m","unittest","-q","test_universal_http","test_independent_runtime","test_admin_access"],cwd="/opt/ssh-mcp")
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
    profile, blocked=prepare_profile(opts,host)
    def launch(admin_enabled):
        return launch_http(host,token,admin_enabled)
    proc=None
    last_status_check = 0.0
    last_options_check = 0.0

    try:
        proc=launch(profile)
        while not _stop_requested:
            if proc.poll() is not None:
                return int(proc.returncode or 1)
    
            now = time.monotonic()
            if now - last_options_check >= POLL_SECONDS:
                last_options_check = now
                try:
                    current = read_options()
                except (OSError, ValueError):
                    if profile:raise AdminAccessError("owner_options_unavailable")
                    current = {"admin_access":False}
                requested = bool(current.get("admin_access", False))
                if profile and not requested:
                    try:
                        revoke_remote(host)
                        remove_local_state(STATE)
                    except AdminAccessError:
                        mark_state("revoked")
                    stop_process(proc)
                    profile = False
                    blocked = False
                    proc = launch(False)
                    last_status_check = 0.0
                    continue
                if not profile and not requested:
                    blocked = False
                    try:
                        remove_local_state(STATE)
                    except AdminAccessError as exc:
                        print("SSH MCP ADMIN_LOCAL_STATE=FAILED code=" + str(exc), flush=True)
                if not profile and requested and not blocked:
                    profile, blocked = prepare_profile(current, host)
                    if profile:
                        stop_process(proc)
                        proc = launch(True)
                        last_status_check = 0.0
                        continue
    
            if profile and now - last_status_check >= POLL_SECONDS:
                last_status_check = now
                try:
                    local = read_local_state(STATE)
                    remote = remote_status(host, SSH / "config")
                    if not matches_local_lease(local, remote):
                        raise AdminAccessError("admin_lease_expired_or_changed")
                except AdminAccessError as exc:
                    try:
                        remote_disable(host, SSH / "config")
                    except AdminAccessError:
                        pass
                    mark_state("expired")
                    supervisor_disable_admin()
                    print("SSH MCP ADMIN_LEASE=EXPIRED code=" + str(exc), flush=True)
                    stop_process(proc)
                    profile = False
                    blocked = True
                    proc = launch(False)
                    continue
    
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        return 0
    finally:
        try:
            if profile:
                try:revoke_remote(host)
                except AdminAccessError:pass
                try:mark_state("revoked")
                finally:supervisor_disable_admin()
        finally:
            if proc is not None:stop_process(proc)


if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyError,ValueError,OSError,AdminAccessError,subprocess.CalledProcessError) as exc:
        # Do not include arguments, file contents or credentials.
        fail("Configuration or transport check failed: "+type(exc).__name__)


