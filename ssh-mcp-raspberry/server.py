"""Private service-owned SSH transport. One Raspberry target, caller modes enforced again."""
from __future__ import annotations
import base64,hmac,http.client,ipaddress,json,os,re,secrets,socket,stat,subprocess,threading,time,sys,signal,selectors,tempfile
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from panel import create_panel
from remote_guard import PROTOCOL,DURATIONS,READ,WRITE,MODES,MAX_COMMAND,Denied,require,secure_dir,secure_read,atomic

DATA=Path("/data");CFG=Path("/config");HOME=DATA/"ssh-raspberry";STATE=HOME/"owner-lease.json";PORT=8791;TICK=5
AGENT=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}\Z")
OPTIONS={"mode","host","ssh_user","ssh_port","admin_access","admin_access_duration","admin_access_indefinite"}
INDEFINITE="indefinido";CHOICES=("15","30","60",INDEFINITE)
TOOLS={"ssh_connect","ssh_execute","ssh_disconnect","ssh_list_sessions"}
MAX_RESPONSE=2*1024*1024
def duration(o):
    v=o["admin_access_duration"]
    require((type(v) is int and v in DURATIONS) or (type(v) is str and v in {"15","30","60"}),"duration")
    return int(v)
def choice(o):return INDEFINITE if o["admin_access_indefinite"] else str(duration(o))
def validate_options(o):
    require(type(o) is dict,"options")
    # Options saved before this version have no indefinite flag: never the default.
    o={"admin_access_indefinite":False,**o}
    require(set(o)==OPTIONS and o["mode"] in {"qualification","universal"} and type(o["admin_access"]) is bool and type(o["admin_access_indefinite"]) is bool,"options")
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
def supervisor_apply(before,after):
    # Compare, write once, read back. An ambiguous write is never repeated here.
    require(supervisor_options()==before,"owner_options_changed")
    if after!=before:supervisor("POST","/addons/self/options",{"options":after})
    require(supervisor_options()==after,"owner_options_unconfirmed")
