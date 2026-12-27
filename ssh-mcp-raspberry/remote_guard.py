"""Forced command for the dedicated Raspberry SSH public key. No agent-facing lease controls."""
from __future__ import annotations
import fcntl, http.client, json, os, re, secrets, selectors, signal, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path("/data/ssh-mcp-raspberry-guard")
PROTOCOL="rpi-ssh-guard-v1"
DURATIONS={15,30,60}
READ={"hostname":["hostname"],"id":["id"],"uname -m":["uname","-m"]}
WRITE={"ha store reload"}
SUPERVISOR_TOKEN=Path("/run/s6/container_environment/SUPERVISOR_TOKEN")
OWNER_INFO="/addons/45c28620_ssh_mcp_raspberry/info"
STORE_RELOAD="/store/reload"
MODES={"leitura","leitura_escrita","administracao"}
MAX_INPUT=65536
MAX_OUTPUT=262144
MAX_COMMAND=48000
class Denied(Exception):pass
def require(cond,code):
    if not cond:raise Denied(code)
def boot_id():return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
def secure_dir(path):
    s=path.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o700,"state_directory")
def secure_read(path,max_size=4096):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600 and 0<s.st_size<=max_size,"state_file")
        out=f.read(max_size+1);require(len(out)==s.st_size,"state_changed");return out
