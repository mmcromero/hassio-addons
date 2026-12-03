#!/usr/bin/env python3
"""Issue #12: disposable HA integration fixture. Never run on an installed product."""
import base64, hashlib, json, os, pwd, re, secrets, signal, socket, ssl, stat
import subprocess, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookiejar import CookieJar
from pathlib import Path

ROLE=sys.argv[1]
SLUGS={"portal":"portal-credential-qa","bao":"openbao-credential-qa","n8n":"n8n-credential-qa"}
HOSTS={r:"45c28620-"+s for r,s in SLUGS.items()}
DATA=Path("/data")
ROOT=DATA/"credential-qa"
OPTIONS=DATA/"options.json"
CERT=ROOT/"cert.pem"
KEY=ROOT/"key.pem"
PROCESSES=[]
STOP=threading.Event()
def check(value,stage):
    if not value: raise RuntimeError(stage)
def mark(stage):
    print("CREDENTIAL_QA "+stage,flush=True)
def directory(path, user=None):
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    check(not path.is_symlink() and path.is_dir(),"DIRECTORY")
    path.chmod(0o700)
    if user:
        p=pwd.getpwnam(user); os.chown(path,p.pw_uid,p.pw_gid)
def write(path,value,user=None):
    check(not path.is_symlink(),"FILE_SYMLINK")
    raw=value.encode() if isinstance(value,str) else value
    fd=os.open(path,os.O_CREAT|os.O_WRONLY|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    path.chmod(0o600)
    if user:
        p=pwd.getpwnam(user); os.chown(path,p.pw_uid,p.pw_gid)
def cmd(args,data=None):
    return subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=90).stdout
def launch(args,env=None,quiet=False):
    p=subprocess.Popen(args,env=env,stdout=subprocess.DEVNULL if quiet else None,
                       stderr=subprocess.DEVNULL if quiet else None,start_new_session=True)
    PROCESSES.append(p)
    return p
def stop(p):
    if p.poll() is None:
        try: os.killpg(p.pid,signal.SIGTERM)
        except ProcessLookupError: pass
        try:p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
def terminate(*_):
    STOP.set()
def wait_alive(p):
    while not STOP.wait(1):
        if p.poll() is not None: raise RuntimeError("PROCESS_EXIT")
def cert():
    directory(ROOT)
    if not CERT.exists() and not KEY.exists():
        cmd(["openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","2",
             "-subj","/CN="+HOSTS[ROLE],"-addext",
             "subjectAltName=DNS:"+HOSTS[ROLE]+",DNS:localhost,IP:127.0.0.1",
             "-addext","basicConstraints=critical,CA:TRUE",
             "-addext","keyUsage=critical,digitalSignature,keyEncipherment,keyCertSign",
             "-addext","extendedKeyUsage=serverAuth,clientAuth","-keyout",str(KEY),"-out",str(CERT)])
    check(KEY.is_file() and CERT.is_file() and not KEY.is_symlink() and not CERT.is_symlink(),"CERTIFICATE")
    KEY.chmod(0o600);CERT.chmod(0o600)
    mark("PUBLIC_CERT_"+ROLE.upper()+"="+base64.b64encode(CERT.read_bytes()).decode())
def fingerprint(p):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(p.read_text())).hexdigest()
def peer(options,role):
    value=options.get("qa_"+role+"_cert","")
    check(isinstance(value,str) and 0<len(value)<12000,"PEER_CERTIFICATE")
    raw=base64.b64decode(value,validate=True)
    check(raw.startswith(b"-----BEGIN CERTIFICATE-----") and b"PRIVATE KEY" not in raw,"PEER_PUBLIC_ONLY")
    p=ROOT/(role+"-ca.pem");write(p,raw)
    cmd(["openssl","x509","-in",str(p),"-noout","-checkhost",HOSTS[role]])
    check(fingerprint(p)!=fingerprint(CERT),"DISTINCT_IDENTITY")
    return p
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def http(ca,mutual=False,cookies=False):
    ctx=ssl.create_default_context(cafile=str(ca));ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    if mutual:ctx.load_cert_chain(CERT,KEY)
    handlers=[urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx)]
    if cookies:handlers.append(urllib.request.HTTPCookieProcessor(CookieJar()))
    return urllib.request.build_opener(*handlers)
def call(client,url,body=None,headers=None,method=None,expected=(200,)):
    hdr={"Content-Type":"application/json",**(headers or {})}
    req=urllib.request.Request(url,data=json.dumps(body,separators=(",",":")).encode() if body is not None else None,
                               headers=hdr,method=method)
    try:
        with client.open(req,timeout=20) as resp:
            status=resp.status;raw=resp.read(1024*1024)
    except urllib.error.HTTPError as e:
        status=e.code;raw=e.read(65536);e.close()
    check(status in expected,"HTTP_"+str(status))
    try: result=json.loads(raw) if raw else {}
    except ValueError: result={}
    return status,result
def wait_http(client,url,p,expected=(200,)):
    for _ in range(120):
        check(p.poll() is None,"STARTUP_PROCESS")
        try:return call(client,url,expected=expected)
        except (OSError,RuntimeError,ValueError):time.sleep(1)
    raise RuntimeError("STARTUP_TIMEOUT")
