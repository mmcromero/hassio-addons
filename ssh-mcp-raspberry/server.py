"""Private service-owned SSH transport. One Raspberry target, caller modes enforced again."""
from __future__ import annotations
import base64,hmac,http.client,ipaddress,json,os,re,secrets,socket,stat,subprocess,threading,time,sys,signal,selectors,tempfile
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from remote_guard import PROTOCOL,DURATIONS,READ,WRITE,MODES,MAX_COMMAND,Denied,require,secure_dir,secure_read,atomic

DATA=Path("/data");CFG=Path("/config");HOME=DATA/"ssh-raspberry";STATE=HOME/"owner-lease.json";PORT=8791
AGENT=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}\Z")
OPTIONS={"mode","host","ssh_user","ssh_port","admin_access","admin_access_duration"}
TOOLS={"ssh_connect","ssh_execute","ssh_disconnect","ssh_list_sessions"}
MAX_RESPONSE=2*1024*1024
def duration(o):
    v=o["admin_access_duration"]
    require((type(v) is int and v in DURATIONS) or (type(v) is str and v in {"15","30","60"}),"duration")
    return int(v)
def validate_options(o):
    # Rollback of dev.4: ignore its extra option, which this code does not know.
    if type(o) is dict:o={k:v for k,v in o.items() if k!="admin_access_indefinite"}
    require(type(o) is dict and set(o)==OPTIONS and o["mode"] in {"qualification","universal"} and type(o["admin_access"]) is bool  ,"options")
    o={**o,"admin_access_duration":str(duration(o))}
    require(type(o["host"]) is str and type(o["ssh_user"]) is str and type(o["ssh_port"]) is int and 1<=o["ssh_port"]<=65535,"target")
    if o["mode"]=="qualification":
        require(not o["admin_access"],"qualification_admin");return o
    try:ip=ipaddress.IPv4Address(o["host"])
    except ValueError:raise Denied("target")
    require(any(ip in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","100.64.0.0/10")) and str(ip)==o["host"] and re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}",o["ssh_user"]) and o["ssh_user"]!="root","target")
    return o
def target(o):return (o["mode"],o["host"],o["ssh_user"],o["ssh_port"])
def own_options():
    p=DATA/"options.json";fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        i=os.fstat(f.fileno());require(stat.S_ISREG(i.st_mode) and i.st_uid==0 and i.st_nlink==1 and not i.st_mode&0o022 and 0<i.st_size<=65536,"options_file")
        raw=f.read(65537);require(len(raw)==i.st_size,"options_file")
    return validate_options(json.loads(raw))
class SocketHTTP(http.client.HTTPConnection):
    def __init__(self,path):super().__init__("supervisor",timeout=5);self.path=path
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.settimeout(5);self.sock.connect(self.path)
def supervisor(method,path,body=None):
    require((method,path) in {("GET","/addons/self/info"),("POST","/addons/self/options")},"supervisor_route")
    headers={"Content-Type":"application/json"}
    native=os.environ.get("SUPERVISOR_SOCKET")
    if native:conn=SocketHTTP(native)
    else:
        token=os.environ.get("SUPERVISOR_TOKEN");require(bool(token),"supervisor_unavailable")
        headers["Authorization"]="Bearer "+token;conn=http.client.HTTPConnection("supervisor",timeout=5)
    try:
        conn.request(method,path,body=None if body is None else json.dumps(body).encode(),headers=headers)
        with conn.getresponse() as res:
            require(res.status==200,"supervisor_unavailable");raw=res.read(65537);require(len(raw)<=65536,"supervisor_limit")
        j=json.loads(raw);require(j.get("result")=="ok","supervisor_unavailable");return j.get("data")
    finally:conn.close()
def supervisor_options():
    data=supervisor("GET","/addons/self/info");return validate_options(data["options"])
def supervisor_disable(before):
    if not before["admin_access"]:return
    require(supervisor_options()==before,"owner_options_changed")
    after={**before,"admin_access":False};supervisor("POST","/addons/self/options",{"options":after});require(supervisor_options()==after,"owner_options_unconfirmed")
