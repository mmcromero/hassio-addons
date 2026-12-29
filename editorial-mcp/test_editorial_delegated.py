"""Private MCP bridge synthetic TLS fixture, no Funnel or external endpoints."""
import hashlib,http.client,json,os,ssl,tempfile,unittest
from pathlib import Path
from delegated_tls import PrivateServer,start,stop
from editorial_delegated import handler_for,dispatch

# Fixture-only TLS certificates; no network or new apk depot dependency.
def certs(root):
    from datetime import datetime, timedelta, timezone
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    now=datetime.now(timezone.utc)
    def subject(name):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,name)])
    def builder(name,issuer,key):
        return (x509.CertificateBuilder().subject_name(subject(name)).issuer_name(issuer)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=2)))
    ca_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    ca_name=subject("fixture CA")
    ca=(builder("fixture CA",ca_name,ca_key)
        .add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
        .add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),critical=True)
        .sign(ca_key,hashes.SHA256()))
    (root/"ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    for name in ("server","gateway","other"):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cert=(builder(name,ca_name,key).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),critical=False)
            .add_extension(x509.KeyUsage(True,False,True,False,False,False,False,False,False),critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH if name=="server" else ExtendedKeyUsageOID.CLIENT_AUTH]),critical=False))
        if name=="server":
            cert=cert.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),critical=False)
        (root/(name+".pem")).write_bytes(cert.sign(ca_key,hashes.SHA256()).public_bytes(serialization.Encoding.PEM))
        key_path=root/(name+".key")
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        key_path.chmod(0o600)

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