def tls_server(port,handler,ca=None,host="0.0.0.0"):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_POST(self):
            try:
                size=int(self.headers.get("Content-Length","0"))
                check(0<size<=4096 and not self.headers.get("Transfer-Encoding"),"REQUEST_SIZE")
                body=json.loads(self.rfile.read(size))
                check(isinstance(body,dict),"REQUEST")
                identity=self.connection.getpeercert(binary_form=True)
                fp=hashlib.sha256(identity).hexdigest() if identity else None
                result=handler(self.path,body,fp)
                payload=json.dumps(result,separators=(",",":")).encode();status=200
            except Exception:
                payload=b'{"error":"QA_REJECTED"}';status=409
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(payload)))
            self.end_headers();self.wfile.write(payload)
    class Server(ThreadingHTTPServer):
        daemon_threads=True
        def get_request(self):
            conn,addr=super().get_request();conn.settimeout(10)
            try:return context.wrap_socket(conn,server_side=True),addr
            except BaseException:conn.close();raise
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(CERT,KEY)
    if ca:
        context.load_verify_locations(cafile=str(ca));context.verify_mode=ssl.CERT_REQUIRED
    server=Server((host,port),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
def n8n(options):
    bao=peer(options,"bao");portal=peer(options,"portal")
    trust=ROOT/"trusted.pem";write(trust,bao.read_bytes()+portal.read_bytes())
    nroot=DATA/"n8n-qa";directory(nroot,"qa")
    for name,source in (("tls.pem",CERT),("tls-key.pem",KEY),("portal-ca.pem",portal)):
        write(nroot/name,source.read_bytes(),"qa")
    encryption=ROOT/"n8n-encryption"
    if not encryption.exists():write(encryption,secrets.token_hex(32))
    env={"PATH":"/usr/local/bin:/usr/bin:/bin:/sbin:/usr/sbin:/opt/node_modules/.bin","HOME":str(nroot),
         "N8N_USER_FOLDER":str(nroot),"N8N_HOST":HOSTS["n8n"],"N8N_LISTEN_ADDRESS":"0.0.0.0",
         "N8N_PORT":"15678","N8N_PROTOCOL":"https","N8N_SSL_CERT":str(nroot/"tls.pem"),
         "N8N_SSL_KEY":str(nroot/"tls-key.pem"),"N8N_ENCRYPTION_KEY":encryption.read_text(),
         "NODE_EXTRA_CA_CERTS":str(nroot/"portal-ca.pem"),"NODE_ENV":"production",
         "N8N_DIAGNOSTICS_ENABLED":"false","N8N_VERSION_NOTIFICATIONS_ENABLED":"false",
         "N8N_TEMPLATES_ENABLED":"false","N8N_PERSONALIZATION_ENABLED":"false",
         "N8N_COMMUNITY_PACKAGES_ENABLED":"false","N8N_SECURE_COOKIE":"true","N8N_LOG_LEVEL":"error",
         "EXECUTIONS_DATA_SAVE_ON_ERROR":"none","EXECUTIONS_DATA_SAVE_ON_SUCCESS":"none",
         "EXECUTIONS_DATA_SAVE_ON_PROGRESS":"false","EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS":"false",
         "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS":"true","N8N_RUNNERS_ENABLED":"false",
         "NODE_OPTIONS":"--max-old-space-size=768"}
    p=launch(["su-exec","qa:qa","/opt/node_modules/.bin/n8n","start"],env,quiet=True)
    browser=http(CERT,cookies=True);base="https://localhost:15678"
    wait_http(browser,base+"/healthz/readiness",p)
    state=ROOT/"n8n-state.json"
    if state.exists():
        keys=json.loads(state.read_text())
    else:
        origin={"Origin":base}
        call(browser,base+"/rest/owner/setup",{"email":"owner@example.invalid","firstName":"Disposable",
            "lastName":"QA","password":secrets.token_urlsafe(24)+"Z9a"},origin)
        _,v=call(browser,base+"/rest/api-keys",{"label":"QA credentials","scopes":
            ["credential:create","credential:read","credential:delete"],"expiresAt":int(time.time())+3600},origin)
        _,w=call(browser,base+"/rest/api-keys",{"label":"QA workflows","scopes":
            ["workflow:create","workflow:activate","workflow:deactivate"],"expiresAt":int(time.time())+3600},origin)
        keys={"credential":v["data"]["rawApiKey"],"workflow":w["data"]["rawApiKey"]}
        write(state,json.dumps(keys))
    credhdr={"X-N8N-API-KEY":keys["credential"]}
    workhdr={"X-N8N-API-KEY":keys["workflow"]}
    workflows={}
    lock=threading.Lock()
    def control(path,body,fp):
        if path=="/v1/qa-key":
            check(fp==fingerprint(bao) and body=={},"KEY_AUTH")
            return {"key":keys["credential"]}
        check(fp==fingerprint(portal),"PROBE_AUTH")
        with lock:
            cid=body.get("credential_id","")
            check(isinstance(cid,str) and re.fullmatch(r"[a-f0-9]{16}",cid),"CREDENTIAL_ID")
            if path=="/v1/qa-absent":
                status,_=call(browser,base+"/api/v1/credentials/"+cid,headers=credhdr,expected=(200,404))
                return {"absent":status==404}
            check(path=="/v1/qa-probe" and set(body)=={"credential_id"},"PROBE_ROUTE")
            if cid not in workflows:
                _,meta=call(browser,base+"/api/v1/credentials/"+cid,headers=credhdr)
                check(meta["type"]=="httpHeaderAuth","CREDENTIAL_TYPE")
                webhook=secrets.token_hex(8)
                workflow={"name":"Disposable QA probe","nodes":[
                    {"parameters":{"httpMethod":"POST","path":webhook,"responseMode":"lastNode"},
                     "id":"trigger","name":"Trigger","webhookId":webhook,"type":"n8n-nodes-base.webhook","typeVersion":2,"position":[0,0]},
                    {"parameters":{"url":"https://"+HOSTS["portal"]+":8444/internal/kanban-mcp","method":"POST",
                      "sendBody":True,"specifyBody":"json","jsonBody":json.dumps({"jsonrpc":"2.0","id":1,"method":"initialize",
                        "params":{"protocolVersion":"2025-11-25"}}),"authentication":"genericCredentialType",
                      "genericAuthType":"httpHeaderAuth","options":{"response":{"response":{"neverError":True,"fullResponse":True}}}},
                     "id":"probe","name":"Probe","type":"n8n-nodes-base.httpRequest","typeVersion":4.2,"position":[200,0],
                     "credentials":{"httpHeaderAuth":{"id":cid,"name":meta["name"]}}}],
                    "connections":{"Trigger":{"main":[[{"node":"Probe","type":"main","index":0}]]}},"settings":{}}
                _,created=call(browser,base+"/api/v1/workflows",workflow,workhdr,expected=(200,201))
                wid=created["id"]
                _,published=call(browser,base+"/api/v1/workflows/"+wid+"/publish",{},workhdr)
                check(bool(published.get("activeVersionId")),"WORKFLOW_PUBLISH")
                workflows[cid]=(webhook,wid);time.sleep(1)
            _,v=call(browser,base+"/webhook/"+workflows[cid][0],{})
            code=v["statusCode"];check(code in (200,401),"MCP_STATUS")
            if code==200:check(v["body"]["result"]["serverInfo"]["name"]=="portal-kanban","MCP_IDENTITY")
            return {"status":code}
    server=tls_server(18444,control,trust)
    mark("N8N_READY=PASS")
    try:wait_alive(p)
    finally:
        server.shutdown()
        for _,wid in workflows.values():
            try:call(browser,base+"/api/v1/workflows/"+wid+"/unpublish",{},workhdr)
            except Exception:mark("WORKFLOW_CLEANUP=FAIL")

def prepare_backup(admin):
    # Supervisor 2026.11.0 binds this fixture's own app_config to /config.
    # No shared directories, host ports, privileges or host mounts are changed.
    from backup_job import require_mount
    destination=Path("/config")
    check(destination.is_dir() and not destination.is_symlink(),"BACKUP_QA_MOUNT")
    matches=[]
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        local,remote=line.split(" - ",1)
        fields,fs=local.split(),remote.split()
        if fields[4]==str(destination):
            matches.append((fields[3],fs[0],fs[1]))
    check(len(matches)==1 and matches[0][0].endswith("/45c28620_openbao_credential_qa"),"BACKUP_QA_MOUNT_SCOPE")
    source=matches[0][2]
    require_mount(destination,source)
    # Fail closed before changing permissions if anything unknown is in the dedicated volume.
    check(not any(destination.iterdir()),"BACKUP_QA_NOT_EMPTY")
    directory(destination,"openbao")
    staging=DATA/"openbao"/"qa-backup-staging";directory(staging,"openbao")
    recipient=ROOT/"backup-recipient.pem";key=ROOT/"backup-private.pem"
    if not recipient.exists() and not key.exists():
        cmd(["openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","2",
             "-subj","/CN=disposable-backup-only","-keyout",str(key),"-out",str(recipient)])
    check(recipient.is_file() and key.is_file(),"BACKUP_QA_RECIPIENT")
    key.chmod(0o600)
    public=DATA/"openbao"/"qa-backup-recipient.pem";write(public,recipient.read_bytes(),"openbao")
    alert_ca=DATA/"openbao"/"qa-alert-ca.pem";write(alert_ca,CERT.read_bytes(),"openbao")
    events=[]
    def alert(path,body,fp):
        check(path=="/alert" and body in ({"event":"openbao-backup","status":"PASS"},{"event":"openbao-backup","status":"FAIL"}),"ALERT_PAYLOAD")
        events.append(body["status"])
        mark("BACKUP_ALERT_"+body["status"]+"=OBSERVED")
        return {}
    server=tls_server(18445,alert,host="127.0.0.1")
    config={"recipient":str(public),"staging":str(staging),"ca":str(DATA/"openbao"/"tls"/"cert.pem"),
            "destination":str(destination),"mount_source":source,"role_id_file":str(admin/"snapshot-role"),
            "secret_id_file":str(admin/"snapshot-secret"),"alert_origin":"https://localhost:18445/alert",
            "alert_ca":str(alert_ca),"interval_seconds":60}
    write(DATA/"openbao"/"backup-schedule.json",json.dumps(config),"openbao")
    try:require_mount(destination,"wrong-disposable-source")
    except ValueError:mark("BACKUP_WRONG_MOUNT_SOURCE=PASS")
    else:raise RuntimeError("BACKUP_WRONG_SOURCE_ACCEPTED")
    return destination,recipient,key,events,server

def qualify_backup(context,process,admin,*,recover_single_node=False):
    import tempfile
    from backup_delivery import verify
    from runtime import Client,configure,tls,start,stop as stop_bao,init,unseal
    destination,recipient,key,events,server=context
    try:
        for _ in range(100 if server is not None else 0):
            check(process.poll() is None,"SCHEDULER_PROCESS_EXIT")
            if "PASS" in events:break
            if STOP.wait(1):raise RuntimeError("BACKUP_STOPPED")
        if server is not None:check("PASS" in events,"BACKUP_ALERT_TIMEOUT")
        bundles=sorted(v for v in destination.iterdir() if v.is_dir())
        check(bool(bundles) and len(bundles)<=14,"BACKUP_BUNDLE_COUNT")
        check(all(v.is_dir() or v.name==".delivery.lock" for v in destination.iterdir()),"UNKNOWN_BACKUP_ENTRY")
        bundle=bundles[-1]
        cmd(["su-exec","openbao:openbao","python3","-c",
             "import sys;sys.path.insert(0,'/opt/openbao-ha');from backup_delivery import verify;from pathlib import Path;p=Path(sys.argv[1]);verify(p,p.name)",str(bundle)])
        enc=(bundle/"snapshot.cms").read_bytes()
        manifest=json.loads((bundle/"manifest.json").read_bytes())
        plain=cmd(["openssl","cms","-decrypt","-binary","-inform","DER","-recip",str(recipient),"-inkey",str(key)],enc)
        check(hashlib.sha256(plain).hexdigest()==manifest["snapshot_sha256"] and plain[:2]==b"\x1f\x8b","BACKUP_CIPHERTEXT")
        mark("SCHEDULE_MOUNT_CMS_READBACK=PASS")
        if server is None:
            check(not recover_single_node,"NO_REPEAT_MANUAL_RECOVERY")
            stop(process)
            check(process.poll() is not None,"QA_SOURCE_STOP")
            mark("QA_SOURCE_STOPPED=PASS")
        # Run independent restore with the same unprivileged identity as the launcher.
        restore_code="""
import sys, json, base64, time, tempfile, os, subprocess, urllib.error, hashlib, stat
from pathlib import Path
sys.path.insert(0, "/opt/openbao-ha")
from runtime import Client,configure,tls,stop,init,unseal,wait_restore_sealed
v=json.load(sys.stdin)
def diagnostic_start(cfg,c,log):
    proc=subprocess.Popen(["bao","server","-config",str(cfg)],stdout=log,stderr=log)
    try:
        for _ in range(90):
            assert proc.poll() is None
            try:c.request("sys/health",expected=(200,429,472,473,501,503));return proc
            except urllib.error.URLError:time.sleep(.5)
        raise RuntimeError("DIAGNOSTIC_START_TIMEOUT")
    except BaseException:stop(proc);raise

def report(c,log):
    try:
        for endpoint,label in (("sys/health","HEALTH"),("sys/leader","LEADER"),("sys/seal-status","SEAL")):
            status=0;value={}
            try:
                with c.http.open(c.base+endpoint,timeout=5) as res:status=res.status;value=json.loads(res.read(65536))
            except urllib.error.HTTPError as e:
                status=e.code
                try:value=json.loads(e.read(65536))
                except ValueError:pass
                finally:e.close()
            print("RESTORE_DIAG="+label+"_HTTP_"+str(status),flush=True)
            for field in ("initialized","sealed","standby","performance_standby","ha_enabled","is_self"):
                if type(value.get(field)) is bool:print("RESTORE_DIAG="+label+"_"+field.upper()+"_"+str(value[field]).upper(),flush=True)
            if label=="LEADER":print("RESTORE_DIAG=LEADER_ADDRESS_"+("PRESENT" if value.get("leader_address") else "ABSENT"),flush=True)
    except Exception:print("RESTORE_DIAG=HTTP_OBSERVATION_FAILED",flush=True)
    log.flush();log.seek(0)
    data=log.read(2*1024*1024).decode("utf8",errors="replace").lower()
    # Emit only predefined categories, never log messages or data from the restored process.
    categories={"AUDIT_CONFIG":("audit device","audit backend","audit configuration","audit sink"),"AUDIT_PATH":("file_path","audit.jsonl"),"PERMISSION":("permission denied",),"FILE_MISSING":("no such file or directory",),"POST_UNSEAL":("post-unseal","post unseal","postunseal"),"POST_UNSEAL_FAILED":("failed to post-unseal","post-unseal failed","failed postunseal","post unseal setup failed"),"ACTIVE_FAILED":("failed to become active","failed to advertise","failed to setup","failed to acquire"),"RAFT_LEADER":("entering leader state","cluster leadership acquired","election won"),"RAFT_NO_PEER":("cannot find peer","no known peers","no peers"),"RAFT_ELECTION":("election","heartbeat timeout"),"RAFT_ERROR":("failed to restore","failed to initialize raft","failed to setup raft","failed to start raft"),"KEYRING":("failed to perform key upgrades","failed to reload keyring","failed to decrypt"),"ADDRESS_CONFLICT":("address already in use",),"MOUNT_ERROR":("failed to load mounts","failed to setup mount","failed to mount"),"AUTH_ERROR":("failed to setup credentials","failed to load credentials","failed to setup auth"),"ERROR_PRESENT":("[error]",)}
    for name,patterns in categories.items():
        if any(p in data for p in patterns):print("RESTORE_DIAG=LOG_"+name,flush=True)
with tempfile.TemporaryDirectory(prefix="restore-",dir="/data/openbao") as tmp:
    path=Path(tmp);cert=path/"tls";tls(cert)
    print("RESTORE_STAGE=TLS",flush=True)
    store=path/"restored"
    c=Client(18550,cert);cfg=configure(store,cert,18550)
    log=(path/"diagnostic.log").open("w+b");other=diagnostic_start(cfg,c,log)
    print("RESTORE_STAGE=START",flush=True)
    try:
        root,shares=init(c);unseal(c,shares)
        print("RESTORE_STAGE=INIT",flush=True)
        c.put("sys/storage/raft/snapshot-force",root,base64.b64decode(v["snapshot"],validate=True))
        print("RESTORE_STAGE=IMPORT",flush=True)
        wait_restore_sealed(c,other)
        print("RESTORE_STAGE=SEALED",flush=True)
        stop(other);other=None
        peers=store/"raft"/"raft"/"peers.json"
        if v["recover_single_node"]:
            # OpenBao 2.7.3 manual recovery, exclusively the stopped synthetic copy.
            assert peers.parent.is_dir() and not peers.parent.is_symlink() and not peers.exists() and not peers.is_symlink()
            fd=os.open(peers,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"w") as out:
                json.dump([{"id":"openbao-single","address":"127.0.0.1:18551","non_voter":False}],out)
                out.flush();os.fsync(out.fileno())
            print("RESTORE_STAGE=SINGLE_NODE_RECOVERY",flush=True)
        # Declarative audit options are persisted in Raft and immutable in 2.7.3.
        # The source QA process is stopped. Preserve its audit file and append only.
        source_audit=Path("/data/openbao/audit.jsonl")
        source_cfg=Path("/data/openbao/service/bao.hcl")
        assert not v["recover_single_node"] and not source_cfg.is_symlink()
        source_line='    file_path = "'+str(source_audit)+'"'
        assert source_line in source_cfg.read_text().splitlines()
        fd=os.open(source_audit,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,"rb") as old_audit:
            st=os.fstat(old_audit.fileno())
            assert stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_mode&0o077==0 and st.st_size<=64*1024*1024
            audit_size=st.st_size
            audit_digest=hashlib.sha256(old_audit.read()).digest()
        prior='    file_path = "'+str(path/"audit.jsonl")+'"'
        cfg_text=cfg.read_text()
        assert cfg_text.count(prior)==1
        cfg.write_text(cfg_text.replace(prior,source_line))
        print("RESTORE_STAGE=AUDIT_OPTIONS_MATCH",flush=True)
        log.close();log=(path/"diagnostic-restart.log").open("w+b")
        other=diagnostic_start(cfg,c,log)
        assert c.request("sys/seal-status")["sealed"] is True
        try:unseal(c,v["shares"])
        except Exception:
            report(c,log)
            raise
        print("RESTORE_STAGE=UNSEAL",flush=True)
        if v["recover_single_node"]:
            assert not peers.exists() and not peers.is_symlink()
            print("RESTORE_STAGE=RECOVERY_CONSUMED",flush=True)
        auth=c.put("auth/credential-backup/login",None,{"role_id":v["role"],"secret_id":v["secret"]})["auth"]
        token=auth["client_token"]
        assert 0<auth["lease_duration"]<=180
        c.request("provision/data/services/portal-kanban-mcp/"+"0"*32,token,expected=(403,))
        c.request("sys/storage/raft/snapshot",token,raw=True)
        c.put("auth/token/revoke-self",token,{})
        c.request("sys/storage/raft/snapshot",token,expected=(403,))
        fd=os.open(source_audit,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,"rb") as audit:
            assert hashlib.sha256(audit.read(audit_size)).digest()==audit_digest
            assert os.fstat(audit.fileno()).st_size>audit_size
        print("RESTORE_STAGE=AUDIT_APPEND_PRESERVED",flush=True)
    finally:
        stop(other);log.close()
print("RESTORE_PASS")
"""
        payload=json.dumps({"snapshot":base64.b64encode(plain).decode(),"shares":unseal_shares(),
                    "role":(admin/"snapshot-role").read_text().strip(),
                    "secret":(admin/"snapshot-secret").read_text().strip(),
                    "recover_single_node":recover_single_node}).encode()
        driver="try:\n exec(compile("+repr(restore_code)+", \"restore_qa.py\", \"exec\"))\nexcept BaseException as e:\n import re, traceback\n print(\"RESTORE_FAIL=\"+type(e).__name__,flush=True)\n if type(e).__name__==\"Failure\" and re.fullmatch(r\"[A-Za-z0-9_]{1,120}\",str(e)):print(\"RESTORE_CODE=\"+str(e),flush=True)\n for f in traceback.extract_tb(e.__traceback__): print(\"RESTORE_FRAME=\"+f.name+\":\"+str(f.lineno),flush=True)\n raise SystemExit(1)"
        restored=subprocess.run(["su-exec","openbao:openbao","python3","-c",driver],input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=180)
        for line in restored.stdout.decode("ascii",errors="replace").splitlines():
            if re.fullmatch(r"RESTORE_(?:PASS|(?:FAIL|CODE|STAGE|FRAME|DIAG)=[A-Za-z0-9_:<>]{1,140})",line):mark(line)
        check(restored.returncode==0 and b"RESTORE_PASS" in restored.stdout.splitlines(),"RESTORE_RECEIPT")
        mark("INDEPENDENT_RESTORE_SNAPSHOT_IDENTITY=PASS")
        # Persistent journal is intentionally not part of the Raft snapshot.
        import sqlite3
        with sqlite3.connect("file:"+str(admin/"lifecycle.sqlite3")+"?mode=ro",uri=True) as db:
            rows=db.execute("SELECT phase,count(*) FROM lease GROUP BY phase").fetchall()
            check(rows==[("destroyed",2)],"RESTART_JOURNAL_STATE")
        mark("RESTART_JOURNAL_DESTROYED=PASS")
        write(ROOT/"backup-pass","synthetic-only")
        mark("BACKUP_PACKAGE=PASS")
    finally:
        if server is not None:server.shutdown()

def bao(options):
    sys.path.insert(0,"/opt/openbao-ha")
    from runtime import Client,unseal
    from init_custody import initialize
    from bootstrap_credentials import configure
    portal=peer(options,"portal");n8n_ca=peer(options,"n8n")
    admin=DATA/"openbao"/"credential-admin"
    directory(DATA/"openbao","openbao");directory(admin,"openbao");directory(admin/"grants","openbao")
    n8nurl="https://"+HOSTS["n8n"]+":15678"
    if not (ROOT/"bootstrapped").exists():
        check(options.get("credential_admin_enabled") is False and options.get("backup_schedule_enabled") is False,"BOOTSTRAP_DISABLED_FLAGS")
        nclient=http(n8n_ca,mutual=True)
        _,response=call(nclient,"https://"+HOSTS["n8n"]+":18444/v1/qa-key",{})
        nkey=response["key"];check(isinstance(nkey,str) and 0<len(nkey)<4096,"N8N_KEY")
        for name,raw in (("server.pem",CERT.read_bytes()),("server-key.pem",KEY.read_bytes()),
                         ("proof-client.pem",CERT.read_bytes()),("proof-key.pem",KEY.read_bytes()),
                         ("portal-ca.pem",portal.read_bytes()),("proof-ca.pem",portal.read_bytes()),
                         ("n8n-ca.pem",n8n_ca.read_bytes()),("n8n-key",nkey)):
            write(admin/name,raw,"openbao")
        cmd(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(admin/"lease-signing.pem")])
        write(admin/"lease-signing.pem",(admin/"lease-signing.pem").read_bytes(),"openbao")
        public=cmd(["openssl","pkey","-in",str(admin/"lease-signing.pem"),"-pubout"]).decode()
        settings={"bind":"0.0.0.0","port":18443,"portal_fingerprint":fingerprint(portal),
                  "jwt_issuer":"credential-qa","jwt_audience":"credential-qa","n8n_origin":n8nurl,
                  "proof_origin":"https://"+HOSTS["portal"]+":8444","project":"qa-fixture-21","ttl":600}
        write(admin/"admin.json",json.dumps(settings),"openbao")
        p=launch(["/usr/bin/dumb-init","--","/usr/local/bin/openbao-ha"])
        c=wait_bao(p,Client)
        check(c.request("sys/init")["initialized"] is False,"ALREADY_INITIALIZED")
        ghome=ROOT/"gpg";directory(ghome)
        custody=ROOT/"custody";directory(custody)
        pub=[]
        for i in range(4):
            name="Disposable QA "+str(i)+" <qa"+str(i)+"@example.invalid>"
            gpg(ghome,"--quick-generate-key",name,"rsa2048","encr","1d")
            f=ROOT/("public-"+str(i)+".pgp");write(f,gpg(ghome,"--export",name));pub.append(f)
        initialize(c,custody,pub[:3],pub[3],2)
        envelope=json.loads((custody/"custody.json").read_text())
        shares=unseal_shares()
        root=gpg(ghome,"--decrypt",data=base64.b64decode(envelope["initial_root_token"])).decode("ascii")
        unseal(c,shares)
        configure(c,root,public,"credential-qa","credential-qa")
        for name,policy in (("issuer","credential-issuer"),("revoker","credential-revoker")):
            token=c.put("auth/token/create-orphan",root,{"policies":[policy],"no_default_policy":True,
                "ttl":"1800s","explicit_max_ttl":"1800s"})["auth"]["client_token"]
            write(admin/(name+"-token"),token,"openbao")
        # Separate snapshot identity, no root retained for normal operation.
        role=c.request("auth/credential-backup/role/snapshot/role-id",root)["data"]["role_id"]
        sid=c.put("auth/credential-backup/role/snapshot/secret-id",root,{})["data"]["secret_id"]
        write(admin/"snapshot-role",role,"openbao");write(admin/"snapshot-secret",sid,"openbao")
        c.put("auth/token/revoke-self",root,{})
        c.request("sys/mounts",root,expected=(403,))
        write(ROOT/"bootstrapped","synthetic-only")
        mark("BOOTSTRAP_ROOT_REVOKED=PASS")
        wait_alive(p)
    else:
        check(options.get("credential_admin_enabled") is True,"ADMIN_FLAG")
        backup=None
        if options.get("backup_schedule_enabled") is True:
            backup=prepare_backup(admin)
        elif options.get("qa_restore_only") is True and not (ROOT/"backup-pass").exists():
            from backup_job import require_mount
            destination=Path("/config")
            mounts=[]
            for line in Path("/proc/self/mountinfo").read_text().splitlines():
                local,remote=line.split(" - ",1); fields,fs=local.split(),remote.split()
                if fields[4]==str(destination):mounts.append((fields[3],fs[1]))
            check(len(mounts)==1 and mounts[0][0].endswith("/45c28620_openbao_credential_qa"),"RESTORE_MOUNT_SCOPE")
            require_mount(destination,mounts[0][1])
            backup=(destination,ROOT/"backup-recipient.pem",ROOT/"backup-private.pem",[],None)
        p=launch(["/usr/bin/dumb-init","--","/usr/local/bin/openbao-ha"])
        c=wait_bao(p,Client)
        check(c.request("sys/seal-status")["sealed"] is True,"SEALED_RESTART")
        unseal(c,unseal_shares())
        mark("RESTART_QUORUM=PASS")
        if backup is not None:
            recover=options.get("qa_recover_single_node") is True
            check(not recover or (options.get("qa_restore_only") is True and options.get("backup_schedule_enabled") is False),"RECOVERY_QA_ONLY")
            qualify_backup(backup,p,admin,recover_single_node=recover)
            if options.get("qa_restore_only") is True:
                mark("QA_RECOVERY_SHUTDOWN=PASS")
                return
        wait_alive(p)
