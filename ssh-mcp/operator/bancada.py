"""Bench: the real service, the real upstream MCP server, real ssh and sshd, and the
Forja's real root helper. Only the Supervisor, sudo and systemd are imitated.

Needs a disposable Linux machine, as root, with: the ssh-mcp binary, /sbin/su-exec,
sshd, /opt/ssh-mcp pointing at this folder, an unused address 10.99.0.1 on loopback,
an ordinary account (BENCH_USER) and the helper scripts/operator/ssh_mcp_admin.py of
factory-runner-agent (BENCH_HELPER). It creates and removes /data and /config.
"""
import http.client,http.server,json,os,pwd,shutil,signal,socketserver,subprocess,sys,threading,time
from pathlib import Path
APP=Path("/opt/ssh-mcp");USER=os.environ.get("BENCH_USER","bancada");HELPER=Path(os.environ["BENCH_HELPER"])
DATA,CFG=Path("/data"),Path("/config");HOST="10.99.0.1";PANEL=8792;ROOT=Path("/var/tmp/bancada-forja")
GUARD='''#!/usr/bin/python3 -IB
import os,signal,subprocess,sys,types
from pathlib import Path
sys.path.insert(0,{root!r})
import ssh_mcp_admin as h
root=Path({root!r});u=os.getuid();jobs=root/"state-jobs"
if (root/"down").exists():sys.exit(255)
def command(args,timeout=10,check=False):
    if "kill" in args:
        for p in jobs.iterdir():
            try:os.killpg(int(p.name),signal.SIGKILL)
            except ProcessLookupError:pass
            p.unlink(missing_ok=True)
    return types.SimpleNamespace(returncode=0)
h.STATE_DIR=root/"state";lease=h.STATE_DIR/"lease.json";boot=(root/"boot").read_text()
secure,read=h._secure_state_directory,h.read_lease
h._secure_state_directory=lambda p,_=0:secure(p,u)
h.read_lease=lambda path=lease,expected_uid=u:read(path,u)
c=os.environ.get("SSH_ORIGINAL_COMMAND","");k={{"path":lease,"runner":command}}
if c=="ssh-mcp-admin-status":r=h.status(boot_id=boot,**k)
elif c.startswith("ssh-mcp-admin-enable-"):r=h.create_lease(c[21:],boot_id=boot,owner_uid=u,owner_gid=os.getgid(),**k)
elif c=="ssh-mcp-admin-disable":h.revoke(**k);r={{"status":"inactive"}}
elif c in ("hostname","id","uname -m"):os.execvp("sh",["sh","-c",c])
elif h.status(boot_id=boot,**k)["status"]=="active":
    p=subprocess.Popen(["/bin/bash","-c",c],start_new_session=True);(jobs/str(p.pid)).touch();code=p.wait();(jobs/str(p.pid)).unlink(missing_ok=True);sys.exit(code if code>=0 else 137)
else:print("SSH_MCP_COMMAND_DENIED",file=sys.stderr);sys.exit(126)
print(h.STATUS_PREFIX+__import__("json").dumps(r))
'''
SERVICE='''
import sys
sys.path.insert(0,"/opt/ssh-mcp")
import owner_window,panel,run,universal_http as u
real=u.arguments
def arguments(*a):
    r=real(*a);r[r.index("--rate-limit")+1]="6000";return r
u.arguments=arguments
panel.SUPERVISOR_IP="127.0.0.1";run.POLL_SECONDS={poll};owner_window.STEADY_CHECK={steady};owner_window.RENEW_BELOW={renew}
sys.exit(run.main())
'''
def sh(*a):subprocess.run(a,check=True,stdout=subprocess.DEVNULL)
class Bench:
    def __init__(self,poll=0.3,steady=1,renew=1800):
        if any(p.exists() for p in (DATA,CFG,ROOT)):raise SystemExit("bench folders already exist")
        for p in (DATA,CFG,ROOT):p.mkdir(mode=0o755)
        self.fast=dict(poll=poll,steady=steady,renew=renew);u=pwd.getpwnam(USER)
        for d in ("state","state-jobs"):(ROOT/d).mkdir(mode=0o700);os.chown(ROOT/d,u.pw_uid,u.pw_gid)
        shutil.copy(HELPER,ROOT/"ssh_mcp_admin.py");self.reboot();(ROOT/"guard").write_text(GUARD.format(root=str(ROOT)));(ROOT/"guard").chmod(0o755)
        sh("ssh-keygen","-q","-t","ed25519","-N","","-f",str(ROOT/"hostkey"))
        home=DATA/"ssh-home/.ssh";home.mkdir(parents=True);sh("ssh-keygen","-q","-t","ed25519","-N","","-f",str(home/"id_ed25519"))
        for p in (DATA/"ssh-home",home,home/"id_ed25519",home/"id_ed25519.pub"):os.chown(p,10001,10001)
        (ROOT/"keys").write_text('restrict,command="%s" %s'%(ROOT/"guard",(home/"id_ed25519.pub").read_text()))
        (CFG/"known_hosts").write_text("[%s]:2222 %s\n"%(HOST," ".join((ROOT/"hostkey.pub").read_text().split()[:2])))
        self.token="t"*43;t=CFG/"universal-http-token";t.write_text(self.token+"\n");t.chmod(0o600)
        self.save({"mode":"universal","host":HOST,"ssh_user":USER,"ssh_port":2222,"admin_access":False,"admin_access_duration":"30","admin_access_indefinite":False})
        self.sshd=None;self.forja_up();self.posts,self.refuse,self.delay,self.silent=0,False,0,False;bench=self
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def address_string(self):return "unix"
            def answer(self,code,data):
                b=json.dumps({"result":"ok" if code==200 else "error","data":data}).encode();self.send_response(code);self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
            def do_GET(self):self.answer(500 if bench.silent else 200,{} if bench.silent else {"options":bench.options()})
            def do_POST(self):
                b=json.loads(self.rfile.read(int(self.headers["Content-Length"])));time.sleep(bench.delay)
                if bench.refuse:return self.answer(400,{})
                bench.posts+=1;bench.save(b["options"]);self.answer(200,{})
        class U(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):daemon_threads=True
        self.sup=U(str(ROOT/"supervisor.sock"),H);threading.Thread(target=self.sup.serve_forever,daemon=True).start();self.p=None
    def options(self):return json.loads((DATA/"options.json").read_text())
    def save(self,o):
        p=DATA/"options.tmp";p.write_text(json.dumps(o));os.replace(p,DATA/"options.json")
    # The Forja
    def reboot(self):(ROOT/"boot").write_text(__import__("uuid").uuid4().__str__())
    def forja_up(self):
        self.sshd=subprocess.Popen(["/usr/sbin/sshd","-D","-e","-f","/dev/null","-h",str(ROOT/"hostkey"),"-p","2222","-o","ListenAddress="+HOST,"-o","AuthorizedKeysFile="+str(ROOT/"keys"),"-o","StrictModes=no","-o","PasswordAuthentication=no","-o","PidFile=none","-o","UsePAM=no"],stderr=subprocess.DEVNULL,start_new_session=True);time.sleep(.4)
    def forja_down(self):
        subprocess.run(["pkill","-KILL","-f","sshd.*("+USER+"|2222)"]);self.sshd.wait()
    def lease(self):
        p=ROOT/"state/lease.json";return json.loads(p.read_text()) if p.exists() else None
    # The app
    def start(self):
        self.log=open(ROOT/"log","ab");self.p=subprocess.Popen([sys.executable,"-B","-c",SERVICE.format(**self.fast)],stdout=self.log,stderr=self.log,env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1","SUPERVISOR_SOCKET":str(ROOT/"supervisor.sock")},start_new_session=True)
        for _ in range(150):
            try:
                if self.state()["estado"]!="verificando":return
            except OSError:pass
            time.sleep(.1)
        raise RuntimeError((ROOT/"log").read_text()[-1500:])
    def stop(self,sig=signal.SIGTERM):
        self.p.send_signal(sig);self.p.wait(timeout=20)
        # A container ends every process with it; nothing survives a crash here either.
        subprocess.run(["pkill","-KILL","-x","ssh-mcp"]);self.log.close();time.sleep(.2)
    def http(self,port,method,path,headers,body=None,timeout=60):
        c=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout);c.request(method,path,None if body is None else json.dumps(body),headers);r=c.getresponse();b=r.read();c.close();return r.status,b.decode(),r
    OWNER={"X-Remote-User-Id":"a"*32,"X-Remote-User-Groups":"system-admin"}
    def state(self):return json.loads(self.http(PANEL,"GET","/estado",self.OWNER)[1])
    def act(self,**a):
        page=self.http(PANEL,"GET","/",self.OWNER)[1];t=page.split('name="painel-token" content="')[1][:64]
        code,b,_=self.http(PANEL,"POST","/acao",{**self.OWNER,"Content-Type":"application/json","X-Painel-Token":t},a);return code,json.loads(b)
    def wait(self,test,seconds=12):
        end=time.time()+seconds
        while time.time()<end:
            try:
                if test():return True
            except OSError:pass
            time.sleep(.1)
        return False
    # An agent, as the MCP Universal calls it: a new MCP session for each call.
    def tool(self,name,args,timeout=60):
        h={"Content-Type":"application/json","Accept":"application/json, text/event-stream","Authorization":"Bearer "+self.token};n=[0]
        def rpc(method,params,note=False):
            m={"jsonrpc":"2.0","method":method,"params":params}
            if not note:n[0]+=1;m["id"]=n[0]
            code,b,r=self.http(8791,"POST","/mcp",h,m,timeout)
            if r.getheader("Mcp-Session-Id"):h["Mcp-Session-Id"]=r.getheader("Mcp-Session-Id")
            if note:return
            line=next((x[5:] for x in b.splitlines() if x.startswith("data:")),b);return json.loads(line)["result"]
        r=rpc("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"bancada","version":"1"}});h["Mcp-Protocol-Version"]=r["protocolVersion"];rpc("notifications/initialized",{},True)
        r=rpc("tools/call",{"name":name,"arguments":args});return not r.get("isError"),r["content"][0]["text"]
    def connect(self):
        ok,text=self.tool("ssh_connect",{"host":HOST,"user":USER,"port":2222})
        if not ok:raise OSError(text)
        return text.split("session_id: ")[1].split()[0]
    def run(self,command,timeout=60):return self.tool("ssh_execute",{"session_id":self.connect(),"command":command},timeout)
    def close(self):
        if self.p and self.p.poll() is None:self.stop(signal.SIGKILL)
        self.sup.shutdown();self.forja_down()
        for p in (DATA,CFG,ROOT):shutil.rmtree(p)
if __name__=="__main__":
    b=Bench();b.start();print("READY",flush=True)
    for line in sys.stdin:
        k,_,v=line.strip().partition("=")
        if k=="delay":b.delay=float(v)
        elif k=="refuse":b.refuse=v=="1"
        elif k=="restart":b.stop();b.start()
        elif k=="posts":print(b.posts,flush=True);continue
        elif k=="damage":b.stop();(DATA/"owner-window.json").write_text("{");b.start()
        print("OK",flush=True)
    b.close()
