import os,sys,json,ssl,platform,subprocess,tempfile,time,secrets,hashlib,http.client
from pathlib import Path
from runtime import tls,configure,Client,start,stop,init,unseal
from provision import Request,prepare_issue,store_issue,retrieve,destroy_after_destination_revoked,path_for
os.umask(0o077)
def check(v,stage):
    if not v: raise RuntimeError(stage)
def mark(v): print("DIRECT_QA "+v+"=PASS",flush=True)
def run():
    check(platform.machine()=="aarch64","ARCH")
    mark("ARM64")
    with tempfile.TemporaryDirectory(prefix="direct-qa-") as tmp:
        p=Path(tmp); tls(p/"tls")
        c=Client(18200,p/"tls"); bao=node=None
        try:
            bao=start(configure(p/"source",p/"tls",18200),c)
            root,keys=init(c); unseal(c,keys); mark("REAL_BAO")
            c.put("sys/mounts/provision",root,{"type":"kv","options":{"version":"2"}})
            meta,token=prepare_issue(Request("portal-kanban-mcp","portal-direct","portal-governanca",120))
            path=path_for(meta["service"],meta["lease_id"])
            ids={}
            for role,policy in {
                "issuer":f'path "provision/data/{path}" {{ capabilities=["create","update"] }}\npath "provision/metadata/{path}" {{ capabilities=["create","update"] }}',
                "reader":f'path "provision/data/{path}" {{ capabilities=["read"] }}',
                "revoker":f'path "provision/destroy/{path}" {{ capabilities=["update"] }}'
            }.items():
                c.put("sys/policies/acl/direct-"+role,root,{"policy":policy})
                ids[role]=c.put("auth/token/create",root,{"policies":["direct-"+role],"no_default_policy":True,"ttl":"120s"})["auth"]
            store_issue(c,ids["issuer"]["client_token"],meta,token)
            c.request("provision/data/"+path,ids["issuer"]["client_token"],expected=(403,))
            c.request("provision/data/services/other/"+meta["lease_id"],ids["reader"]["client_token"],expected=(403,))
            c.request("provision/data/"+path,expected=(403,))
            received=retrieve(c,ids["reader"]["client_token"],meta,"portal-direct")
            check(received==token,"VALUE");mark("KV_SCOPED_DELIVERY")
            grant={"actor":"homologacao-17","projectId":"poc-kanban-mcp-001","repository":"mmcromero/poc-kanban-mcp-001","repositoryId":"R_kgDOWD-y9Q","operations":["discover","get_board","get_card","verify"],"tokenHash":meta["token_hash"],"expiresAt":meta["expires_at"]}
            def grants(items):
                f=p/"grants.json"; q=p/"grants.tmp";q.write_text(json.dumps({"version":1,"grants":items}));q.replace(f)
            grants([grant]);check(token not in (p/"grants.json").read_text(),"HASH_ONLY");mark("HASH_ONLY")
            node=subprocess.Popen(["node","/opt/direct-qa/handler.mjs",str(p)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            check(node.stdout.readline().strip()=="DIRECT_HANDLER_READY","HANDLER_START")
            ctx=ssl.create_default_context(cafile=str(p/"tls/cert.pem"))
            def post(msg,bearer=received,sid=None,origin=False):
                conn=http.client.HTTPSConnection("localhost",18444,context=ctx,timeout=10)
                headers={"Authorization":"Bearer "+bearer,"Content-Type":"application/json"}
                if sid:headers.update({"Mcp-Session-Id":sid,"Mcp-Protocol-Version":"2025-11-25"})
                if origin:headers["Origin"]="https://invalid.example"
                try:
                    conn.request("POST","/internal/kanban-mcp",json.dumps({"jsonrpc":"2.0",**msg}),headers)
                    r=conn.getresponse();raw=r.read();return r.status,json.loads(raw) if raw else {},r.getheader("Mcp-Session-Id")
                finally:conn.close()
            initialize={"id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}
            status,body,sid=post(initialize);check(status==200 and sid and body["result"]["serverInfo"]["name"]=="portal-kanban","INIT")
            check(post({"method":"notifications/initialized"},sid=sid)[0]==202,"READY")
            status,body,_=post({"id":2,"method":"tools/list"},sid=sid)
            check(status==200 and len(body["result"]["tools"])==4,"TOOLS")
            status,body,_=post({"id":3,"method":"tools/call","params":{"name":"kanban_discover","arguments":{}}},sid=sid)
            check(status==200 and not body["result"]["isError"] and json.loads(body["result"]["content"][0]["text"])["fixture"]==21,"DIRECT_USE");mark("MCP_DIRECT_DOMAIN_SIMULATED")
            check(post(initialize,bearer="0"*64)[0]==401,"WRONG_BEARER")
            check(post(initialize,origin=True)[0]==403,"ORIGIN")
            check(post({"id":4,"method":"tools/call","params":{"name":"kanban_move","arguments":{}}},sid=sid)[1]["error"]["code"]==-32602,"SCOPE");mark("NEGATIVES")
            grants([]);check(post(initialize)[0]==401 and post({"id":5,"method":"ping"},sid=sid)[0]==401,"DENIAL");mark("DESTINATION_FIRST")
            c.put("auth/token/revoke-accessor",root,{"accessor":ids["reader"]["accessor"]})
            c.request("provision/data/"+path,ids["reader"]["client_token"],expected=(403,))
            destroy_after_destination_revoked(c,ids["revoker"]["client_token"],meta,True)
            c.request("provision/data/"+path,root,expected=(404,));mark("REVOKE_DESTROY")
            audit=(p/"audit.jsonl").read_text()
            check(all(x not in audit for x in [token,root,*keys,*[a["client_token"] for a in ids.values()]]),"AUDIT")
            mark("AUDIT_NO_MARKER")
            for a in (ids["issuer"],ids["revoker"]):c.put("auth/token/revoke-accessor",root,{"accessor":a["accessor"]})
            c.put("auth/token/revoke-self",root,{})
        finally:
            stop(node);stop(bao)
    mark("CLEANUP")
if __name__=="__main__":
    try:
        run();print("DIRECT_QA RESULT=PASS scope=arm64_real_bao_real_mcp_simulated_domain_same_container",flush=True)
    except Exception as e:
        print("DIRECT_QA RESULT=FAIL type="+type(e).__name__+" stage="+(str(e) if isinstance(e,RuntimeError) and str(e).replace("_","").isalnum() else "SANITIZED"),flush=True);sys.exit(1)