def gpg(home,*args,data=None):
    return cmd(["gpg","--homedir",str(home),"--batch","--pinentry-mode","loopback","--passphrase","",*args],data)
def unseal_shares():
    envelope=json.loads((ROOT/"custody"/"custody.json").read_text())
    return [gpg(ROOT/"gpg","--decrypt",data=base64.b64decode(v)).decode("ascii") for v in envelope["shares"][:2]]
def wait_bao(p,Client):
    for _ in range(180):
        check(p.poll() is None,"BAO_LAUNCHER_EXIT")
        try:
            c=Client(8200,DATA/"openbao"/"tls")
            c.request("sys/health",expected=(200,429,472,473,501,503));return c
        except (OSError,ValueError,RuntimeError):time.sleep(1)
    raise RuntimeError("BAO_STARTUP_TIMEOUT")
def portal(options):
    bao_ca=peer(options,"bao");n8n_ca=peer(options,"n8n")
    admin=DATA/"credential-admin";directory(admin,"portal")
    salt=secrets.token_bytes(16);password=secrets.token_urlsafe(32)
    reauth=salt.hex()+":"+hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1,dklen=32).hex()
    for name,raw in (("origin","https://"+HOSTS["bao"]+":18443"),("reauth",reauth),
       ("ca.pem",bao_ca.read_bytes()),("client.pem",CERT.read_bytes()),("client-key.pem",KEY.read_bytes()),
       ("mcp-server.pem",CERT.read_bytes()),("mcp-server-key.pem",KEY.read_bytes()),
       ("proof-ca.pem",bao_ca.read_bytes()),("proof-fingerprint",fingerprint(bao_ca))):
        write(admin/name,raw,"portal")
    check(all(options.get(k) is True for k in ("credential_admin_enabled","kanban_mcp_tls_enabled",
          "kanban_mcp_managed_grants","kanban_mcp_enabled","kanban_mcp_allow_n8n")),"PORTAL_FLAGS")
    expected=socket.gethostbyname(HOSTS["n8n"])
    check(options.get("n8n_internal_peer")==expected and re.fullmatch(r"172\.30\.(32|33)\.\d{1,3}",expected),"N8N_PEER")
    p=launch(["/app/run.sh"],env={"PATH":"/usr/local/bin:/usr/bin:/bin:/sbin:/usr/sbin","TZ":"America/Sao_Paulo"})
    # The actual BFF loads the private files and handles TLS MCP/grants.
    wait_http(http(CERT),"https://localhost:8444/healthz",p,expected=(404,))
    mark("PORTAL_LAUNCHER_TLS=PASS")
    # Direct mTLS administrative client: do not spoof Supervisor Ingress headers.
    # Prior local BFF route tests remain separately identified evidence.
    if (ROOT/"flow-pass").exists():wait_alive(p);return
    ac=http(bao_ca,mutual=True);nc=http(n8n_ca,mutual=True)
    admin_url="https://"+HOSTS["bao"]+":18443/v1/credentials"
    nurl="https://"+HOSTS["n8n"]+":18444"
    def operation(op,expected=(200,),**kwargs):
        return call(ac,admin_url,{"operation":op,**kwargs},expected=expected)
    _,contracts=operation("contracts")
    check(len(contracts["contracts"])==1,"CONTRACT_COUNT")
    contract=contracts["contracts"][0]["id"]
    check(contracts["contracts"][0]["project"]=="qa-fixture-21","PROJECT_SCOPE")
    def act(op,expected=(200,),**kwargs):return operation(op,expected,contract=contract,**kwargs)
    def probe(cid,status):
        _,r=call(nc,nurl+"/v1/qa-probe",{"credential_id":cid})
        check(r["status"]==status,"CONSUMER_PROBE")
    def absent(cid):
        _,r=call(nc,nurl+"/v1/qa-absent",{"credential_id":cid})
        check(r["absent"] is True,"CONSUMER_REMOVAL")
    act("register_consumer",project="qa-fixture-21");act("authorize_consumer")
    oid=secrets.token_hex(16);_,old=act("issue",operation_id=oid)
    check(old["phase"]=="grant_published","ISSUE")
    _,same=act("issue",operation_id=oid);check(same==old,"IDEMPOTENCY")
    probe(old["credential_id"],200)
    _,verified=act("verify",lease_id=old["lease_id"]);check(verified["consumer_confirmed"] is True,"PROOF")
    mark("ISSUE_DELIVERY_REAL_N8N_MTLS_PROOF=PASS")
    rotate=secrets.token_hex(16);key=hashlib.sha256(("rotate"+old["lease_id"]+rotate).encode("ascii")).hexdigest()[:32]
    # First call creates replacement, but no proof has been observed yet.
    act("rotate",expected=(409,503),lease_id=old["lease_id"],operation_id=rotate)
    _,new=act("lookup",operation_id=key)
    check(new["phase"]=="grant_published" and new["lease_id"]!=old["lease_id"],"REPLACEMENT")
    probe(new["credential_id"],200)
    # Removal of old grant precedes the required observed denial.
    act("rotate",expected=(409,503),lease_id=old["lease_id"],operation_id=rotate)
    probe(old["credential_id"],401)
    _,result=act("rotate",lease_id=old["lease_id"],operation_id=rotate)
    check(result["lease_id"]==new["lease_id"],"ROTATION")
    _,old_status=act("status",lease_id=old["lease_id"]);check(old_status["phase"]=="destroyed","OLD_DESTROYED")
    absent(old["credential_id"])
    mark("ROTATION_DENIAL_BEFORE_DELETE=PASS")
    act("revoke",expected=(409,503),lease_id=new["lease_id"])
    probe(new["credential_id"],401)
    _,result=act("revoke",lease_id=new["lease_id"]);check(result["phase"]=="destroyed","REVOKE")
    absent(new["credential_id"])
    _,history=act("history",lease_id=new["lease_id"])
    check("events" in history,"HISTORY")
    write(ROOT/"flow-pass","synthetic-only")
    mark("FULL_LIFECYCLE=PASS")
    wait_alive(p)