def disabled(o):return {**o,"admin_access":False,"admin_access_indefinite":False}
def enabled(o,term):
    require(term in CHOICES,"duration")
    # Without end, a window already open keeps its lease size, so a command
    # running now is not cut by the change.
    size=term if term!=INDEFINITE else str(duration(o)) if o["admin_access"] else "60"
    return {**o,"admin_access":True,"admin_access_indefinite":term==INDEFINITE,"admin_access_duration":size}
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
# Home Assistant's own internal address for the host: it does not come from the router.
HOST_INTERNAL="172.30.32.1"
class Remote:
    """Reaches the one pinned host. The router may give it another address, so the
    internal one is tried first and the configured one after it. Neither is trusted:
    both must present the exact host key pinned by the owner for the configured host.
    """
    def __init__(self,o,runner=None):
        self.o=o;self.runner=runner or bounded_ssh;self.address=None
    def _address(self):
        # Only the harmless probe is ever tried on more than one address.
        if self.address:return self.address
        last=Denied("transport_unknown")
        for address in dict.fromkeys((HOST_INTERNAL,self.o["host"])):
            try:
                require(self._run(address,"probe",15).get("guard")==PROTOCOL,"target_guard")
                self.address=address;return address
            except Denied as e:
                if str(e)!="transport_unknown":raise
                last=e
        raise last
    def __call__(self,operation,timeout=15,**kwargs):
        address=self._address()
        try:return self._run(address,operation,timeout,**kwargs)
        except Denied as e:
            # Never replayed: the next call looks for the host again.
            if str(e)=="transport_unknown":self.address=None
            raise
    def _run(self,address,operation,timeout,**kwargs):
        packet=json.dumps({"protocol":PROTOCOL,"operation":operation,**kwargs},ensure_ascii=False,separators=(",",":")).encode();require(len(packet)<=65536,"request_limit")
        o=self.o
        pinned=o["host"] if o["ssh_port"]==22 else f"[{o['host']}]:{o['ssh_port']}"
        args=["/usr/bin/ssh","-F","/dev/null","-o","BatchMode=yes","-o","IdentitiesOnly=yes","-o","StrictHostKeyChecking=yes","-o","HostKeyAlgorithms=ssh-ed25519","-o","HostKeyAlias="+pinned,"-o","UserKnownHostsFile="+str(CFG/"known_hosts"),"-o","GlobalKnownHostsFile=/dev/null","-o","UpdateHostKeys=no","-o","ClearAllForwardings=yes","-o","ControlMaster=no","-o","ConnectTimeout=5","-o","ServerAliveInterval=5","-o","ServerAliveCountMax=2","-i",str(HOME/"id_ed25519"),"-l",o["ssh_user"],"-p",str(o["ssh_port"]),"-T",address,"rpi-guard-v1"]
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
    """Owner's administration window. The Supervisor option is the switch; this
    file keeps when it was turned on and when it ends, so a restart changes nothing.

    The guard on the host only knows leases of 15/30/60 minutes and checks the
    owner's switch by itself. A window (dated or without end) is therefore kept by
    one guard lease at a time: re-created after a host reboot and, only for the
    window without end, renewed. Failures deny access; they never flip the switch.
    """
    CLOCK_SLACK=60
    def __init__(self,o,remote,path=None,read=supervisor_options,apply=supervisor_apply,clock=time.time):
        self.o=o;self.remote=remote;self.path=Path(path or STATE);self.read=read;self.apply=apply;self.clock=clock
        self.lock=threading.RLock();self.command_lock=threading.Lock()
        self._off_verified=False;self._view={"estado":"verificando"}
        self._closing=None # reason of a switch-off the disk has not accepted yet
    # State file: {"version","status":"off"|"closing","reason"} or the active window.
    def _saved(self):
        """Returns (state, problem). Anything unreadable or unknown is a problem, never a window."""
        try:s=json.loads(secure_read(self.path))
        except FileNotFoundError:return None,"estado_ausente"
        except (Denied,OSError,ValueError):return None,"estado_invalido"
        try:
            require(type(s) is dict and s.get("version")==2,"local_lease_state")
            if s.get("status") in ("off","closing"):
                require(set(s)=={"version","status","reason"} and type(s["reason"]) is str and re.fullmatch("[a-z_]{0,40}",s["reason"]),"local_lease_state")
                return s,None
            require(s.get("status")=="active" and set(s)=={"version","status","choice","since","until","lease"} and s["choice"] in CHOICES and type(s["since"]) is int,"local_lease_state")
            require(s["until"] is None if s["choice"]==INDEFINITE else type(s["until"]) is int and s["until"]==s["since"]+int(s["choice"])*60,"local_lease_state")
            l=s["lease"]
            require(l is None or type(l) is dict and set(l)=={"lease_id","expires_at","duration_minutes"} and type(l["lease_id"]) is str and re.fullmatch("[a-f0-9]{32}",l["lease_id"]) and type(l["expires_at"]) is int and type(l["duration_minutes"]) is int and l["duration_minutes"] in DURATIONS,"local_lease_state")
            return s,None
        except (Denied,TypeError):return None,"estado_invalido"
    def _mark(self,status,reason=""):
        s={"version":2,"status":status,"reason":reason};atomic(self.path,s);return s
    def _status(self):return self.remote("lease_status")
    def _revoke(self):
        # No replay when mutation is ambiguous: readback only.
        try:r=self.remote("lease_disable")
        except Denied:r=self._status()
        require(r=={"status":"inactive"},"revocation_unconfirmed")
    def _open(self,term,previous=None):
        now=int(self.clock());lease=previous["lease"] if previous and previous["status"]=="active" else None
        s={"version":2,"status":"active","choice":term,"since":now,"until":None if term==INDEFINITE else now+int(term)*60,"lease":lease}
        atomic(self.path,s);self._off_verified=False;return s
    def _running(self,s):
        """The window is valid right now, by this host's clock."""
        now=self.clock()
        require(now>=s["since"]-self.CLOCK_SLACK,"clock_not_ready")
        return s["until"] is None or now<s["until"]
    def _close(self,options,reason):
        # "closing" first: a crash or a refused write can never reopen the window.
        # Without the Supervisor's answer (options None) the intention and the
        # revocation still count; a full disk does not stop the rest either.
        self._off_verified=False;self._closing=reason;unsaved=None
        try:self._mark("closing",reason)
        except OSError as e:unsaved=e
        try:self._revoke();self._off_verified=True
        except Denied:pass
        if options is None:return
        if options["admin_access"]:self.apply(options,disabled(options))
        if unsaved:raise unsaved
        self._mark("off",reason);self._closing=None
    def _ensure(self,options,s,commanding=False):
        """One valid guard lease for this window; returns it."""
        minutes=duration(options);current=self._status();lease=s["lease"]
        if lease and current=={"status":"active",**lease} and lease["duration_minutes"]==minutes:
            left=lease["expires_at"]-self.clock()
            # Long commands need a whole lease ahead; the periodic check renews earlier, when idle.
            enough=min(930,minutes*60-30) if commanding else min(1000,minutes*30)
            if left>=enough or s["until"] is not None and 0<left and lease["expires_at"]>=s["until"]:return lease
            if commanding:return self._renew(options,s,minutes)
            if not self.command_lock.acquire(blocking=False):return lease
            try:return self._renew(options,s,minutes)
            finally:self.command_lock.release()
        return self._renew(options,s,minutes,current)
    def _renew(self,options,s,minutes,current=None):
        if current!={"status":"inactive"}:self._revoke()
        now=self.clock();new=self.remote("lease_enable",duration_minutes=minutes)
        require(new.get("status")=="active" and new==self._status() and type(new.get("lease_id")) is str and re.fullmatch("[a-f0-9]{32}",new["lease_id"]) and new.get("duration_minutes")==minutes and type(new.get("expires_at")) is int and now<new["expires_at"]<=now+minutes*60+10,"lease_unconfirmed")
        lease={k:new[k] for k in ("lease_id","expires_at","duration_minutes")}
        s["lease"]=lease;atomic(self.path,s);return lease
    def _show(self,s,ready=False,problem=""):
        if self._closing is not None:s={"status":"closing","reason":self._closing}
        if s and s["status"]=="active":self._view={"estado":"ativo","prazo":s["choice"],"desde":s["since"],"ate":s["until"],"pronto":ready,"problema":problem}
        elif s:self._view={"estado":"desligado" if s["status"]=="off" else "desligando","motivo":s["reason"],"problema":problem}
        else:self._view={"estado":"indisponivel","problema":problem}
    def view(self):return dict(self._view)
    def tick(self):
        with self.lock:
            s=None;problem=""
            try:
                options=self.read();require(target(options)==target(self.o),"target_changed")
                s,damage=self._saved()
                if not options["admin_access"]:
                    if s is None or s["status"]!="off":
                        if self._closing is None:self._closing=s["reason"] if s and s["status"]=="closing" else ""
                        self._off_verified=False;self._mark("off",self._closing)
                    self._closing=None
                    if not self._off_verified:
                        if self._status()!={"status":"inactive"}:self._revoke()
                        self._off_verified=True
                elif self._closing is not None:self._close(options,self._closing)
                elif damage:self._close(options,damage)
                elif s["status"]=="closing":self._close(options,s["reason"])
                else:
                    # The owner has just switched it on, or picked another term.
                    if s["status"]=="off" or s["choice"]!=choice(options):s=self._open(choice(options),s)
                    if self._running(s):self._ensure(options,s)
                    else:self._close(options,"prazo")
            except Exception as e:problem=str(e) if isinstance(e,Denied) else "internal_error"
            s=self._saved()[0]
            self._show(s,s is not None and s["status"]=="active" and not problem,problem)
    def authorize(self):
        """Called holding command_lock, immediately before an administrative command."""
        with self.lock:
            options=self.read();require(target(options)==target(self.o) and options["admin_access"],"lease_required")
            s,damage=self._saved()
            require(self._closing is None and not damage and s["status"]=="active" and s["choice"]==choice(options) and self._running(s),"lease_required")
            return self._ensure(options,s,commanding=True)["lease_id"]
    # Owner panel only. No agent-facing route reaches these two methods.
    def switch_on(self,term,seen):
        with self.lock:
            require(term in CHOICES,"duration")
            options=self.read();require(target(options)==target(self.o),"target_changed")
            s,_=self._saved()
            require(seen==(s["since"] if s and s["status"]=="active" and self._closing is None else 0),"estado_mudou")
            # Nothing is saved before the Supervisor confirms: a refused change leaves
            # the window, its end or a pending switch-off exactly as they were.
            self.apply(options,enabled(options,term))
            self._open(term,s);self._closing=None;self.tick();return self.view()
    def switch_off(self):
        with self.lock:
            try:
                try:options=self.read()
                except Exception:self._close(None,"proprietario");raise
                self._close(options,"proprietario")
            except Exception as e:
                # The screen must not keep saying "on" until the next check.
                self._show(self._saved()[0],problem=str(e) if isinstance(e,Denied) else "internal_error");raise
            self.tick();return self.view()
    def close(self):
        # Shutdown is not the owner's decision: only stop what is running now. The
        # switch and the window stay as they are and are resumed at the next start.
        if not self.lock.acquire(timeout=3):return
        try:
            s,_=self._saved()
            # With no working path there is nothing to stop, and no time to look for one.
            if s and s["status"]=="active" and getattr(self.remote,"address",True):self.remote("lease_disable",timeout=4)
        except Exception:pass
        finally:self.lock.release()