def atomic(path,value):
    fd,tmp=tempfile.mkstemp(prefix=".state-",dir=path.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,"wb") as f:
            f.write(json.dumps(value,sort_keys=True,separators=(",",":")).encode()+b"\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
class State:
    def __init__(self,root=ROOT,clock=time.monotonic,wall=time.time,boot=boot_id):
        self.root=Path(root);self.clock=clock;self.wall=wall;self.boot=boot
        self.root.mkdir(mode=0o700,exist_ok=True);secure_dir(self.root)
        self.path=self.root/"lease.json"
    def transact(self,action,duration=None):
        secure_dir(self.root); fd=os.open(self.root/"lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            s=os.fstat(fd);require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,"state_lock")
            fcntl.flock(fd,fcntl.LOCK_EX)
            try:raw=json.loads(secure_read(self.path))
            except FileNotFoundError:raw=None
            if raw is not None:
                require(type(raw) is dict and set(raw)=={"lease_id","boot","deadline","expires_at","duration_minutes"} and isinstance(raw["lease_id"],str) and re.fullmatch("[a-f0-9]{32}",raw["lease_id"]) and raw["duration_minutes"] in DURATIONS and type(raw["deadline"]) in (float,int) and type(raw["expires_at"]) is int,"lease_state")
            active=bool(raw and raw["boot"]==self.boot() and raw["deadline"]>self.clock() and raw["expires_at"]>self.wall())
            if action=="disable":
                if raw is not None:self.path.unlink()
                return {"status":"inactive"}
            if action=="enable":
                require(type(duration) is int and duration in DURATIONS,"duration")
                require(not active,"lease_already_active")
                raw={"lease_id":secrets.token_hex(16),"boot":self.boot(),"deadline":self.clock()+duration*60,"expires_at":int(self.wall())+duration*60,"duration_minutes":duration}
                atomic(self.path,raw);active=True
            require(action in ("enable","status"),"lease_action")
            return {"status":"active",**{k:raw[k] for k in ("lease_id","expires_at","duration_minutes")}} if active else {"status":"inactive"}
        finally:os.close(fd)

def command_args(mode,command):
    require(mode in MODES and isinstance(command,str) and 0<len(command.encode())<=MAX_COMMAND and "\x00" not in command,"command")
    if command in READ:return READ[command]
    if mode in {"leitura_escrita","administracao"} and command in WRITE:return None
    if mode=="administracao":
        # Intentionally privileged only with independent active owner lease.
        return ["/bin/bash","-ls"]
    raise Denied("command_not_allowed")

def _kill(p):
    try:os.killpg(p.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    try:p.wait(timeout=3)
    except subprocess.TimeoutExpired:pass

def run_bounded(argv,check=lambda:True,limit=MAX_OUTPUT,timeout=90,input_bytes=None):
    require(check(),"lease_required")
    # Admin script travels over encrypted SSH stdin and remains out of the
    # guard's process args; pass it as anonymous/private stdin to bash.
    script=None
    if input_bytes is not None:
        script=tempfile.TemporaryFile()
        script.write(input_bytes);script.seek(0)
    try:
        p=subprocess.Popen(argv,stdin=script if script is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True,
            env={"PATH":"/usr/local/bin:/usr/bin:/bin:/sbin","LANG":"C","HOME":"/root"})
    finally:
        if script is not None:script.close()
    sel=selectors.DefaultSelector();sel.register(p.stdout,selectors.EVENT_READ);data=bytearray();deadline=time.monotonic()+timeout
    try:
        while True:
            if not check():raise Denied("lease_revoked")
            if time.monotonic()>=deadline:raise Denied("command_timeout")
            events=sel.select(.2)
            if events:
                chunk=os.read(p.stdout.fileno(),min(8192,limit-len(data)+1))
                if not chunk:break
                data.extend(chunk);require(len(data)<=limit,"output_limit")
        rc=p.wait(timeout=max(.1,min(3,deadline-time.monotonic())))
        require(check(),"lease_revoked")
        return {"exit_code":rc,"output":bytes(data).decode("utf-8","replace")}
    except (BaseException,):
        _kill(p);raise
    finally:
        sel.close();p.stdout.close()
        if p.poll() is None:_kill(p)

def native_supervisor_token(path=None):
    # Existing Advanced SSH s6 service credential; never export to commands.
    fd=os.open(SUPERVISOR_TOKEN if path is None else path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        a=os.fstat(f.fileno())
        require(stat.S_ISREG(a.st_mode) and a.st_uid==0 and a.st_nlink==1 and not a.st_mode&0o022 and 0<a.st_size<4096,"supervisor_credential")
        raw=f.read(4096);require(len(raw)==a.st_size,"supervisor_credential")
    value=raw.decode("ascii").rstrip("\n")
    require(re.fullmatch(r"[!-~]{1,4095}",value),"supervisor_credential")
    return value
def native_supervisor(method,path):
    # Fixed routes only, no passthrough, no redirects, no outputs containing provider body.
    require((method,path) in {("GET",OWNER_INFO),("POST",STORE_RELOAD)},"supervisor_route")
    c=http.client.HTTPConnection("supervisor",timeout=5)
    try:
        c.request(method,path,headers={"Authorization":"Bearer "+native_supervisor_token()})
        with c.getresponse() as r:
            require(r.status==200,"supervisor_denied")
            raw=r.read(65537);require(len(raw)<=65536,"supervisor_response_limit")
        j=json.loads(raw);require(type(j) is dict and j.get("result")=="ok","supervisor_denied");return j.get("data")
    except Denied:raise
    except Exception:raise Denied("supervisor_unknown") from None
    finally:c.close()
def owner_selected(duration):
    # Independent target side witness reads only the exact registered slug.
    try:
        require(type(duration) is int and duration in DURATIONS,"duration")
        a=native_supervisor("GET",OWNER_INFO);o=a["options"];v=o["admin_access_duration"]
        return a["slug"]=="45c28620_ssh_mcp_raspberry" and type(o["admin_access"]) is bool and o["admin_access"] and o["mode"]=="universal" and (type(v) is int and v==duration or type(v) is str and v==str(duration))
    except Exception:return False
def reload_store(check=lambda:True):
    require(check(),"lease_required")
    native_supervisor("POST",STORE_RELOAD)
    require(check(),"lease_revoked")
    return {"exit_code":0,"output":"Supervisor store reload accepted"}
def dispatch(state,request,runner=run_bounded,owner=owner_selected):
    require(type(request) is dict and request.get("protocol")==PROTOCOL,"protocol")
    op=request.get("operation")
    if op=="probe":
        require(set(request)=={"protocol","operation"},"request_shape");return {"guard":PROTOCOL,"lease":state.transact("status")}
    if op in ("lease_status","lease_disable"):
        require(set(request)=={"protocol","operation"},"request_shape");return state.transact("status" if op=="lease_status" else "disable")
    if op=="lease_enable":
        require(set(request)=={"protocol","operation","duration_minutes"},"request_shape")
        duration=request["duration_minutes"];require(type(duration) is int and duration in DURATIONS and owner(duration),"owner_admin_disabled")
        return state.transact("enable",duration)
    require(op=="execute" and set(request)=={"protocol","operation","mode","command","lease_id"},"request_shape")
    mode=request["mode"];args=command_args(mode,request["command"]);lease=request["lease_id"]
    if mode=="administracao":
        require(type(lease) is str and re.fullmatch("[a-f0-9]{32}",lease),"lease_required")
        last=[0.0,False]
        def valid():
            current=state.transact("status")
            if current.get("status")!="active" or not secrets.compare_digest(current.get("lease_id",""),lease):return False
            now=time.monotonic()
            if last[0]==0.0 or now-last[0]>=2.0:
                last[:]=[now,owner(current["duration_minutes"])]
            return last[1]
        require(valid(),"lease_required")
        if args is None:return reload_store(valid)
        return runner(args,check=valid,timeout=900,input_bytes=request["command"].encode()+b"\n" if args==["/bin/bash","-ls"] else None)
    require(lease is None,"unexpected_lease")
    if args is None:return reload_store()
    return runner(args,timeout=60)

def main():
    try:
        require(os.geteuid()==0,"guard_identity")
        # The dedicated forced key can request only this constant command.
        require(sys.argv[1:]==["--forced-channel"],"forced_channel")
        raw=sys.stdin.buffer.read(MAX_INPUT+1);require(0<len(raw)<=MAX_INPUT,"request_limit")
        result=dispatch(State(),json.loads(raw));print(json.dumps({"ok":True,"result":result},ensure_ascii=False,separators=(",",":")))
    except Denied as exc:print(json.dumps({"ok":False,"error":str(exc)}))
    except Exception:print('{"ok":false,"error":"guard_failed"}')
if __name__=="__main__":main()