def main():
    check(ROLE in SLUGS and socket.gethostname() in (HOSTS[ROLE],SLUGS[ROLE]),"QA_HOST_GUARD")
    os.umask(0o077)
    signal.signal(signal.SIGTERM,terminate);signal.signal(signal.SIGINT,terminate)
    options=json.loads(OPTIONS.read_text())
    cert()
    if options.get("qa_enabled") is not True:
        if ROLE=="bao":
            check(options.get("credential_admin_enabled") is not True and options.get("backup_schedule_enabled") is not True,"DEFAULT_FLAGS")
            wait_alive(launch(["/usr/bin/dumb-init","--","/usr/local/bin/openbao-ha"]))
        elif ROLE=="portal":
            check(not any(options.get(k) for k in ("github_token","github_write_token","github_projects_token","n8n_api_key","factory_runner_dispatch_token")),"NO_REAL_CREDENTIALS")
            wait_alive(launch(["/app/run.sh"],env={"PATH":"/usr/local/bin:/usr/bin:/bin:/sbin:/usr/sbin","TZ":"America/Sao_Paulo"}))
        else: mark("WAITING_PUBLIC_TRUST")
        return
    {"portal":portal,"bao":bao,"n8n":n8n}[ROLE](options)
if __name__=="__main__":
    try:main()
    except Exception as e:
        # Never log response bodies, key values, traceback or command arguments.
        safe=str(e) if type(e) is RuntimeError and re.fullmatch(r"[A-Z0-9_]{1,80}",str(e)) else type(e).__name__
        mark("FAIL="+safe)
        import traceback
        for frame in traceback.extract_tb(e.__traceback__):
            # Only file basename, function and line; no source line, locals or exception text.
            mark("FRAME="+Path(frame.filename).name+":"+frame.name+":"+str(frame.lineno))
        sys.exit(1)
    finally:
        for p in reversed(PROCESSES):stop(p)
