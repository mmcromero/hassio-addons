"""Synthetic full monitor samples: owner warning isn't a per-credential ACL."""
import json,tempfile,unittest
from pathlib import Path
from shared_owner_warning_policy import SharedOwnerWarningPolicy
class PolicyTests(unittest.TestCase):
    def test_general_warning_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);now=1801000000
            def save(p,value):
                p.write_text(json.dumps(value));p.chmod(0o600)
            save(root/'memory-incident.json',{})
            raw={'state':'SWAP_DETECTED','observed_at':now,'metrics':{'swap_bytes':4096,'bao_swap_bytes':128,'events':{'high':4,'max':2,'oom':0,'oom_kill':0,'oom_group_kill':0},'psi_avg10':{'some':0.2,'full':0.0}},'prevention':False,'swap_ever_observed':True,'incident_recorded':True}
            save(root/'memory-status.json',raw)
            p=SharedOwnerWarningPolicy(root,clock=lambda:now)
            for name,app,source,scope in (('worker','publisher','a'*32,['workers:individual-editor']),('d1','publisher','b'*32,['d1:write']),('new-service','other','c'*32,['contents:read'])):
                rec={'name':name,'source':source,'provider':'cloudflare','scope':scope}
                self.assertTrue(p.allows('link',rec))
                self.assertTrue(p.allows('grant',rec,app,'d'*64))
                self.assertTrue(p.allows('register',{k:v for k,v in rec.items() if k!='source'}))
                self.assertFalse(p.allows('grant',rec,app,'invalid'))
                self.assertFalse(p.allows('register',rec))
                for op in ('rotate','consume','revoke'):self.assertFalse(p.allows(op,rec,app,'d'*64))
            rec={'name':'new-service','source':'c'*32,'provider':'cloudflare','scope':['d1:write']}
            self.assertTrue(SharedOwnerWarningPolicy(root,[{'stale':'legacy configuration ignored'}],clock=lambda:now).allows('link',rec))
            self.assertFalse(p.allows('link',{**rec,'source':'invalid'}))
            self.assertFalse(p.allows('link',{**rec,'scope':['d1:write','d1:write']}))
            for field in ('oom','oom_kill','oom_group_kill'):
                save(root/'memory-status.json',{**raw,'metrics':{**raw['metrics'],'events':{**raw['metrics']['events'],field:1}}})
                with self.assertRaises(ValueError):p.allows('grant',rec,'publisher','d'*64)
            for psi in ({'some':10,'full':0},{'some':0,'full':5},{'some':0},{'some':float('nan'),'full':0}):
                save(root/'memory-status.json',{**raw,'metrics':{**raw['metrics'],'psi_avg10':psi}})
                with self.assertRaises(ValueError):p.allows('link',rec)
            for bad in ({**raw,'observed_at':now-46},{**raw,'state':'PRESSURE_HIGH'},{**raw,'state':'MONITOR_UNAVAILABLE'},{**raw,'metrics':{**raw['metrics'],'swap_bytes':0,'bao_swap_bytes':0}}):
                save(root/'memory-status.json',bad)
                with self.assertRaises(ValueError):p.allows('link',rec)
            save(root/'memory-status.json',{**raw,'state':'NO_SWAP_OBSERVED','metrics':{**raw['metrics'],'swap_bytes':0,'bao_swap_bytes':0}})
            self.assertFalse(p.allows('link',rec))
    def test_owner_warning_does_not_replace_grant_acl(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        from shared_credentials import SharedCredentials
        from owner_admin_preflight import OwnerAdminPreflight
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);now=1801000000
            def save(p,value):
                p.write_text(json.dumps(value));p.chmod(0o600)
            save(root/'memory-incident.json',{})
            save(root/'memory-status.json',{'state':'SWAP_DETECTED','observed_at':now,'metrics':{'swap_bytes':4096,'bao_swap_bytes':0,'events':{'high':0,'max':0,'oom':0,'oom_kill':0},'psi_avg10':{'some':0,'full':0}},'prevention':False,'swap_ever_observed':True,'incident_recorded':True})
            profiles=Mock(directory=root);profiles.locked.side_effect=nullcontext
            strict=OwnerAdminPreflight(root,clock=lambda:now).shared_current_memory
            shared=SharedCredentials(profiles,None,memory_gate=strict)
            rec={'name':'new-d1','provider':'cloudflare','scope':['d1:write'],'source':'c'*32}
            shared._load=Mock(return_value=(root,rec,Mock()))
            shared._prepared=Mock(return_value=True);shared._version=Mock(return_value=1);shared._audit=Mock()
            with self.assertRaises(ValueError):shared.grant('new-d1','publisher','d'*64)
            shared.owner_warning_policy=SharedOwnerWarningPolicy(root,clock=lambda:now)
            self.assertEqual(shared.grant('new-d1','publisher','d'*64),{'name':'new-d1','app':'publisher','active':True})
            shared._audit.assert_any_call('memory_warning',name='new-d1',app='publisher',outcome='owner_approved_swap_grant')
            with self.assertRaises(ValueError):shared.grant('new-d1','publisher','e'*64)
            with self.assertRaises(ValueError):shared.grant('new-d1','other','d'*64)
            self.assertEqual(shared._read_grant(root,'grant-publisher')['fingerprint'],'d'*64)
            shared._prepared.return_value=False
            with self.assertRaises(ValueError):shared.grant('new-d1','other','e'*64)
            self.assertFalse((root/'grant-other.json').exists())
if __name__=='__main__':unittest.main()