def qualification_self_check(local):
    # Exercise only the app's own default Self API. No option is changed and
    # no privilege is requested. An ambiguous POST is never auto-repeated.
    live=supervisor_options()
    require(live["mode"]=="qualification" and live["admin_access"] is False and target(live)==target(local) and duration(live)==duration(local),"qualification_options")
    require(supervisor_options()==live,"owner_options_changed")
    supervisor("POST","/addons/self/options",{"options":live})
    require(supervisor_options()==live,"qualification_options_unconfirmed")
    print("RPI_SSH=SELF_OPTIONS_PASS",flush=True)
def token_from(path):
    raw=secure_read(path,44).decode("ascii").rstrip("\n");require(TOKEN.fullmatch(raw),"credential");return raw
def validate_host_pin(text,host):
    rows=text.strip().splitlines()
    require(len(rows)==1,"host_pin")
    fields=rows[0].split()
    require(len(fields)==3 and fields[0]==host and fields[1]=="ssh-ed25519","host_pin")
    try:b=base64.b64decode(fields[2],validate=True)
    except ValueError:raise Denied("host_pin")
    require(len(b)==51 and b[:19]==b"\0\0\0\x0bssh-ed25519\0\0\0\x20","host_pin")
def init_files(o):
    HOME.mkdir(mode=0o700,exist_ok=True);secure_dir(HOME)
    key=HOME/"id_ed25519"
    if o["mode"]=="qualification":
        if not key.exists():
            subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-C","ha-ssh-mcp-raspberry","-f",str(key)],check=True)
        secure_read(key,8192);require(not key.with_suffix(".pub").is_symlink() and key.with_suffix(".pub").is_file(),"public_key_missing")
        print("RPI_SSH=QUALIFICATION_KEY_READY",flush=True);return
    secure_read(key,8192)
    pin=CFG/"known_hosts"
    raw=secure_read(pin,65536)
    host=o["host"] if o["ssh_port"]==22 else f"[{o['host']}]:{o['ssh_port']}"
    validate_host_pin(raw.decode("ascii"),host)
    subprocess.run(["ssh-keygen","-F",host,"-f",str(pin)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
def bounded_ssh(argv,*,input,timeout,env,**_):
    # Packet is not in argv/environment and output is bounded before buffering.
    with tempfile.TemporaryFile() as req:
        req.write(input);req.seek(0)
        p=subprocess.Popen(argv,stdin=req,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True,env=env)
        sel=selectors.DefaultSelector();sel.register(p.stdout,selectors.EVENT_READ);out=bytearray();deadline=time.monotonic()+timeout
        try:
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise Denied("transport_unknown")
                if not sel.select(min(remaining,0.5)):continue
                b=os.read(p.stdout.fileno(),min(8192,MAX_RESPONSE-len(out)+1))
                if not b:break
                out.extend(b);require(len(out)<=MAX_RESPONSE,"response_limit")
            rc=p.wait(timeout=max(.1,deadline-time.monotonic()));return subprocess.CompletedProcess(argv,rc,bytes(out),b"")
        finally:
            sel.close();p.stdout.close()
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:pass
class Remote:
    def __init__(self,o,runner=bounded_ssh):
        self.o=o;self.runner=runner
    def __call__(self,operation,timeout=15,**kwargs):
        packet=json.dumps({"protocol":PROTOCOL,"operation":operation,**kwargs},ensure_ascii=False,separators=(",",":")).encode();require(len(packet)<=65536,"request_limit")
        o=self.o
        args=["/usr/bin/ssh","-F","/dev/null","-o","BatchMode=yes","-o","IdentitiesOnly=yes","-o","StrictHostKeyChecking=yes","-o","HostKeyAlgorithms=ssh-ed25519","-o","UserKnownHostsFile="+str(CFG/"known_hosts"),"-o","GlobalKnownHostsFile=/dev/null","-o","CheckHostIP=yes","-o","UpdateHostKeys=no","-o","ClearAllForwardings=yes","-o","ControlMaster=no","-o","ConnectTimeout=5","-o","ServerAliveInterval=5","-o","ServerAliveCountMax=2","-i",str(HOME/"id_ed25519"),"-l",o["ssh_user"],"-p",str(o["ssh_port"]),"-T",o["host"],"rpi-guard-v1"]
        try:
            r=self.runner(args,input=packet,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False,env={"PATH":"/usr/bin:/bin","HOME":str(HOME),"LANG":"C"})
            require(r.returncode==0 and len(r.stdout)<=MAX_RESPONSE,"transport_unknown")
            x=json.loads(r.stdout);require(type(x) is dict,"guard_response")
            if x.get("ok") is not True:
                error=x.get("error");raise Denied(error if isinstance(error,str) and re.fullmatch("[a-z0-9_]{1,60}",error) else "guard_rejected")
            result=x.get("result");require(type(result) is dict,"guard_response")
            return result
        except (OSError,subprocess.TimeoutExpired,ValueError) as e:raise Denied("transport_unknown") from None
class Lease:
    def __init__(self,o,remote,path=STATE,read=supervisor_options,disable=supervisor_disable,clock=time.time):
        self.o=o;self.remote=remote;self.path=Path(path);self.read=read;self.disable=disable;self.clock=clock;self.lock=threading.RLock();self._off_verified=False
    def _saved(self):
        try:s=json.loads(secure_read(self.path))
        except FileNotFoundError:return None
        require(type(s) is dict and set(s) in ({"status"},{"status","lease_id","expires_at","duration_minutes"}) and s.get("status") in ("active","expired"),"local_lease_state");return s
    def _mark(self,s):atomic(self.path,s)
    def _status(self):return self.remote("lease_status")
    def _matches(self,a,b):
        return bool(a and a.get("status")=="active" and b.get("status")=="active" and a==b and type(a.get("expires_at")) is int and a["expires_at"]>self.clock() and re.fullmatch("[a-f0-9]{32}",a.get("lease_id","")) and type(a.get("duration_minutes")) is int and a["duration_minutes"] in DURATIONS)
    def _revoke(self):
        # No replay when mutation is ambiguous: readback only.
        try:r=self.remote("lease_disable")
        except Denied:r=self._status()
        require(r=={"status":"inactive"},"revocation_unconfirmed")
    def _expire(self,options=None):
        self._mark({"status":"expired"})
        try:
            if self._status()!={"status":"inactive"}:self._revoke()
        finally:
            if options and options["admin_access"]:self.disable(options)
    def tick(self):
        with self.lock:
            options=None
            try:
                options=self.read();require(target(options)==target(self.o),"owner_options_changed")
                local=self._saved()
                if not options["admin_access"]:
                    if self._off_verified and local is None:return
                    remote=self._status()
                    if remote!={"status":"inactive"}:self._revoke()
                    if local:self.path.unlink()
                    self._off_verified=True;return
                self._off_verified=False
                remote=self._status()
                if local is not None:
                    if self._matches(local,remote) and local["duration_minutes"]==duration(options):return
                    self._expire(options);return
                # Orphan => disable; never silently renew an existing host lease.
                if remote!={"status":"inactive"}:self._expire(options);return
                require(self.read()==options,"owner_options_changed")
                self._mark({"status":"expired"}) # crash/ambiguous activation cannot be replayed
                now=self.clock();new=self.remote("lease_enable",duration_minutes=duration(options))
                require(self._matches(new,self._status()) and new["duration_minutes"]==duration(options) and new["expires_at"]<=now+duration(options)*60+10,"lease_unconfirmed")
                self._mark(new)
            except Exception:
                try:self._expire(options)
                except Exception:pass
    def authorize(self):
        with self.lock:
            options=self.read();require(target(options)==target(self.o) and options["admin_access"],"lease_required")
            local=self._saved();require(self._matches(local,self._status()) and local["duration_minutes"]==duration(options),"lease_required");return local["lease_id"]
    def close(self):
        with self.lock:
            try:self._expire(self.read())
            except Exception:pass
class Broker:
    def __init__(self,remote,lease):
        self.remote=remote;self.lease=lease;self.sessions={};self.lock=threading.Lock();self.command_lock=threading.Lock()
    def request(self,agent,mode,tool,args):
        require(isinstance(agent,str) and AGENT.fullmatch(agent) and mode in MODES and tool in TOOLS and type(args) is dict,"request_shape")
        with self.lock:
            own=self.sessions.get(agent)
            if tool=="ssh_connect":
                require(not args,"target_override")
                if not own:
                    require(self.remote("probe").get("guard")==PROTOCOL,"target_guard")
                    own=secrets.token_urlsafe(24);self.sessions[agent]=own
                return {"session_id":own,"target":"raspberry-ha"}
            if tool=="ssh_list_sessions":
                require(not args,"request_shape");return {"sessions":[{"session_id":own,"target":"raspberry-ha"}] if own else []}
            require(own and type(args.get("session_id")) is str and hmac.compare_digest(args["session_id"],own),"session_not_owned")
            if tool=="ssh_disconnect":
                require(set(args)=={"session_id"},"request_shape");del self.sessions[agent];return {"disconnected":True}
            require(set(args)=={"session_id","command"},"request_shape")
        cmd=args["command"];require(isinstance(cmd,str) and 0<len(cmd.encode())<=MAX_COMMAND and "\x00" not in cmd,"command")
        # No user-controlled lease or transport methods; validate at both ends.
        if mode=="leitura":require(cmd in READ,"command_not_allowed")
        if mode=="leitura_escrita":require(cmd in READ or cmd in WRITE,"command_not_allowed")
        require(self.command_lock.acquire(blocking=False),"target_busy")
        try:
            with self.lock:
                require(self.sessions.get(agent)==own,"session_not_owned")
            lease_id=self.lease.authorize() if mode=="administracao" else None
            result=self.remote("execute",timeout=920 if mode=="administracao" else 75,mode=mode,command=cmd,lease_id=lease_id)
            require(set(result)=={"exit_code","output"} and type(result["exit_code"]) is int and isinstance(result["output"],str) and len(result["output"].encode())<=262144*3,"command_response")
            return result
        finally:self.command_lock.release()
def create_server(token,broker):
    budget=threading.BoundedSemaphore(8)
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(10)
        def log_message(self,*args):pass
        def reply(self,status,obj):
            b=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode();self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
        def do_POST(self):
            if not budget.acquire(blocking=False):
                self.reply(503,{"ok":False,"error":"busy"});return
            try:
                require(self.path=="/v1/operation" and len(self.headers.get_all("Authorization",[]))==1 and hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+token),"unauthorized")
                n=int(self.headers.get("Content-Length","0"));require(0<n<=65536,"request_limit")
                req=json.loads(self.rfile.read(n));require(type(req) is dict and set(req)=={"actor","mode","tool","arguments"},"request_shape")
                result=broker.request(req["actor"],req["mode"],req["tool"],req["arguments"])
                # A command must never echo the private service transport key.
                require(token not in json.dumps(result,ensure_ascii=False),"private_response")
                self.reply(200,{"ok":True,"result":result})
            except Denied as e:self.reply(403,{"ok":False,"error":str(e)})
            except Exception:self.reply(500,{"ok":False,"error":"internal_error"})
            finally:budget.release()
    class HttpServer(ThreadingHTTPServer):
        daemon_threads=True
        def handle_error(self,*args):pass
    return HttpServer(("0.0.0.0",PORT),Handler)
def main():
    o=own_options();init_files(o)
    if o["mode"]=="qualification":
        qualification_self_check(o)
        while True:time.sleep(1)
    token=token_from(CFG/"universal-http-token");remote=Remote(o)
    require(remote("probe").get("guard")==PROTOCOL,"target_guard")
    lease=Lease(o,remote);broker=Broker(remote,lease);stop=threading.Event()
    def monitor():
        while not stop.is_set():
            lease.tick();stop.wait(5)
    threading.Thread(target=monitor,daemon=True).start()
    def terminate(*_):raise SystemExit(0)
    signal.signal(signal.SIGTERM,terminate);signal.signal(signal.SIGINT,terminate)
    try:
        with create_server(token,broker) as srv:
            print("RPI_SSH=PRIVATE_READY",flush=True);srv.serve_forever()
    finally:stop.set();lease.close()
if __name__=="__main__":
    try:main()
    except (Denied,OSError,ValueError,subprocess.SubprocessError):print("RPI_SSH=BLOCKED",flush=True);sys.exit(1)
