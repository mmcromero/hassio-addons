"""Synthetic owner-warning policy: exact linkage/grant only; stale, OOM and mismatches fail closed."""
import json, tempfile, unittest
from pathlib import Path
from shared_owner_warning_policy import SharedOwnerWarningPolicy
class PolicyTests(unittest.TestCase):
    def test_exact_scope_and_gate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);now=1801000000
            def save(p,data):
                p.write_bytes(data);p.chmod(0o600)
            save(root/'memory-incident.json',b'{}')
            def sample(*,state='SWAP_DETECTED',swap=4096,bao=0,age=0,oom=0):
                save(root/'memory-status.json',json.dumps({'state':state,'observed_at':now-age,'metrics':{'swap_bytes':swap,'bao_swap_bytes':bao,'events':{'oom':oom,'oom_kill':0}},'prevention':False,'swap_ever_observed':True,'incident_recorded':True}).encode())
            e={'name':'fixture','source':'a'*32,'provider':'cloudflare','scope':['workers:individual-editor'],'app':'consumer','fingerprint':'b'*64}
            rec={k:e[k] for k in ('name','source','provider','scope')}
            p=SharedOwnerWarningPolicy(root,[e],clock=lambda:now)
            sample()
            self.assertTrue(p.allows('link',rec))
            self.assertTrue(p.allows('grant',rec,'consumer','b'*64))
            for op in ('register','rotate','consume','revoke'):
                self.assertFalse(p.allows(op,rec,'consumer','b'*64))
            self.assertFalse(p.allows('grant',rec,'other','b'*64))
            self.assertFalse(p.allows('grant',rec,'consumer','c'*64))
            self.assertFalse(p.allows('link',{**rec,'source':'d'*32}))
            self.assertFalse(p.allows('link',{**rec,'provider':'github'}))
            self.assertFalse(p.allows('link',{**rec,'scope':['workers:admin']}))
            self.assertFalse(SharedOwnerWarningPolicy(root,[],clock=lambda:now).allows('link',rec))
            sample(state='NO_SWAP_OBSERVED',swap=0);self.assertFalse(p.allows('link',rec))
            for opts in [{'age':100},{'oom':1},{'state':'SWAP_DETECTED','swap':0},{'state':'UNKNOWN'}]:
                sample(**opts)
                with self.assertRaises(Exception):p.allows('link',rec)
            for entries in [[e,e],[{**e,'scope':['workers:admin','workers:admin']}],[{**e,'fingerprint':'x'}]]:
                with self.assertRaises(ValueError):SharedOwnerWarningPolicy(root,entries)
if __name__=='__main__':unittest.main()
