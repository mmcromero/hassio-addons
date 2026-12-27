import json, os, tempfile, unittest
from pathlib import Path
from dataclasses import asdict
from owner_operations import DecisionError
from service_transfer import TransferProfile
from tailnet_policy import Profile
from operation_registry import read_registry,add_profile,FILE

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        self.file=self.root/FILE
        self.transfer=TransferProfile('fixture','source_host','ref','1'*64,'sink_app','local_fixture','source_token')
        self.network=Profile('network','100.64.0.1','100.64.0.2',10001,allow_network=True)
        self.rows=[{'kind':'secret_transfer','profile':asdict(self.transfer)},{'kind':'tailnet','profile':asdict(self.network)}]
    def tearDown(self):
        os.close(self.fd);self.tmp.cleanup()
    def get(self):return read_registry(self.fd,os.geteuid())
    def write(self,value):
        self.file.write_text(value if isinstance(value,str) else json.dumps(value))
        self.file.chmod(0o600)
    def test_absent_then_typed(self):
        self.assertEqual(self.get(),())
        self.write({'version':1,'profiles':self.rows})
        self.assertEqual(self.get(),(self.transfer,self.network))
    def test_reject_duplicate_names_fields_and_unknown_kind(self):
        for rows in (self.rows+[self.rows[0]], self.rows+[{'kind':'unknown','profile':{}}],
                     [{'kind':'secret_transfer','profile':{**asdict(self.transfer),'path':'/fixture'}}]):
            self.write({'version':1,'profiles':rows})
            with self.assertRaises(DecisionError):self.get()
        self.write('{"version":1,"version":1,"profiles":[]}')
        with self.assertRaises(DecisionError):self.get()
    def test_permissions_symlink_and_hardlink(self):
        self.write({'version':1,'profiles':self.rows})
        self.file.chmod(0o644)
        with self.assertRaises(DecisionError):self.get()
        other=self.root/'other';self.file.rename(other);other.chmod(0o600)
        self.file.symlink_to(other)
        with self.assertRaises(DecisionError):self.get()
        self.file.unlink();os.link(other,self.file)
        with self.assertRaises(DecisionError):self.get()
    def test_reject_unrestricted_or_invalid_profile(self):
        for p in ({**asdict(self.transfer),'recipient_app':'local_mcp_universal'},
                  {**asdict(self.transfer),'source_reference':'../fixture'}):
            self.write({'version':1,'profiles':[{'kind':'secret_transfer','profile':p}]})
            with self.assertRaises(DecisionError):self.get()
        self.write({'version':1,'profiles':[{'kind':'tailnet','profile':{**asdict(self.network),'source':'*'}}]})
        with self.assertRaises(DecisionError):self.get()
    def test_owner_add_is_atomic_and_preserves_prior(self):
        self.assertEqual(add_profile(self.fd,os.geteuid(),self.transfer),(self.transfer,))
        self.assertEqual(add_profile(self.fd,os.geteuid(),self.network),(self.transfer,self.network))
        with self.assertRaises(DecisionError):add_profile(self.fd,os.geteuid(),self.transfer)
        self.assertEqual(self.get(),(self.transfer,self.network))
