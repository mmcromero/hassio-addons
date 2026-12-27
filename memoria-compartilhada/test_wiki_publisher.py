import os,tempfile,unittest
from pathlib import Path
from wiki_publisher import publish,load
from wiki import resolve,WikiError,revision
from test_wiki import TARGET,BASE,EVIDENCE,pub
class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)
        self.fd=os.open(self.path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        self.notes={TARGET:BASE,EVIDENCE[0]:'Evidence'}
    def tearDown(self):
        os.close(self.fd);self.tmp.cleanup()
    def apply(self,p,digest=None):
        return publish(self.fd,p,digest or p.digest,self.notes.__getitem__,os.geteuid())
    def test_actual_immutable_files_and_preserved_source(self):
        p=pub()
        r=self.apply(p)
        self.assertEqual(r['status'],'current')
        self.assertEqual(self.notes[TARGET],BASE)
        q=pub(p.digest,'New state','2026-12-26')
        self.assertEqual(self.apply(q)['status'],'current')
        self.assertEqual(len(list(self.path.iterdir())),2)
        self.assertEqual(resolve(TARGET,BASE,load(self.fd,TARGET))['body'],q.body)
    def test_changed_review_base_or_missing_evidence(self):
        p=pub()
        with self.assertRaises(WikiError):self.apply(p,'0'*64)
        self.notes[TARGET]='Owner edited'
        with self.assertRaises(WikiError):self.apply(p)
        self.assertEqual(list(self.path.iterdir()),[])
        self.notes[TARGET]=BASE
        del self.notes[EVIDENCE[0]]
        with self.assertRaises(KeyError):self.apply(p)
    def test_no_overwrite_or_competing_stale_publish(self):
        p=pub();self.apply(p)
        with self.assertRaises(WikiError):self.apply(p)
        with self.assertRaises(WikiError):self.apply(pub(body='Conflicting'))
        self.assertEqual(len(list(self.path.iterdir())),1)
    def test_reject_symlink_or_unprotected_directory(self):
        p=pub();self.apply(p)
        target=list(self.path.iterdir())[0]
        other=self.path/'source';target.rename(other);target.symlink_to(other)
        with self.assertRaises(OSError):load(self.fd,TARGET)
        self.path.chmod(0o777)
        with self.assertRaises(WikiError):self.apply(pub())
