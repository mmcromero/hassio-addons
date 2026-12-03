import os,sys,ssl,json,hashlib,base64,subprocess,time,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from runtime import tls,configure,Client,start,stop,init,unseal,NoRedirect
from bootstrap_credentials import configure as bootstrap
from credential_admin import CredentialAdmin,create_server
from credential_lifecycle import Lifecycle
from credential_journal import CredentialJournal
from lease_identity import LeaseIdentity
from direct_delivery import DirectDelivery
from portal_grants import PortalGrants
from admin_runtime import ConsumerProof
from provision import path_for
os.umask(0o077)
ROOT=Path("/data/live-qa")
HOST="45c28620-direct-live-qa"
PORTAL="45c28620-portal-governanca"
CONSUMER="45c28620-direct-credential-consumer"
BOARD="PVT_kwHOAINYaM4BuQbZ"
ITEMS={"PVTI_lAHOAINYaM4BuQbZzhNxXn0","PVTI_lAHOAINYaM4BuQbZzhNxY7U"}
def check(v,stage):
    if not v:raise RuntimeError(stage)
def mark(v):print("LIVE_DIRECT_QA "+v+"=PASS",flush=True)
def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=40).stdout
def cert(name):return ROOT/(name+".pem")
def key(name):return ROOT/(name+"-key.pem")
def fingerprint(name):return hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert(name).read_text())).hexdigest()
def prepare():
    for name in ("server","manager","proof","delivery","agent"):
        c,k=cert(name),key(name)
        if not c.exists() and not k.exists():
            kind="server" if name=="server" else "client"
            cmd(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN="+HOST+"-"+name,"-addext","subjectAltName=DNS:"+HOST+",DNS:localhost,IP:127.0.0.1","-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage="+kind+"Auth","-out",str(c),"-keyout",str(k)])
            c.chmod(0o600);k.chmod(0o600)
        check(c.is_file() and k.is_file() and not c.is_symlink() and not k.is_symlink(),"IDENTITY")
        check(cmd(["openssl","x509","-in",str(c),"-pubkey","-noout"])==cmd(["openssl","pkey","-in",str(k),"-pubout"]),"KEY")
        cmd(["openssl","x509","-in",str(c),"-checkend","900","-noout"])
        print("LIVE_QA_BAO_PUBLIC kind="+name+" sha256="+fingerprint(name)+" cert_der_base64="+base64.b64encode(ssl.PEM_cert_to_DER_cert(c.read_text())).decode(),flush=True)
    check(len({fingerprint(n) for n in ("server","manager","proof","delivery","agent")})==5,"DISTINCT")
def peer(p,name,body):
    raw=base64.b64decode(body[name+"_cert"],validate=True)
    check(len(raw)<=8192 and hashlib.sha256(raw).hexdigest()==body[name+"_sha"],"PEER_PIN")
    f=p/(name+".pem");f.write_text(ssl.DER_cert_to_PEM_cert(raw));return f
def http(origin,path,ca,identity,body,expected=200):
    context=ssl.create_default_context(cafile=str(ca));context.minimum_version=ssl.TLSVersion.TLSv1_2;context.load_cert_chain(cert(identity),key(identity))
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=context))
    req=urllib.request.Request(origin+path,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    try:
        with opener.open(req,timeout=100) as r:
            status=r.status;value=json.loads(r.read(65536))
    except urllib.error.HTTPError as e:status=e.code;value={};e.close()
    check(status==expected,"HTTP_"+str(status)+"_EXPECTED_"+str(expected));return value
def run(peers):
    with tempfile.TemporaryDirectory(prefix="synthetic-live-") as tmp:
        p=Path(tmp);tls(p/"tls");c=Client(18200,p/"tls")
        portal=peer(p,"portal_server",peers);portalClient=peer(p,"portal_client",peers);consumer=peer(p,"consumer_server",peers)
        authCA=p/"admin-clients.pem";authCA.write_bytes(cert("manager").read_bytes()+portalClient.read_bytes())
        check(len({fingerprint(n) for n in ("server","manager","proof","delivery","agent")}|{peers[n+"_sha"] for n in ("portal_server","portal_client","consumer_server")})==8,"IDENTITY_COLLISION")
        sign=p/"lease-signing.pem";cmd(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(sign)])
        public=cmd(["openssl","pkey","-in",str(sign),"-pubout"]).decode()
        proc=server=worker=None;root=None;leases=[]
        try:
            proc=start(configure(p/"source",p/"tls",18200),c);root,shares=init(c);unseal(c,shares);bootstrap(c,root,public,"live-qa","live-qa")
            auth={}
            for role in ("issuer","revoker"):auth[role]=c.put("auth/token/create",root,{"policies":["credential-"+role],"no_default_policy":True,"ttl":"900s"})["auth"]
            ids=LeaseIdentity(c,sign,"live-qa","live-qa",service="portal-kanban-mcp")
            delivery=DirectDelivery("https://"+CONSUMER+":18446",consumer,cert("delivery"),key("delivery"))
            proof=ConsumerProof("https://"+PORTAL+":8444",portal,cert("proof"),key("proof"))
            def observe(mode,meta,receipt):
                if mode=="used":return delivery.probe(meta,mode) and proof.observe(mode,meta,receipt)
                try:
                    if delivery.probe(meta,mode) and proof.observe(mode,meta,receipt):return True
                except Exception:pass
                return proof.observe("grant_absent",meta,receipt)
            (p/"grants").mkdir(mode=0o700)
            grants=PortalGrants(p/"grants","poc-kanban-mcp-001",lambda meta:observe("denied",meta,meta["lease_id"][:16]),consumer="portal-direct")
            contract=grants.contract(delivery,600);cid=contract.contract_id
            lifecycle=Lifecycle(c,auth["issuer"]["client_token"],auth["revoker"]["client_token"],ids.reader,ids.revoke,CredentialJournal(p),retire_reader=ids.retire)
            manager=fingerprint("manager");reader=peers["portal_client_sha"]
            class Admin(CredentialAdmin):
                def execute(self,fp,request):
                    check(fp==manager,"ADMIN_IDENTITY");return super().execute(fp,request)
                def read_grants(self,fp,request):
                    check(fp==reader,"GRANT_READER");return super().read_grants(fp,request)
            admin=Admin(lifecycle,{cid:contract},{manager:{cid},reader:{cid}},lambda _,meta,r:observe("used",meta,r["credential_id"]),reconcile=lambda _,meta:delivery.reconcile(meta),projects={cid:"poc-kanban-mcp-001"},grant_readers={cid:grants.read_active})
            ctx=ssl.create_default_context(ssl.Purpose.CLIENT_AUTH,cafile=str(authCA));ctx.load_cert_chain(cert("server"),key("server"));ctx.verify_mode=ssl.CERT_REQUIRED
            server=create_server(("0.0.0.0",18447),ctx,admin);worker=threading.Thread(target=server.serve_forever);worker.start()
            mark("REAL_BAO_ADMIN")
            def ac(op,**args):return http("https://localhost:18447","/v1/credentials",cert("server"),"manager",{"operation":op,"contract":cid,**args})
            def ag(lid,message,sid=None,identity="agent",expected=200):
                return http("https://"+CONSUMER+":18446","/v1/direct-agent",consumer,identity,{"lease_id":lid,"message":{"jsonrpc":"2.0",**message},"session_id":sid},expected)
            ac("register_consumer",project="poc-kanban-mcp-001");ac("authorize_consumer")
            issue=ac("issue",operation_id="a"*32);lid=issue["lease_id"];leases.append(lid);check(issue["phase"]=="grant_published","ISSUE")
            check(ac("verify",lease_id=lid)["consumer_confirmed"],"VERIFY");mark("LIVE_USE_PROOF")
            initialize={"id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}
            first=ag(lid,initialize);sid=first["session_id"];check(first["status"]==200 and sid,"INIT")
            check(ag(lid,{"method":"notifications/initialized"},sid)["status"]==202,"READY")
            listed=ag(lid,{"id":2,"method":"tools/list"},sid)["body"]["result"]["tools"]
            check({x["name"] for x in listed}=={"kanban_discover","kanban_get_board","kanban_get_card","kanban_verify"},"OPS")
            def call(op,args,n):
                v=ag(lid,{"id":n,"method":"tools/call","params":{"name":"kanban_"+op,"arguments":args}},sid)
                check(v["status"]==200 and not v["body"]["result"]["isError"],"TOOL_"+op.upper())
                return json.loads(v["body"]["result"]["content"][0]["text"])
            check(call("discover",{},3)["boardId"]==BOARD,"BOARD_ID");mark("GITHUB_REAL_DISCOVER")
            board=call("get_board",{},4)["board"];check(board["id"]==BOARD and {i["id"] for i in board["items"]}==ITEMS,"BOARD_ITEMS");mark("GITHUB_REAL_BOARD")
            for i,item in enumerate(sorted(ITEMS),5):check(call("get_card",{"itemId":item},i)["item"]["id"]==item,"CARD_ID")
            mark("GITHUB_REAL_CARDS")
            ag(lid,initialize,identity="delivery",expected=403)
            denied=ag(lid,{"id":10,"method":"tools/call","params":{"name":"kanban_move","arguments":{}}},sid)
            check(denied["body"]["error"]["code"]==-32602,"WRITE_DENIED");mark("ROLE_AND_WRITE_DENIAL")
            rotated=ac("renew",lease_id=lid,operation_id="b"*32);new=rotated["lease_id"];leases.append(new)
            check(new!=lid and rotated["phase"]=="grant_published","ROTATION")
            ag(lid,initialize,expected=409);check(ac("status",lease_id=lid)["phase"]=="destroyed","OLD_REVOKED")
            check(ac("verify",lease_id=new)["consumer_confirmed"],"NEW_USE");mark("RENEW_AND_OLD_DENIED")
            check(ac("revoke",lease_id=new)["phase"]=="destroyed","REVOKE");ag(new,initialize,expected=409)
            check(ac("revoke",lease_id=new)["phase"]=="destroyed","REPLAY")
            for lease in leases:c.request("provision/data/"+path_for("portal-kanban-mcp",lease),root,expected=(404,))
            mark("REVOKE_DESTROY_REPLAY")
            check(grants.read_active()==[],"GRANT_REMAINS")
            check(all(v not in (p/"audit.jsonl").read_text() for v in [root,*shares,*[a["client_token"] for a in auth.values()]]),"AUDIT")
            mark("AUDIT")
        finally:
            # No persistent production service. Stop grant authority on any error; caller disables consumer and listener.
            if root and server:
                for lid in leases:
                    try:ac("revoke",lease_id=lid)
                    except Exception:pass
            if root:
                try:c.put("auth/token/revoke-self",root,{})
                except Exception:pass
            if server:server.shutdown();server.server_close()
            if worker:worker.join(timeout=10)
            stop(proc)
    mark("CLEANUP")
if __name__=="__main__":
    try:
        prepare()
        opts=json.loads((ROOT/"options.json").read_text())
        if opts["stage"]=="prepare":
            print("LIVE_QA_BAO=PREPARED",flush=True)
            while True:time.sleep(10)
        check(opts["stage"]=="run","STAGE")
        run(json.loads(opts["peers"]))
        print("LIVE_DIRECT_QA_RESULT=PASS scope=real_github_fixture_21_read_only_synthetic_bearer",flush=True)
    except Exception as e:
        print("LIVE_DIRECT_QA_RESULT=FAIL type="+type(e).__name__+" stage="+(str(e) if isinstance(e,RuntimeError) and str(e).replace("_","").isalnum() else "SANITIZED"),flush=True)
        sys.exit(1)
