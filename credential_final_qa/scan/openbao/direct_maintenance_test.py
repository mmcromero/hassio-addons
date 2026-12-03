import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from direct_maintenance import DirectMaintenance
from credential_journal import CredentialJournal
from credential_lifecycle import Contract
from provision import Request, digest
from credential_admin import CredentialAdmin
from credential_lifecycle import Lifecycle
from credential_lifecycle_test import Vault
from direct_delivery import DirectDelivery
from portal_grants import PortalGrants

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

class IntegratedTests(unittest.TestCase):
    def test_real_admin_journal_rotation_suspend_and_reauthorize(self):
        import time
        with tempfile.TemporaryDirectory() as root:
            d=Path(root);store={};j=CredentialJournal(d)
            delivery=DirectDelivery.__new__(DirectDelivery)
            def call(op,meta,**extra):
                lid=meta["lease_id"]
                if op=="deliver":
                    assert digest(extra["bearer"])==meta["token_hash"]
                    store[lid]=extra["bearer"];return delivery.receipt(meta)
                if op=="inspect":
                    assert lid in store;return delivery.receipt(meta)
                if op=="remove":
                    store.pop(lid,None);return {"state":"consumer_absent"}
                raise AssertionError(op)
            delivery._call=call
            grants=PortalGrants(d,"poc-kanban-mcp-001",lambda m: True,consumer="portal-direct",fixture_writes=True)
            contract=grants.contract(delivery,900)
            self.assertIn("move",grants._scope()["operations"])
            self.assertNotIn("create_draft",grants._scope()["operations"])
            with self.assertRaises(ValueError):
                PortalGrants(d,"wrong",lambda m:True,consumer="portal-direct")
            vault=Vault([]);life=Lifecycle(vault,"issuer","revoker",lambda m:"reader:"+m["lease_id"],lambda m:True,j)
            fp="d"*64;cid=contract.contract_id
            admin=CredentialAdmin(life,{cid:contract},{fp:{cid}},lambda _,m,r:m["lease_id"] in store,
                 projects={cid:"poc-kanban-mcp-001"},grant_readers={cid:grants.read_active})
            def ac(op,**args):return admin.execute(fp,{"operation":op,"contract":cid,**args})
            self.assertEqual(admin.read_grants(fp,{})["grants"],[])
            ac("register_consumer",project="poc-kanban-mcp-001");ac("authorize_consumer")
            old=ac("issue",operation_id="c"*32)
            m=DirectMaintenance(admin,fp,contract,d,"c"*32,now=lambda:old["expires_at"]-100000)
            self.assertEqual(m.tick(),"RENEWED")
            self.assertEqual(ac("status",lease_id=old["lease_id"])["phase"],"destroyed")
            new=m._read()["lease_id"];self.assertEqual(len(admin.read_grants(fp,{})["grants"]),1)
            ac("suspend_consumer")
            self.assertEqual(admin.read_grants(fp,{})["grants"],[])
            self.assertEqual(m.tick(),"INACTIVE")
            with self.assertRaises(ValueError):ac("authorize_consumer")
            ac("revoke",lease_id=new);ac("authorize_consumer")
            self.assertEqual(m.tick(),"STOPPED_REVOKED")
            self.assertEqual(store,{})
            self.assertEqual(admin.read_grants(fp,{})["grants"],[])

if __name__=="__main__":unittest.main()
