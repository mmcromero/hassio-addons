import os,tempfile,unittest
from pathlib import Path
from server import Vault,make_app
from starlette.testclient import TestClient
import hashlib
from wiki_publisher import publish
from test_wiki import TARGET,BASE,EVIDENCE,pub
from wiki import revision
class WikiReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        for name,data in [(TARGET,BASE),(EVIDENCE[0],'Evidence')]:
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)
        self.vault=Vault(self.root)
        self.dir=self.root/'30-Conhecimento/Wiki Publicada'
        self.dir.mkdir(parents=True,mode=0o750)
        self.fd=os.open(self.dir,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    def tearDown(self):os.close(self.fd);self.tmp.cleanup()
    def test_actual_reader_approved_chain(self):
        self.assertEqual(self.vault.read_current(TARGET,os.geteuid()),BASE)
        p=pub()
        publish(self.fd,p,p.digest,self.vault.read,os.geteuid())
        text=self.vault.read_current(TARGET,os.geteuid())
        self.assertIn(p.body,text);self.assertIn(EVIDENCE[0][:-3],text)
        self.assertEqual(self.vault.read(TARGET),BASE)
        self.assertEqual(self.vault.read_current(EVIDENCE[0],os.geteuid()),'Evidence')
        (self.root/TARGET).write_text('Owner edit')
        self.assertIn('versão-base, não estado atual',self.vault.read_current(TARGET,os.geteuid()))
    def test_missing_evidence_never_reported_current(self):
        p=pub();publish(self.fd,p,p.digest,self.vault.read,os.geteuid())
        (self.root/EVIDENCE[0]).unlink()
        result=self.vault.read_current(TARGET,os.geteuid())
        self.assertIn('evidência ausente',result)
        self.assertIn(BASE,result);self.assertNotIn(p.body,result)
    def test_empty_evidence_never_reported_current(self):
        p=pub();publish(self.fd,p,p.digest,self.vault.read,os.geteuid())
        (self.root/EVIDENCE[0]).write_text('')
        self.assertIn('não estado atual',self.vault.read_current(TARGET,os.geteuid()))
    def test_agent_or_insecure_folder_not_authority(self):
        p=pub();publish(self.fd,p,p.digest,self.vault.read,os.geteuid())
        self.assertNotIn(p.body,self.vault.read_current(TARGET,os.geteuid()+1))
        self.dir.chmod(0o777)
        self.assertNotIn(p.body,self.vault.read_current(TARGET,os.geteuid()))

    def test_http_two_independent_identities_same_revision(self):
        p=pub();publish(self.fd,p,p.digest,self.vault.read,os.geteuid())
        ids={x:hashlib.sha256(x.encode()).hexdigest() for x in ("Dot","Claude")}
        with TestClient(make_app(self.root,ids,["testserver"],publisher_uid=os.geteuid())) as c:
            for a in ids:
                headers={"Accept":"application/json, text/event-stream","Content-Type":"application/json","Authorization":"Bearer "+a}
                r=c.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"ler_nota","arguments":{"path":TARGET}}})
                self.assertEqual(r.status_code,200)
                self.assertIn(p.body,r.json()["result"]["content"][0]["text"])

    def test_metadata_baseline_current_scope_and_invalid_evidence(self):
        self.assertEqual(self.vault.revision_metadata(TARGET,os.geteuid()),
            dict(target=TARGET,status='baseline',revision=revision(BASE),as_of=None,evidence=[]))
        self.assertEqual(self.vault.read_current(TARGET,os.geteuid()),BASE)
        for path in (EVIDENCE[0],'10-Decisões/AGENTS.md','20-Projetos/Projeto - Inexistente.md','20-Projetos/../10-Decisões/AGENTS.md'):
            with self.assertRaises(ValueError):
                self.vault.revision_metadata(path,os.geteuid())
        p=pub();publish(self.fd,p,p.digest,self.vault.read,os.geteuid())
        meta=self.vault.revision_metadata(TARGET,os.geteuid())
        self.assertEqual(meta,dict(target=TARGET,status='current',revision=p.digest,as_of=p.as_of,evidence=list(EVIDENCE)))
        self.assertEqual(self.vault.read(TARGET),BASE)
        (self.root/EVIDENCE[0]).write_text('  ')
        with self.assertRaises(ValueError):
            self.vault.revision_metadata(TARGET,os.geteuid())
        (self.root/EVIDENCE[0]).write_text('Evidence')
        (self.root/TARGET).write_text('Changed base')
        with self.assertRaises(ValueError):
            self.vault.revision_metadata(TARGET,os.geteuid())

    def test_metadata_http_legacy_auth_and_exact_hash(self):
        ids={x:hashlib.sha256(x.encode()).hexdigest() for x in ("Dot","Claude")}
        app=make_app(self.root,ids,["testserver"],publisher_uid=os.geteuid())
        import json
        with TestClient(app) as c:
            def rpc(a,name,args):
                h={"Accept":"application/json, text/event-stream","Content-Type":"application/json"}
                if a:h["Authorization"]="Bearer "+a
                return c.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
            self.assertEqual(rpc(None,'consultar_revisao_projeto',{'path':TARGET}).status_code,401)
            for a in ids:
                r=rpc(a,'consultar_revisao_projeto',{'path':TARGET})
                self.assertEqual(r.status_code,200)
                result=r.json()['result'];self.assertFalse(result.get('isError'),result)
                self.assertEqual(json.loads(result['content'][0]['text'])['revision'],revision(BASE))
                self.assertEqual(rpc(a,'ler_nota',{'path':TARGET}).json()['result']['content'][0]['text'],BASE)
                bad=rpc(a,'consultar_revisao_projeto',{'path':EVIDENCE[0]}).json()['result']
                self.assertTrue(bad.get('isError'))
