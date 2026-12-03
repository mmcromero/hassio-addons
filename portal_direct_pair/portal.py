import platform,tempfile,http.client,sys
from pair_common import *
def run():
    check(platform.machine()=="aarch64","ARCH")
    cert,key,peer=setup("portal")
    base="https://"+HOSTS["bao"]+":18446"
    ctx=context(cert,key,peer)
    # Readiness without a secret-bearing request.
    import socket
    for _ in range(90):
        try:
            with socket.create_connection((HOSTS["bao"],18446),timeout=2):pass
            break
        except OSError:time.sleep(1)
    else:raise RuntimeError("BAO_NOT_READY")
    try:call(context(cert,key,peer,False),base+"/deliver",{})
    except (OSError,urllib.error.URLError):mark("NO_CLIENT_CERT_DENIED=PASS")
    else:raise RuntimeError("ANONYMOUS_ACCEPTED")
    v=call(ctx,base+"/deliver",{});meta=v["meta"];bearer=v["bearer"]
    check(hashlib.sha256(bearer.encode()).hexdigest()==meta["token_hash"] and meta["consumer"]=="portal-direct","BINDING")
    mark("REMOTE_DELIVERY=PASS")
    with tempfile.TemporaryDirectory(prefix="pair-portal-") as tmp:
        p=Path(tmp);(p/"tls").mkdir(mode=0o700)
        (p/"tls/cert.pem").write_bytes(cert.read_bytes());(p/"tls/key.pem").write_bytes(key.read_bytes())
        grant={"actor":"homologacao-17","projectId":"poc-kanban-mcp-001","repository":"mmcromero/poc-kanban-mcp-001","repositoryId":"R_kgDOWD-y9Q","operations":["discover","get_board","get_card","verify"],"tokenHash":meta["token_hash"],"expiresAt":meta["expires_at"]}
        def grants(items):
            q=p/"grants.tmp";q.write_text(json.dumps({"version":1,"grants":items}));q.replace(p/"grants.json")
        grants([grant]);check(bearer not in (p/"grants.json").read_text(),"HASH")
        node=subprocess.Popen(["node","/opt/pair/handler.mjs",str(p)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        try:
            check(node.stdout.readline().strip()=="DIRECT_HANDLER_READY","HANDLER")
            local=ssl.create_default_context(cafile=str(cert))
            def post(body,sid=None,value=bearer):
                conn=http.client.HTTPSConnection("localhost",18444,context=local,timeout=10)
                hdr={"Authorization":"Bearer "+value,"Content-Type":"application/json"}
                if sid:hdr.update({"Mcp-Session-Id":sid,"Mcp-Protocol-Version":"2025-11-25"})
                try:
                    conn.request("POST","/internal/kanban-mcp",json.dumps({"jsonrpc":"2.0",**body}),hdr)
                    r=conn.getresponse();raw=r.read();return r.status,json.loads(raw) if raw else {},r.getheader("Mcp-Session-Id")
                finally:conn.close()
            init={"id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}
            status,body,sid=post(init);check(status==200 and sid,"INIT")
            check(post({"method":"notifications/initialized"},sid)[0]==202,"READY")
            status,body,_=post({"id":2,"method":"tools/list"},sid);check(status==200 and len(body["result"]["tools"])==4,"SCOPE")
            status,body,_=post({"id":3,"method":"tools/call","params":{"name":"kanban_discover","arguments":{}}},sid)
            check(status==200 and not body["result"]["isError"] and json.loads(body["result"]["content"][0]["text"])["fixture"]==21,"USE")
            mark("MCP_USE_SIMULATED_DOMAIN=PASS")
            check(post(init,value="0"*64)[0]==401,"WRONG")
            check(post({"id":4,"method":"tools/call","params":{"name":"kanban_move","arguments":{}}},sid)[1]["error"]["code"]==-32602,"SCOPE_DENY")
            grants([]);check(post(init)[0]==401 and post({"id":5,"method":"ping"},sid)[0]==401,"REVOKE")
            mark("DESTINATION_DENIED=PASS")
            check(call(ctx,base+"/revoke",{"lease_id":meta["lease_id"],"destination_denied":True})=={"destroyed":True},"DESTROY")
            mark("REMOTE_DESTROY=PASS")
        finally:
            node.terminate();node.wait(timeout=10)
    mark("PORTAL_RESULT=PASS")
if __name__=="__main__":
    try:run()
    except Exception as e:mark("PORTAL_RESULT=FAIL "+type(e).__name__+" "+(str(e) if isinstance(e,RuntimeError) and str(e).replace("_","").isalnum() else "SANITIZED"));raise SystemExit(1)
