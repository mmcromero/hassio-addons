"""Prepare the one private persistent directory, then irreversibly drop UID."""
import os
import json
import stat
import sys
import subprocess
import time

def main():
    if os.geteuid() != 0:
        raise RuntimeError("Gateway startup requires initial root directory provisioning")
    parent = os.open("/data", os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(parent)
        if info.st_uid not in (0,10001) or info.st_mode & 0o022:
            raise ValueError("Gateway data directory is not protected")
        created = False
        try:
            os.mkdir("forja-oauth",0o700,dir_fd=parent)
            created = True
        except FileExistsError:
            pass
        fd = os.open("forja-oauth",os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW,dir_fd=parent)
        try:
            if created:
                os.fchown(fd,10001,10001); os.fchmod(fd,0o700); os.fsync(parent)
            info = os.fstat(fd)
            if (info.st_uid,info.st_gid,stat.S_IMODE(info.st_mode)) != (10001,10001,0o700):
                raise ValueError("Gateway grant directory is not protected")
        finally:
            os.close(fd)
    finally:
        os.close(parent)
    # The Supervisor writes options.json before every start. Read the
    # bounded, root-owned configuration via the already-verified /data fd;
    # do not add an HTTP or MCP endpoint for changing authorization.
    fd=os.open("/data/options.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        info=os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0,10001)
                or info.st_nlink!=1 or info.st_mode&0o022 or not 0<info.st_size<=16384):
            raise ValueError("manual_policy_file_invalid")
        raw=stream.read(16385)
        if len(raw)!=info.st_size:raise ValueError("manual_policy_file_changed")
    from manual_access import ManualPolicy
    options=json.loads(raw)
    ManualPolicy(options)
    os.environ["MCP_MANUAL_ACCESS_POLICY"]=json.dumps(options,separators=(",",":"))
    args=sys.argv[1:]
    if not args:
        # Dedicated operator secret storage and a group-connectable socket;
        # gateway cannot read the operator directory or write its socket dir.
        try:
            for path,mode,uid,gid in (("/data/operator-private",0o700,10002,10002),
                                      ("/run/mcp-operator",0o2750,10002,10001)):
                created=False
                try:os.mkdir(path,mode);created=True
                except FileExistsError:pass
                d=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                try:
                    if created:os.fchown(d,uid,gid);os.fchmod(d,mode)
                    st=os.fstat(d)
                    if (st.st_uid,st.st_gid,stat.S_IMODE(st.st_mode))!=(uid,gid,mode):raise ValueError("operator_directory_invalid")
                finally:os.close(d)
            sock="/run/mcp-operator/operation.sock"
            try:
                st=os.lstat(sock)
                if not stat.S_ISSOCK(st.st_mode) or st.st_uid!=10002:raise ValueError("operator_socket_invalid")
                os.unlink(sock)
            except FileNotFoundError:pass
            child=subprocess.Popen([sys.executable,"/opt/gateway/operator_worker.py"],user=10002,group=10002,
                    extra_groups=[10001],umask=0o077,close_fds=True,env={"PATH":"/usr/local/bin:/usr/bin:/bin","LANG":"C.UTF-8","PYTHONUNBUFFERED":"1","MCP_MANUAL_ACCESS_POLICY":os.environ["MCP_MANUAL_ACCESS_POLICY"]})
            for _ in range(30):
                if child.poll() is not None:break
                if os.path.exists(sock):break
                time.sleep(.1)
            if child.poll() is None and os.path.exists(sock):os.environ["MCP_OPERATOR_SOCKET"]=sock
        except (OSError,ValueError):
            print("OPERATOR_PRIVATE_SOCKET=UNAVAILABLE",flush=True)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)
    os.umask(0o077)
    if (os.getuid(), os.geteuid(), os.getgid()) != (10001,10001,10001):
        raise ValueError("Gateway privilege drop failed")
    args=sys.argv[1:]
    if args and (len(args)!=2 or args[0]!="--verify-forja-refresh"):
        raise ValueError("Unsupported gateway invocation")
    os.execv(sys.executable,[sys.executable,"/opt/gateway/gateway.py",*args])

if __name__ == "__main__":
    main()
