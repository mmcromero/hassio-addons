"""Local Unix IPC for project publication. No remote endpoint or shell.

The root helper trusts the authenticated MCP worker UID, not its callers;
the worker constructs agent from the already authenticated principal.
Only this one bounded operation is accepted, never file content or paths
outside that agent's folder. Root retains exclusive registry write access.
"""
import json, os, socket, stat, struct, sys, time
from pathlib import Path
from wiki import WikiError, _unique
CAP=16*1024
TIMEOUT=5

def receive(s):
    deadline=time.monotonic()+TIMEOUT
    def exact(n):
        b=bytearray()
        while len(b)<n:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError("frame_timeout")
            s.settimeout(remaining);p=s.recv(n-len(b))
            if not p: raise ValueError('truncated')
            b.extend(p)
        return bytes(b)
    n=struct.unpack('!I',exact(4))[0]
    if not 0<n<=CAP:raise ValueError('invalid_size')
    return json.loads(exact(n),object_pairs_hook=_unique)

def send(s,obj):
    raw=json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
    if not 0<len(raw)<=CAP:raise ValueError('invalid_size')
    s.settimeout(TIMEOUT);s.sendall(struct.pack('!I',len(raw))+raw)

def connect(path):
    s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        s.settimeout(TIMEOUT);s.connect(str(path));return s
    except BaseException:
        s.close();raise

def project_request(path,agent,filename,digest=None,*,helper_uid=0):
    try:
        with connect(path) as s:
            s.settimeout(TIMEOUT)
            # The client also authenticates the root helper.
            _,uid,_=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
            if uid!=helper_uid:raise ValueError('helper_identity')
            send(s,{'agent':agent,'filename':filename,'digest':digest})
            r=receive(s)
            if type(r) is not dict or set(r) not in ({'result'},{'error'}):raise ValueError('invalid_response')
            if 'error' in r:raise WikiError('Revisão não confirmada: confira projeto, evidência própria, digest e revisão atual antes de repetir.')
            return r['result']
    except WikiError:raise
    except (OSError,ValueError,TypeError,RecursionError):
        # No raw path, traceback, proposal, content or identity hash.
        raise WikiError('Publicação sem confirmação; consulte a revisão atual antes de repetir.') from None

def handle(conn,vault,agents,*,owner,group,peer_uid):
    from wiki_project import operate, ProjectVault
    conn.settimeout(TIMEOUT)
    _,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if uid!=peer_uid:return
    try:
        r=receive(conn)
        if type(r) is not dict or set(r)!={'agent','filename','digest'} or type(r['agent']) is not str or r['agent'] not in agents:
            raise ValueError('invalid_request')
        result=operate(ProjectVault(vault,peer_uid,group),r['agent'],r['filename'],r['digest'],owner=owner,group=group)
    except (ValueError,OSError,TypeError,UnicodeError,RecursionError):
        # Fixed error; we do not log or send content and filesystem paths.
        try:send(conn,{'error':'project_revision_denied'})
        except (OSError,ValueError):pass
        return
    try:send(conn,{'result':result})
    except (OSError,ValueError):pass

def serve(path,vault,agents,*,owner=0,group=10001,peer_uid=10001):
    path=Path(path)
    st=path.parent.lstat()
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid!=owner or st.st_gid!=group
        or stat.S_IMODE(st.st_mode)!=0o750 or os.geteuid()!=owner):
        raise ValueError('socket_directory_identity')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
        server.bind(str(path))
        os.chown(path,owner,group);os.chmod(path,0o660)
        server.listen(8)
        while True:
            conn,_=server.accept()
            with conn:handle(conn,vault,agents,owner=owner,group=group,peer_uid=peer_uid)

def main():
    # Fixed vault and identities; only the private runtime socket is dynamic.
    from server import Vault
    cfg=Path('/config/identities.json')
    st=cfg.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_nlink!=1
        or st.st_mode&0o022 or st.st_size>CAP):raise ValueError('identity_file')
    with cfg.open() as f: identities=json.load(f,object_pairs_hook=_unique)
    if type(identities) is not dict or not identities:raise ValueError('identities')
    vault=Vault(Path('/config/bridge/vault'))
    agents=set(identities)
    # Only admit resource folders already present when the optional private
    # service cert is provisioned. No new legacy digests are needed.
    try:
        from delegated_mtls import existing_actors, configuration
        configuration()
        agents.update(existing_actors(vault))
    except (OSError,ValueError,TypeError):pass  # legacy publisher stays healthy
    serve(sys.argv[1],vault,frozenset(agents))

if __name__=='__main__': main()
