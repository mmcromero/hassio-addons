import os,sys,json,ssl,platform,subprocess,tempfile,time,socket,hashlib,urllib.request,urllib.error
from pathlib import Path
from runtime import tls,configure,Client,start,stop,init,unseal
from bootstrap_credentials import configure as bootstrap
from provision import path_for
os.umask(0o077)
def check(v,s):
    if not v:raise RuntimeError(s)
def mark(v):print("DIRECT_RUNTIME "+v+"=PASS",flush=True)
def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=40).stdout
def cert(p,n):
    cmd(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN="+n,"-addext","subjectAltName=DNS:localhost,IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE","-addext","keyUsage=critical,digitalSignature,keyEncipherment,keyCertSign","-addext","extendedKeyUsage=serverAuth,clientAuth","-keyout",str(p/(n+"-key.pem")),"-out",str(p/(n+".pem"))])
def fp(p,n):return hashlib.sha256(ssl.PEM_cert_to_DER_cert((p/(n+".pem")).read_text())).hexdigest()
def ready(proc,port):
    for _ in range(80):
        check(proc.poll() is None,"PROCESS_EXIT")
        try:
            with socket.create_connection(("127.0.0.1",port),timeout=.5):return
        except OSError:time.sleep(.25)
    raise RuntimeError("START_TIMEOUT")
def http(p,server,identity,port,path,body,expect=200):
    ctx=ssl.create_default_context(cafile=str(p/(server+".pem")))
    if identity:ctx.load_cert_chain(p/(identity+".pem"),p/(identity+"-key.pem"))
    req=urllib.request.Request("https://127.0.0.1:"+str(port)+path,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx)).open(req,timeout=20) as r:
            code=r.status;value=json.loads(r.read(65536))
    except urllib.error.HTTPError as e:code=e.code;value={};e.close()
    check(code==expect,"HTTP_"+str(code)+"_EXPECTED_"+str(expect))
    return value
