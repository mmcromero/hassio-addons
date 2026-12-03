import platform,secrets,tempfile
from pair_common import *
from runtime import tls,configure,Client,start,stop,init,unseal
from provision import Request,prepare_issue,store_issue,retrieve,destroy_after_destination_revoked,path_for
def run():
    check(platform.machine()=="aarch64","ARCH")
    cert,key,peer=setup("bao")
    with tempfile.TemporaryDirectory(prefix="pair-bao-") as tmp:
        p=Path(tmp);tls(p/"tls")
        c=Client(18200,p/"tls");proc=start(configure(p/"source",p/"tls",18200),c)
        try:
            root,keys=init(c);unseal(c,keys);c.put("sys/mounts/provision",root,{"type":"kv","options":{"version":"2"}})
            meta,token=prepare_issue(Request("portal-kanban-mcp","portal-direct","portal-governanca",900))
            path=path_for(meta["service"],meta["lease_id"])
            ids={}
            for role,policy in {"issuer":f'path "provision/data/{path}" {{ capabilities=["create","update"] }}\npath "provision/metadata/{path}" {{ capabilities=["create","update"] }}',"reader":f'path "provision/data/{path}" {{ capabilities=["read"] }}',"revoker":f'path "provision/destroy/{path}" {{ capabilities=["update"] }}'}.items():
                c.put("sys/policies/acl/pair-"+role,root,{"policy":policy})
                ids[role]=c.put("auth/token/create",root,{"policies":["pair-"+role],"no_default_policy":True,"ttl":"900s"})["auth"]
            store_issue(c,ids["issuer"]["client_token"],meta,token)
            c.request("provision/data/"+path,ids["issuer"]["client_token"],expected=(403,))
            c.request("provision/data/services/other/"+meta["lease_id"],ids["reader"]["client_token"],expected=(403,))
            mark("REAL_BAO_ACL=PASS")
            state={"issued":False,"done":False}
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*a):pass
                def do_POST(self):
                    status=403;out={}
                    try:
                        check(hashlib.sha256(self.connection.getpeercert(binary_form=True)).hexdigest()==fp(peer),"PIN")
                        n=int(self.headers.get("Content-Length","0"));check(0<n<=4096 and not self.headers.get("Transfer-Encoding") and not self.headers.get("Origin"),"REQUEST")
                        body=json.loads(self.rfile.read(n))
                        if self.path=="/deliver" and body=={} and not state["issued"]:
                            value=retrieve(c,ids["reader"]["client_token"],meta,"portal-direct")
                            out={"meta":meta,"bearer":value};state["issued"]=True;status=200
                            mark("MTLS_SCOPED_DELIVERY=PASS")
                        elif self.path=="/revoke" and state["issued"] and not state["done"] and body=={"lease_id":meta["lease_id"],"destination_denied":True}:
                            c.put("auth/token/revoke-accessor",root,{"accessor":ids["reader"]["accessor"]})
                            c.request("provision/data/"+path,ids["reader"]["client_token"],expected=(403,))
                            destroy_after_destination_revoked(c,ids["revoker"]["client_token"],meta,True)
                            c.request("provision/data/"+path,root,expected=(404,))
                            audit=(p/"audit.jsonl").read_text()
                            check(all(x not in audit for x in [token,root,*keys,*[a["client_token"] for a in ids.values()]]),"AUDIT")
                            for role in ("issuer","revoker"):c.put("auth/token/revoke-accessor",root,{"accessor":ids[role]["accessor"]})
                            c.put("auth/token/revoke-self",root,{})
                            state["done"]=True;out={"destroyed":True};status=200
                            mark("REVOKE_AUDIT=PASS")
                    except Exception:status=409;out={}
                    raw=json.dumps(out).encode();self.send_response(status);self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(raw)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.load_cert_chain(cert,key);ctx.load_verify_locations(cafile=str(peer));ctx.verify_mode=ssl.CERT_REQUIRED
            class Server(HTTPServer):
                def get_request(self):
                    s,a=super().get_request();s.settimeout(8)
                    try:return ctx.wrap_socket(s,server_side=True),a
                    except BaseException:s.close();raise
            with Server(("0.0.0.0",18446),Handler) as srv:
                srv.timeout=1;mark("BAO_READY")
                end=time.monotonic()+600
                while not state["done"] and time.monotonic()<end:srv.handle_request()
                check(state["done"],"TIMEOUT")
            mark("BAO_RESULT=PASS")
        finally:stop(proc)
if __name__=="__main__":
    try:run()
    except Exception as e:mark("BAO_RESULT=FAIL "+type(e).__name__);raise SystemExit(1)
