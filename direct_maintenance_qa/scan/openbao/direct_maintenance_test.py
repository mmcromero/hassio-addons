import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from direct_maintenance import DirectMaintenance
from credential_journal import CredentialJournal
from credential_lifecycle import Contract
from provision import Request

class Admin:
    def __init__(self):
        self.lifecycle=SimpleNamespace(journal=self)
        self.active=True;self.calls=[];self.now=1000
        self.old="a"*32;self.new="b"*32;self.phase="grant_published";self.expiry=900000
        self.replacement=None;self.fail=False;self.consumer=True
    def enrollment(self,b):return {"state":"active" if self.active else "suspended"}
    def issuance(self,b,k):return self.replacement
    def execute(self,fp,r):
        self.calls.append(dict(r));op=r["operation"];lid=r.get("lease_id",self.old)
        if op=="lookup":return {"lease_id":self.old,"phase":"grant_published"}
        if op=="status":return {"lease_id":lid,"phase":self.phase if lid==self.old else "grant_published","expires_at":self.expiry if lid==self.old else self.now+900000}
        if op=="verify":
            if not self.consumer:raise RuntimeError("unavailable")
            return {"consumer_confirmed":True}
        if op=="resume":self.consumer=True;return {}
        if op=="renew":
            self.replacement=self.new;self.phase="destroyed"
            if self.fail:self.fail=False;raise TimeoutError("response lost")
            return {"lease_id":self.new,"phase":"grant_published","expires_at":self.now+900000}
        raise AssertionError(op)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.a=Admin();self.c=Contract(Request("portal-kanban-mcp","portal-direct","portal-governanca",900),None,None,"kanban-direct-21")
        self.make=lambda:DirectMaintenance(self.a,"d"*64,self.c,Path(self.tmp.name),"c"*32,now=lambda:self.a.now)
    def test_inactive_no_operations(self):
        self.a.active=False
        self.assertEqual(self.make().tick(),"INACTIVE");self.assertEqual(self.a.calls,[])
    def test_existing_lease_only_and_recovery(self):
        self.assertEqual(self.make().tick(),"ACTIVE")
        self.a.consumer=False;self.assertEqual(self.make().tick(),"ACTIVE")
        self.assertIn("resume",[c["operation"] for c in self.a.calls])
        self.assertNotIn("issue",[c["operation"] for c in self.a.calls])
    def test_rotation_timeout_resume_same_operation(self):
        self.a.now=700000;self.a.fail=True
        with self.assertRaises(TimeoutError):self.make().tick()
        self.assertEqual(self.make().tick(),"RENEWED")
        ops=[x["operation_id"] for x in self.a.calls if x["operation"]=="renew"]
        self.assertEqual(len(ops),2);self.assertEqual(ops[0],ops[1])
        self.assertEqual(self.make()._read()["lease_id"],self.a.new)
    def test_explicit_revocation_never_revives(self):
        self.make().tick();self.a.phase="destroyed"
        self.assertEqual(self.make().tick(),"STOPPED_REVOKED")
        self.assertNotIn("renew",[c["operation"] for c in self.a.calls])

if __name__=="__main__":unittest.main()
