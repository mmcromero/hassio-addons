"""Synthetic real TLS and actor boundaries; no actual vault or server access."""
import hashlib, os, socket, ssl, subprocess, tempfile, threading, time, unittest
from pathlib import Path
import httpx
import uvicorn
from starlette.testclient import TestClient
from delegated_mtls import ACTORS, protocol_for, existing_actors
from server import make_app, Vault

def openssl(root,*args):
    subprocess.run(["openssl",*args],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def certs(root):
    openssl(root,"req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=fixture CA",
            "-keyout","ca.key","-out","ca.pem")
    for name,ext in (("server","subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth"),
                      ("gateway","extendedKeyUsage=clientAuth"),("other","extendedKeyUsage=clientAuth")):
        openssl(root,"req","-new","-newkey","rsa:2048","-nodes","-subj","/CN="+name,
                "-keyout",name+".key","-out",name+".csr")
        (root/(name+".ext")).write_text(ext+"\n")
        openssl(root,"x509","-req","-in",name+".csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial",
                "-out",name+".pem","-days","2","-extfile",name+".ext")

class TestDelegated(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.vault=self.root/"vault"
        for actor in ACTORS:(self.vault/"40-Agentes"/actor).mkdir(parents=True)
        (self.vault/"10-Decisões").mkdir()
        self.ids={agent:hashlib.sha256(agent.encode()).hexdigest() for agent in ACTORS}
    def req(self,client,actor=None,method="tools/list",params=None,extra=None,url="/mcp"):
        headers=[("Accept","application/json, text/event-stream"),("Content-Type","application/json")]
        if actor is not None:headers.append(("X-Universal-Actor",actor))
        return client.post(url,headers=headers+(extra or []),json={"jsonrpc":"2.0","id":1,"method":method,"params":params or {}})
    def test_resource_folder_admission(self):
        (self.vault/"40-Agentes"/"Muse").rmdir()
        (self.vault/"40-Agentes"/"Muse").symlink_to(self.vault/"40-Agentes"/"Dot")
        self.assertEqual(existing_actors(Vault(self.vault)),ACTORS-{"Muse"})
    def test_actor_and_atomic_replay_model(self):
        app=make_app(self.vault,{"Dot":self.ids["Dot"]},["testserver"],delegated=True)
        with TestClient(app,base_url="https://testserver") as c:
            for bad in (None,"Owner","dot","Unknown"):
                self.assertEqual(self.req(c,bad).status_code,401)
            self.assertEqual(self.req(c,"Claude",extra=[("X-Universal-Actor","Dot")]).status_code,401)
            self.assertEqual(self.req(c,"Claude",extra=[("Authorization","Bearer Dot")]).status_code,401)
            for actor in ACTORS:
                args={"filename":"note.md","markdown":actor}
                self.assertFalse(self.req(c,actor,"tools/call",{"name":"criar_nota","arguments":args}).json()["result"].get("isError"))
                self.assertTrue(self.req(c,actor,"tools/call",{"name":"criar_nota","arguments":args}).json()["result"].get("isError"))
                self.assertEqual((self.vault/"40-Agentes"/actor/"note.md").read_text(),actor)
            self.assertTrue(self.req(c,"Claude","tools/call",{"name":"criar_nota","arguments":{"filename":"../Dot/forged.md","markdown":"x"}}).json()["result"]["isError"])
            self.assertFalse((self.vault/"40-Agentes"/"Dot"/"forged.md").exists())
        # The ordinary bearer listener must not honor the new actor header.
        with TestClient(make_app(self.vault,self.ids,["testserver"])) as c:
            self.assertEqual(self.req(c,"Claude").status_code,401)
            r=self.req(c,"Claude","tools/call",{"name":"criar_nota","arguments":{"filename":"legacy.md","markdown":"legacy"}},extra=[("Authorization","Bearer Dot")])
            self.assertFalse(r.json()["result"].get("isError"))
            self.assertTrue((self.vault/"40-Agentes"/"Dot"/"legacy.md").exists())
            self.assertFalse((self.vault/"40-Agentes"/"Claude"/"legacy.md").exists())
    def test_actual_tls_pin_and_mcp_actor(self):
        certs(self.root)
        pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert((self.root/"gateway.pem").read_text())).hexdigest()
        sock=socket.socket()
        try:sock.bind(("127.0.0.1",0));sock.listen()
        except OSError:
            sock.close()
            if os.getenv("MEMORIA_REQUIRE_TLS_FIXTURE")=="1":raise
            self.skipTest("local socket unavailable")
        port=sock.getsockname()[1]
        app=make_app(self.vault,self.ids,[f"127.0.0.1:{port}"],delegated=True)
        config=uvicorn.Config(app,http=protocol_for(pin),ws="none",proxy_headers=False,access_log=False,log_level="critical",
            ssl_certfile=str(self.root/"server.pem"),ssl_keyfile=str(self.root/"server.key"),ssl_ca_certs=str(self.root/"ca.pem"),
            ssl_cert_reqs=ssl.CERT_REQUIRED)
        server=uvicorn.Server(config)
        worker=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        worker.start()
        try:
            deadline=time.monotonic()+5
            while not server.started and worker.is_alive() and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(server.started)
            url=f"https://127.0.0.1:{port}/mcp"
            for name in (None,"other","gateway"):
                ctx=ssl.create_default_context(cafile=str(self.root/"ca.pem"))
                if name:ctx.load_cert_chain(self.root/(name+".pem"),self.root/(name+".key"))
                with httpx.Client(verify=ctx,trust_env=False,timeout=3) as c:
                    if name!="gateway":
                        with self.assertRaises(httpx.HTTPError):self.req(c,"Dot",url=url)
                    else:
                        self.assertEqual(self.req(c,"Dot",url=url).status_code,200)
                        self.assertEqual(self.req(c,"Unknown",url=url).status_code,401)
                        r=self.req(c,"Claude","tools/call",{"name":"criar_nota","arguments":{"filename":"tls.md","markdown":"Claude"}},url=url)
                        self.assertFalse(r.json()["result"].get("isError"))
                        self.assertTrue((self.vault/"40-Agentes"/"Claude"/"tls.md").exists())
        finally:
            server.should_exit=True;worker.join(6);sock.close()
            self.assertFalse(worker.is_alive())

if __name__=="__main__":unittest.main()

