import tempfile,json,os,hashlib,unittest
from pathlib import Path
from direct_risk_gate import DirectRiskGate

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.admin=self.root/"admin";self.admin.mkdir(mode=0o700);self.now=1000
        self.status={"state":"NO_SWAP_OBSERVED","observed_at":1000,"metrics":{"swap_bytes":0,"bao_swap_bytes":0},
                     "incident_recorded":False,"swap_ever_observed":False,"prevention":False}
        self.gate=lambda:DirectRiskGate(self.root,self.admin,clock=lambda:self.now)
        self.save(self.root/"memory-status.json",self.status)
    def save(self,path,value):
        path.write_text(json.dumps(value));path.chmod(0o600)
    def approve(self):
        incident=self.root/"memory-incident.json";hold=self.admin/"risk-hold.json"
        self.save(self.admin/"risk-approval.json",{"approved":True,"review_ref":"a"*40,
          "incident_sha256":hashlib.sha256(incident.read_bytes()).hexdigest() if incident.exists() else "none",
          "hold_id":json.loads(hold.read_text())["id"] if hold.exists() else "none"})
    def test_no_approval_and_normal_status(self):
        self.assertFalse(self.gate().allowed());self.approve();self.assertTrue(self.gate().allowed())
    def test_stale_latches_after_recovery_and_restart(self):
        self.approve();self.assertTrue(self.gate().allowed());self.now=1400
        self.assertFalse(self.gate().allowed())
        self.status["observed_at"]=1400;self.save(self.root/"memory-status.json",self.status)
        self.assertFalse(self.gate().allowed());self.approve();self.assertTrue(self.gate().allowed())
    def test_startup_blocks_old_approval_until_fresh_sample(self):
        self.approve();self.assertTrue(self.gate().allowed())
        self.save(self.root/"memory-status.json",{**self.status,"state":"MONITOR_STARTING","metrics":None})
        self.assertFalse(self.gate().allowed())
        self.assertFalse((self.admin/"risk-hold.json").exists())
        self.save(self.root/"memory-status.json",self.status)
        self.assertTrue(self.gate().allowed())
    def test_incident_requires_explicit_review(self):
        self.approve()
        self.save(self.root/"memory-incident.json",{"state":"SWAP_DETECTED","observed_at":1000})
        self.status.update(incident_recorded=True,swap_ever_observed=True)
        self.save(self.root/"memory-status.json",self.status)
        self.assertFalse(self.gate().allowed());self.approve();self.assertTrue(self.gate().allowed())
        self.status.update(state="SWAP_DETECTED",metrics={"swap_bytes":4096,"bao_swap_bytes":4096})
        self.save(self.root/"memory-status.json",self.status)
        self.assertFalse(self.gate().allowed())
        self.approve();self.assertFalse(self.gate().allowed())
    def test_invalid_files_fail_closed(self):
        self.approve();(self.admin/"risk-approval.json").chmod(0o644)
        self.assertFalse(self.gate().allowed())
        (self.admin/"risk-approval.json").chmod(0o600);(self.root/"memory-status.json").unlink()
        self.assertFalse(self.gate().allowed())
    def test_only_revocation_remains_on_hold(self):
        from credential_admin import CredentialAdmin
        from credential_lifecycle import Contract
        from provision import Request
        from types import SimpleNamespace
        from unittest.mock import Mock
        contract=Contract(Request("portal-kanban-mcp","portal-direct","portal-governanca",900),None,None,"kanban-direct-21")
        life=Mock();life.journal.enrollment.return_value={"state":"active"};fp="b"*64;cid=contract.contract_id
        admin=CredentialAdmin(life,{cid:contract},{fp:{cid}},lambda *_:True,
             projects={cid:"poc-kanban-mcp-001"},grant_readers={cid:lambda:[{"test":"synthetic"}]},risk_gate=self.gate())
        self.assertEqual(admin.read_grants(fp,{}),{"version":1,"grants":[]})
        with self.assertRaises(ValueError):admin.execute(fp,{"operation":"issue","contract":cid,"operation_id":"c"*32})
        life.start.assert_not_called()
        life.journal.read.return_value=({"contract_hash":contract.binding(),"consumer":"portal-direct","expires_at":999999},"grant_published",{"credential_id":"x"})
        admin.execute(fp,{"operation":"revoke","contract":cid,"lease_id":"d"*32})
        life.revoke.assert_called_once()
        self.approve();self.assertEqual(len(admin.read_grants(fp,{})["grants"]),1)
if __name__=="__main__":unittest.main()