class Broker:
    def __init__(self,remote,lease):
        self.remote=remote;self.lease=lease;self.sessions={};self.lock=threading.Lock();self.command_lock=lease.command_lock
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
    lease=Lease(o,remote);broker=Broker(remote,lease);stop=threading.Event()
    def monitor():
        # The host may still be booting: keep trying instead of giving up.
        last=None
        while not stop.is_set():
            lease.tick();v=lease.view()
            now=(v["estado"],v.get("prazo",""),v.get("problema",""))
            if now!=last:print("RPI_SSH=STATE "+" ".join(x or "-" for x in now),flush=True);last=now
            stop.wait(TICK)
    def terminate(*_):raise SystemExit(0)
    signal.signal(signal.SIGTERM,terminate);signal.signal(signal.SIGINT,terminate)
    try:
        with create_server(token,broker) as srv,create_panel(lease) as panel:
            threading.Thread(target=monitor,daemon=True).start()
            threading.Thread(target=panel.serve_forever,daemon=True).start()
            print("RPI_SSH=PRIVATE_READY",flush=True);srv.serve_forever()
    finally:stop.set();lease.close()
if __name__=="__main__":
    try:main()
    except (Denied,OSError,ValueError,subprocess.SubprocessError):print("RPI_SSH=BLOCKED",flush=True);sys.exit(1)
