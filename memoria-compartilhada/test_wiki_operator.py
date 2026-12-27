import os,tempfile,unittest
from pathlib import Path
from server import Vault
from wiki import WikiError
from wiki_operator import apply,preview,inspect,index,registry,save_index
from test_wiki import TARGET,BASE,EVIDENCE,pub
PROPOSAL='40-Agentes/Dot/proposta.md'
class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.root.joinpath('30-Conhecimento').mkdir()
        self.p=pub()
        for name,data in [(TARGET,BASE),(EVIDENCE[0],'Evidence'),(PROPOSAL,self.p.encode())]:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data)
        self.vault=Vault(self.root)
        self.kw={'owner':os.geteuid(),'group':os.getegid()}
    def tearDown(self):self.tmp.cleanup()
    def test_preview_publish_index_and_lint(self):
        self.assertEqual(preview(self.vault,PROPOSAL,**self.kw)['digest'],self.p.digest)
        old=os.umask(0o077)
        try:self.assertEqual(apply(self.vault,PROPOSAL,self.p.digest,**self.kw)['status'],'current')
        finally:os.umask(old)
        row=inspect(self.vault,TARGET,**self.kw)
        self.assertEqual(row['revision'],self.p.digest);self.assertEqual(row['missing_evidence'],[])
        self.assertIn(row['publication'][:-3],index(self.vault,[TARGET],**self.kw))
        self.assertEqual(self.vault.read(TARGET),BASE)
        self.root.joinpath(EVIDENCE[0]).unlink()
        self.assertEqual(inspect(self.vault,TARGET,**self.kw)['missing_evidence'],list(EVIDENCE))
    def test_human_index_snapshot_no_overwrite(self):
        a=save_index(self.vault,[TARGET],**self.kw)
        self.assertEqual(a,save_index(self.vault,[TARGET],**self.kw))
        content=self.vault.read(a['path'])
        self.assertIn('Fotografia',content)
        apply(self.vault,PROPOSAL,self.p.digest,**self.kw)
        b=save_index(self.vault,[TARGET],**self.kw)
        self.assertNotEqual(a['path'],b['path'])
        self.assertEqual(self.vault.read(a['path']),content)
        self.assertIn(self.p.digest,self.vault.read(b['path']))
        self.assertEqual(self.vault.read(TARGET),BASE)
        self.assertEqual((self.root/b['path']).stat().st_mode&0o777,0o640)
    def test_index_invalid_or_tampered(self):
        for targets in ([],[TARGET,TARGET]):
            with self.assertRaises(WikiError):save_index(self.vault,targets,**self.kw)
        a=save_index(self.vault,[TARGET],**self.kw)
        (self.root/a['path']).write_text('Owner edit')
        with self.assertRaises(WikiError):save_index(self.vault,[TARGET],**self.kw)
        self.assertEqual(self.vault.read(a['path']),'Owner edit')
    def test_wrong_digest_and_wrong_path(self):
        with self.assertRaises(WikiError): apply(self.vault,PROPOSAL,'0'*64,**self.kw)
        with self.assertRaises(WikiError): preview(self.vault,TARGET,**self.kw)
        self.assertFalse(self.root.joinpath('30-Conhecimento/Wiki Publicada').exists())
    def test_no_adoption_of_unsafe_existing_registry(self):
        root=self.root/'30-Conhecimento/Wiki Publicada';root.mkdir(mode=0o777);root.chmod(0o777)
        with self.assertRaises(WikiError):
            with registry(self.vault,create=True,**self.kw): pass
        self.assertEqual(root.stat().st_mode&0o777,0o777)
