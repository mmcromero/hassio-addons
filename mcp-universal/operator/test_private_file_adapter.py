import os,tempfile,unittest,stat,dataclasses
from pathlib import Path
from owner_operations import OwnerOperations,DecisionError
from service_transfer import TransferProfile,TransferPlan,binding_for,transfer
from private_file_adapter import FileSlot,Directory,PrivateFileSource,PrivateFileRecipient,ABSENT

FIXTURE=b'synthetic-secret-fixture-01'
class TestFileAdapter(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        for n in ('source','sink','journal'):(self.root/n).mkdir(mode=0o700)
        self.dirs=[]
        for n in ('source','sink'):
            fd=os.open(self.root/n,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:self.dirs.append(Directory(fd,os.geteuid()))
            finally:os.close(fd)
        self.a,self.b=self.dirs;self.source_file=self.root/'source/.fixture-token';self.target=self.root/'sink/credential'
        self.source_file.write_bytes(FIXTURE+b'\n');self.source_file.chmod(0o600)
        self.pro=TransferProfile('fixture','source_host','ref','1'*64,'sink_app','local_fixture','source_token')
        self.enabled=True;self.health=True
        self.src=PrivateFileSource(self.a,FileSlot('ref','.fixture-token',True),'source_host','1'*64,lambda:self.enabled)
        self.sink=PrivateFileRecipient(self.b,FileSlot('ref','credential'),'sink_app','local_fixture','source_token',lambda:True,lambda:self.health)
        self.store=OwnerOperations(self.root/'journal')
    def tearDown(self):
        self.store.close()
        for d in self.dirs:d.close()
        self.tmp.cleanup()
    def approve(self,p):
        b=binding_for('Muse',self.pro,p);rid,_=self.store.propose(b);self.store.decide(rid,'a'*32,'approve',b);return rid
    def test_real_private_files_initial_and_rotation(self):
        p=TransferPlan(self.pro.revision,self.sink.revision(self.pro,'initial'),'initial');r=self.approve(p)
        self.assertEqual(transfer(self.store,r,'Muse',self.pro,p,self.src,self.sink)['status'],'verified');self.assertEqual(self.target.read_bytes(),FIXTURE)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode),0o600);self.assertEqual([x.name for x in self.target.parent.iterdir() if x.name.startswith('.transfer-')],[])
        old=self.sink.revision(self.pro,'rotate');self.source_file.write_bytes(b'synthetic-secret-fixture-02\n');p=TransferPlan(self.pro.revision,old,'rotate');r=self.approve(p)
        self.assertEqual(transfer(self.store,r,'Muse',self.pro,p,self.src,self.sink)['status'],'verified');self.assertEqual(self.target.read_bytes(),b'synthetic-secret-fixture-02')
    def test_prior_file_cannot_be_overwritten_initial(self):
        p=TransferPlan(self.pro.revision,ABSENT,'initial');r=self.approve(p)
        self.target.write_bytes(b'other');self.target.chmod(0o600)
        with self.assertRaises(DecisionError):transfer(self.store,r,'Muse',self.pro,p,self.src,self.sink)
        self.assertEqual(self.target.read_bytes(),b'other')
    def test_source_symlink_hardlink_or_world_readable_never_changes_recipient(self):
        for case in ('mode','symlink','hardlink'):
            with self.subTest(case=case):
                self.source_file.unlink(missing_ok=True);other=self.root/'source/other';other.write_bytes(FIXTURE+b'\n');other.chmod(0o600)
                if case=='mode':self.source_file.write_bytes(FIXTURE+b'\n');self.source_file.chmod(0o644)
                elif case=='symlink':self.source_file.symlink_to(other)
                else:os.link(other,self.source_file)
                with self.assertRaises((DecisionError,OSError)):self.a.read(self.src.slot)
                self.assertFalse(self.target.exists());self.source_file.unlink();other.unlink()
    def test_authorization_and_health(self):
        self.enabled=False;p=TransferPlan(self.pro.revision,ABSENT,'initial');r=self.approve(p)
        with self.assertRaises(DecisionError):transfer(self.store,r,'Muse',self.pro,p,self.src,self.sink)
        self.assertFalse(self.target.exists());self.enabled=True;self.health=False
        self.assertEqual(transfer(self.store,r,'Muse',self.pro,p,self.src,self.sink)['status'],'uncertain');self.assertEqual(self.target.read_bytes(),FIXTURE)
        with self.assertRaises(DecisionError):transfer(self.store,r,'Muse',self.pro,p,self.src,self.sink)

if __name__=='__main__':unittest.main()