def run():
    check(platform.machine()=="aarch64","ARCH")
    with tempfile.TemporaryDirectory(prefix="direct-runtime-") as tmp:
        p=Path(tmp);tls(p/"tls")
        for n in ("portal","consumer","delivery","agent","proof","manager","admin","wrong"):cert(p,n)
        admin=p/"admin";admin.mkdir(mode=0o700);(admin/"grants").mkdir(mode=0o700)
        for dst,src in {"server.pem":"admin.pem","server-key.pem":"admin-key.pem","portal-ca.pem":"manager.pem","proof-ca.pem":"portal.pem","proof-client.pem":"proof.pem","proof-key.pem":"proof-key.pem","direct-ca.pem":"consumer.pem","direct-client.pem":"delivery.pem","direct-key.pem":"delivery-key.pem"}.items():(admin/dst).write_bytes((p/src).read_bytes())
        cmd(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(admin/"lease-signing.pem")])
        pub=cmd(["openssl","pkey","-in",str(admin/"lease-signing.pem"),"-pubout"]).decode()
        c=Client(18200,p/"tls");bao=api=portal=consumer=None
        try:
            bao=start(configure(p/"source",p/"tls",18200),c);root,keys=init(c);unseal(c,keys)
            bootstrap(c,root,pub,"direct-qa","direct-qa")
            tokens={}
            for role in ("issuer","revoker"):
                tok=c.put("auth/token/create",root,{"policies":["credential-"+role],"no_default_policy":True,"ttl":"600s"})["auth"]["client_token"]
                tokens[role]=tok;(admin/(role+"-token")).write_text(tok)
            settings={"bind":"127.0.0.1","port":18447,"portal_fingerprint":fp(p,"manager"),"jwt_issuer":"direct-qa","jwt_audience":"direct-qa","proof_origin":"https://localhost:18444","direct_origin":"https://127.0.0.1:18446","delivery_mode":"direct","project":"poc-kanban-mcp-001","ttl":120}
            (admin/"admin.json").write_text(json.dumps(settings))
            api=subprocess.Popen([sys.executable,"-c","from admin_runtime import run;from pathlib import Path;import sys;run(Path(sys.argv[1]),18200)",str(admin)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);ready(api,18447)
            def node(role,port):
                proc=subprocess.Popen(["node","/opt/qa/runtime-test.mjs",role,str(p)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);ready(proc,port);return proc
            portal=node("portal",18444);consumer=node("consumer",18446);mark("REAL_BAO_ADMIN_AND_CONSUMER")
            def ac(operation,**data):return http(p,"admin","manager",18447,"/v1/credentials",{"operation":operation,"contract":"kanban-direct-21",**data})
            ac("register_consumer",project="poc-kanban-mcp-001");ac("authorize_consumer")
            issue=ac("issue",operation_id="a"*32);lid=issue["lease_id"];check(issue["phase"]=="grant_published","ISSUE")
            check(ac("verify",lease_id=lid)["consumer_confirmed"],"VERIFY");mark("ISSUE_VERIFY")
            token=c.request("provision/data/"+path_for("portal-kanban-mcp",lid),root)["data"]["data"]["token"]
            check(token not in (admin/"grants/kanban-grants.json").read_text() and token.encode() not in (admin/"lifecycle.sqlite3").read_bytes(),"HASH_ONLY");mark("HASH_ONLY")
            def agent(msg,sid=None,identity="agent",expect=200):return http(p,"consumer",identity,18446,"/v1/direct-agent",{"lease_id":lid,"message":{"jsonrpc":"2.0",**msg},"session_id":sid},expect)
            initialize={"id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}
            first=agent(initialize);sid=first["session_id"];check(first["status"]==200 and sid,"AGENT_INIT")
            check(agent({"method":"notifications/initialized"},sid)["status"]==202,"AGENT_READY")
            result=agent({"id":2,"method":"tools/call","params":{"name":"kanban_discover","arguments":{}}},sid)
            check(result["status"]==200 and not result["body"]["result"]["isError"] and json.loads(result["body"]["result"]["content"][0]["text"])["fixture"]==21,"AGENT_USE")
            check(token not in json.dumps(result),"AGENT_LEAK");mark("INDEPENDENT_AGENT_SIMULATED_DOMAIN")
            agent(initialize,identity="wrong",expect=403);agent(initialize,identity="delivery",expect=403)
            http(p,"consumer","agent",18446,"/v1/direct-consumer",{"operation":"inspect"},403)
            check(agent({"id":3,"method":"tools/call","params":{"name":"kanban_move","arguments":{}}},sid)["body"]["error"]["code"]==-32602,"SCOPE");mark("ROLE_SCOPE_DENIAL")
            stop(consumer);consumer=node("consumer",18446);agent(initialize,expect=409)
            check(ac("resume",lease_id=lid)["lease_id"]==lid,"RESUME")
            check(ac("verify",lease_id=lid)["consumer_confirmed"],"REVERIFY");mark("RESTART_RECOVERY")
            check(ac("revoke",lease_id=lid)["phase"]=="destroyed","REVOKE");agent(initialize,expect=409)
            c.request("provision/data/"+path_for("portal-kanban-mcp",lid),root,expected=(404,))
            check(ac("revoke",lease_id=lid)["phase"]=="destroyed","REPLAY");mark("REVOKE_AND_REPLAY")
            lid2=ac("issue",operation_id="b"*32)["lease_id"]
            stop(consumer);consumer=node("consumer",18446)
            check(ac("revoke",lease_id=lid2)["phase"]=="destroyed","ABSENCE_REVOKE");mark("REVOKE_AFTER_CONSUMER_LOSS")
            audit=(p/"audit.jsonl").read_text();check(all(x not in audit for x in [token,root,*keys,*tokens.values()]),"AUDIT");mark("AUDIT")
            c.put("auth/token/revoke-self",root,{})
        finally:
            for proc in (consumer,portal,api,bao):stop(proc)
    mark("CLEANUP")
if __name__=="__main__":
    try:run();print("DIRECT_RUNTIME_RESULT=PASS scope=real_bao_admin_separate_processes_mtls_simulated_github",flush=True)
    except Exception as e:
        print("DIRECT_RUNTIME_RESULT=FAIL type="+type(e).__name__+" stage="+(str(e) if isinstance(e,RuntimeError) and str(e).replace("_","").isalnum() else "SANITIZED"),flush=True);sys.exit(1)
