import copy, unittest
from unittest.mock import patch
from gateway import Broker, principal, panel_grant_valid
from manual_access import ManualPolicy, DEFAULTS, BLOCKED, READ, WRITE
from cloudflare_adapter import CLOUDFLARE, CF_READ, CF_WRITE, validate_cloudflare_route, catalog, private_endpoint

ROUTE={"url":"https://example.tail.ts.net:8443/v1/operation","header":"Authorization","credential_file":"/protected/service","tools":sorted(CLOUDFLARE)}
AGENTS=("Dot","Claude","Muse","Antigravity")
def setup(mode,grants=()):
    config={"identities":{a:{"sha256":str(i)*64,"routes":{}} for i,a in enumerate(AGENTS,1)},"shared_routes":{"cloudflare":ROUTE}}
    opt=copy.deepcopy(DEFAULTS)
    for a in AGENTS:opt[a.lower()]["cloudflare"]=mode
    opt["owner_grants"]=list(grants)
    return Broker(config,manual_policy=ManualPolicy(opt))
class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_parity(self):
        for mode in (BLOCKED,READ,WRITE):
            b=setup(mode)
            for a in AGENTS:
                t=principal.set(a)
                try:
                    if mode==BLOCKED:
                        with self.assertRaises(PermissionError):b.route("cloudflare")
                    else:
                        self.assertEqual(set((await b.request("cloudflare")).keys()),CF_READ if mode==READ else CLOUDFLARE)
                finally:principal.reset(t)
    async def test_exact_grant(self):
        pid="a"*64
        b=setup(WRITE,["Muse|cloudflare|cloudflare_execute|"+pid])
        async def mock(agent,route,tool,args,recheck,approve):
            return approve(tool,args["plan_id"])
        with patch("gateway.cloudflare_request",mock):
            for agent in AGENTS:
                t=principal.set(agent)
                try:
                    self.assertEqual(await b.request("cloudflare","cloudflare_execute",{"plan_id":pid}),agent=="Muse")
                    self.assertFalse(await b.request("cloudflare","cloudflare_rollback",{"plan_id":pid}))
                    self.assertFalse(await b.request("cloudflare","cloudflare_execute",{"plan_id":"b"*64}))
                finally:principal.reset(t)
    async def test_read_mode_blocks_write_even_granted(self):
        b=setup(READ,["Todos|cloudflare|cloudflare_execute|"+"a"*64])
        t=principal.set("Dot")
        try:
            with self.assertRaises(PermissionError):await b.request("cloudflare","cloudflare_execute",{})
        finally:principal.reset(t)
    def test_private_only(self):
        for url in ("https://evil.example/v1/operation","http://example.tail.ts.net/v1/operation","https://example.tail.ts.net/v1/operation?x=1","https://user@example.tail.ts.net/v1/operation"):
            with self.assertRaises(ValueError):validate_cloudflare_route({**ROUTE,"url":url})
    def test_grant_types(self):
        self.assertTrue(panel_grant_valid("cloudflare","cloudflare_execute","a"*64))
        self.assertFalse(panel_grant_valid("cloudflare","cloudflare_status","a"*64))
        self.assertFalse(panel_grant_valid("cloudflare","cloudflare_execute","anything"))

    def test_tailnet_pin_is_private_and_preserves_tls_hostname_and_host(self):
        pinned={**ROUTE,"address":"100.64.42.1"}
        self.assertEqual(private_endpoint(pinned),("https://100.64.42.1:8443/v1/operation",{"Host":"example.tail.ts.net:8443"},{"sni_hostname":"example.tail.ts.net"}))
        self.assertEqual(private_endpoint(ROUTE),(ROUTE["url"],{},{}))
        for bad in ("127.0.0.1","192.168.1.2","8.8.8.8","100.128.0.1","100.64.42.1:443","100.64.42.010",None,1):
            with self.assertRaises(ValueError):validate_cloudflare_route({**ROUTE,"address":bad})
        with self.assertRaises(ValueError):validate_cloudflare_route({**ROUTE,"url":"https://example.tail.ts.net/v1/operation","address":"100.64.42.1"})

    async def test_tailnet_pin_real_tls_uses_original_sni_and_verification(self):
        import datetime,http.server,ssl,tempfile,threading
        from pathlib import Path
        import httpx
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes,serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        host="example.tail.ts.net"
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,host)])
        now=datetime.datetime.now(datetime.timezone.utc)
        cert=x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(days=1)).not_valid_after(now+datetime.timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]),critical=False).sign(key,hashes.SHA256())
        seen=[]
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(("host",self.headers["Host"]))
                self.send_response(200);self.end_headers();self.wfile.write(b"ok")
            def log_message(self,*args):pass
        with tempfile.TemporaryDirectory() as tmp:
            keypath=Path(tmp)/"key.pem";certpath=Path(tmp)/"cert.pem"
            keypath.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
            certpath.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(certpath,keypath);context.set_servername_callback(lambda sock,name,ctx:seen.append(("sni",name)))
            srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler);srv.socket=context.wrap_socket(srv.socket,server_side=True)
            thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
            try:
                _,host_header,extensions=private_endpoint({**ROUTE,"address":"100.64.42.1"})
                tls=ssl.create_default_context(cafile=str(certpath))
                endpoint="https://127.0.0.1:"+str(srv.server_port)+"/v1/operation"
                async with httpx.AsyncClient(verify=tls,trust_env=False,follow_redirects=False) as client:
                    r=await client.post(endpoint,headers=host_header,extensions=extensions);self.assertEqual(r.text,"ok")
                    self.assertIn(("sni",host),seen);self.assertIn(("host",host+":8443"),seen)
                    with self.assertRaises(httpx.ConnectError):await client.post(endpoint,headers=host_header)
            finally:
                srv.shutdown();srv.server_close();thread.join()
