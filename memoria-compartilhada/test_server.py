import hashlib
import tempfile
import unittest
from pathlib import Path
from starlette.testclient import TestClient
from server import Vault, make_app

class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"vault"
        (self.root/"40-Agentes"/"Dot").mkdir(parents=True)
        (self.root/"40-Agentes"/"Claude").mkdir()
        (self.root/"10-Decisões").mkdir()
        (self.root/"10-Decisões"/"d.md").write_text("original")
        self.v=Vault(self.root)
    def test_vault(self):
        self.assertEqual(self.v.read("10-Decisões/d.md"),"original")
        self.assertEqual(self.v.list()["notes"],["10-Decisões/d.md"])
        self.v.create("Dot","ação.md","texto")
        with self.assertRaises(FileExistsError):
            self.v.create("Dot","ação.md","novo")
        self.assertEqual(self.v.read("40-Agentes/Dot/ação.md"),"texto")
    def test_boundaries(self):
        for filename in ["../Claude/f.md","/f.md","../../10-Decisões/d.md",".hidden.md","f.txt"]:
            with self.assertRaises(ValueError):self.v.create("Dot",filename,"texto")
        (self.root/"40-Agentes"/"Dot"/"alias.md").symlink_to("/etc/passwd")
        with self.assertRaises(OSError):self.v.read("40-Agentes/Dot/alias.md")
        self.assertNotIn("40-Agentes/Dot/alias.md",self.v.list()["notes"])
    def test_http(self):
        ids={x:hashlib.sha256(x.encode()).hexdigest() for x in ("Dot","Claude")}
        with TestClient(make_app(self.root,ids,["testserver"])) as c:
            base={"Accept":"application/json, text/event-stream","Content-Type":"application/json"}
            def call(method,params=None,agent=None):
                headers=base|({"Authorization":"Bearer "+agent} if agent else {})
                return c.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,"method":method,"params":params or {}})
            self.assertEqual(call("tools/list").status_code,401)
            self.assertEqual(call("tools/list",agent="unknown").status_code,401)
            for a in ("Dot","Claude"):
                r=call("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"test","version":"1"}},a)
                self.assertEqual(r.status_code,200,r.text)
                r=call("tools/list",agent=a)
                self.assertEqual({t["name"] for t in r.json()["result"]["tools"]},{"listar_notas","buscar_notas","ler_nota","criar_nota","consultar_revisao_projeto"})
                r=call("tools/call",{"name":"criar_nota","arguments":{"filename":"nota.md","markdown":a}},a)
                self.assertFalse(r.json()["result"].get("isError"),r.text)
                self.assertEqual((self.root/"40-Agentes"/a/"nota.md").read_text(),a)
            r=call("tools/call",{"name":"buscar_notas","arguments":{"query":"original"}},"Dot")
            import json; self.assertEqual(json.loads(r.json()["result"]["content"][0]["text"])["matches"][0]["path"],"10-Decisões/d.md")
            r=call("tools/call",{"name":"criar_nota","arguments":{"filename":"../Claude/novo.md","markdown":"x"}},"Dot")
            self.assertTrue(r.json()["result"]["isError"])
            self.assertFalse((self.root/"40-Agentes"/"Claude"/"novo.md").exists())
            self.assertEqual((self.root/"10-Decisões"/"d.md").read_text(),"original")

if __name__=="__main__":unittest.main()
