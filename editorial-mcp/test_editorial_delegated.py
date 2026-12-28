"""Private MCP bridge synthetic TLS fixture, no Funnel or external endpoints."""
import hashlib,http.client,json,os,ssl,subprocess,tempfile,unittest
from pathlib import Path
from delegated_tls import PrivateServer,start,stop
from editorial_delegated import handler_for,dispatch

def openssl(root,*args):
    subprocess.run(["openssl",*args],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def certs(root):
    openssl(root,"req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=fixture CA","-keyout","ca.key","-out","ca.pem")
    for name,ext in (("server","subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth"),("gateway","extendedKeyUsage=clientAuth"),("other","extendedKeyUsage=clientAuth")):
        openssl(root,"req","-new","-newkey","rsa:2048","-nodes","-subj","/CN="+name,"-keyout",name+".key","-out",name+".csr")
        (root/(name+".ext")).write_text(ext+"\n")
        openssl(root,"x509","-req","-in",name+".csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial","-out",name+".pem","-days","2","-extfile",name+".ext")
class Origin:
    def __init__(self):self.calls=[]
    def call(self,actor,action,data,**kw):
        self.calls.append((actor,action,data,kw))
        if action=="accounts":
            return {"accounts":[{"id":"shopa"}] if actor!="Muse" else [],"publishingAvailable":False}
        if action=="resolve":return {"connected":True,"account":"shopa","publishingAvailable":False}
        if action=="receipt":return {"found":False}
        raise AssertionError("not fixture action")
class BridgeTests(unittest.TestCase):
    def test_dispatch_actor_and_discovery(self):
        origin=Origin()
        def rpc(actor,method,params=None):
            return dispatch(origin,actor,{"jsonrpc":"2.0","id":1,"method":method,"params":params or {}})[1]
        rows=rpc("Dot","tools/list")["result"]["tools"]
        self.assertEqual(len(rows),8);self.assertNotIn("publicar_peca",{r["name"] for r in rows})
        self.assertIn("error",rpc("Muse","tools/list"))
        for actor in ("Dot","Claude","Antigravity"):
            value=rpc(actor,"tools/call",{"name":"consultar_envio","arguments":{"requestId":"synthetic_req_001","conta":"shopa"}})
            self.assertFalse(value["result"].get("isError"))
            self.assertEqual(origin.calls[-1][0],actor)
        self.assertTrue(rpc("Claude","tools/call",{"name":"publicar_peca","arguments":{}})["result"]["isError"])
    def test_private_mcp_tls(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);certs(root)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.verify_mode=ssl.CERT_REQUIRED
            ctx.load_verify_locations(cafile=str(root/"ca.pem"));ctx.load_cert_chain(root/"server.pem",root/"server.key")
            pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert((root/"gateway.pem").read_text())).hexdigest()
            origin=Origin()
            try:srv=PrivateServer(("127.0.0.1",0),handler_for(origin),ctx,pin,"")
            except OSError:
                if os.getenv("EDITORIAL_REQUIRE_TLS_FIXTURE")=="1":raise
                self.skipTest("local TLS socket unavailable")
            port=srv.server_port;srv.host=f"127.0.0.1:{port}";pair=start(srv)
            def call(actor,cert="gateway",extra=None):
                sslctx=ssl.create_default_context(cafile=str(root/"ca.pem"))
                if cert:sslctx.load_cert_chain(root/(cert+".pem"),root/(cert+".key"))
                c=http.client.HTTPSConnection("127.0.0.1",port,context=sslctx,timeout=4)
                try:
                    c.request("POST","/mcp",json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/list"}),
                              {"Content-Type":"application/json","X-Universal-Actor":actor,**(extra or {})})
                    r=c.getresponse();return r.status,json.loads(r.read())
                finally:c.close()
            try:
                for cert in (None,"other"):
                    with self.assertRaises(OSError):call("Dot",cert)
                self.assertEqual(call("Owner")[0],403)
                self.assertEqual(call("Claude",extra={"Authorization":"Bearer fixture"})[0],403)
                self.assertEqual(call("Claude")[0],200);self.assertEqual(origin.calls[-1][0],"Claude")
            finally:stop(pair)
if __name__=="__main__":unittest.main()

