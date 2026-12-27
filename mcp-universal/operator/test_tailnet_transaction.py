import tempfile,unittest
from pathlib import Path
from owner_operations import OwnerOperations,DecisionError
from tailnet_transaction import prepare,binding_for,execute
from test_tailnet_policy import API,PROFILE,POLICY
from tailnet_policy import decode
class TransactionTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.store=OwnerOperations(Path(self.tmp.name));self.api=API()
    def tearDown(self):self.store.close();self.tmp.cleanup()
    def request(self,agent,plan,prior=None,approve=True):
        b=binding_for(agent,plan,prior);rid,status=self.store.propose(b);self.assertEqual(status,'pending')
        if approve:self.store.decide(rid,'f'*32,'approve',b)
        return rid
    def test_same_route_for_all_agents_and_owned_revoke_after_restart(self):
        plan=prepare(PROFILE,self.api,'add');r=self.request('Muse',plan,approve=False);self.api.calls=[]
        with self.assertRaises(DecisionError):execute(self.store,r,'Muse',PROFILE,plan,self.api)
        self.assertEqual(self.api.calls,[])
        self.store.decide(r,'f'*32,'approve',binding_for('Muse',plan))
        with self.assertRaises(DecisionError):execute(self.store,r,'Dot',PROFILE,plan,self.api)
        self.assertEqual(self.api.calls,[])
        self.assertEqual(execute(self.store,r,'Muse',PROFILE,plan,self.api)['status'],'verified')
        self.assertEqual(self.store.verified_receipt(r),plan.receipt())
        self.store.close();self.store=OwnerOperations(Path(self.tmp.name))
        revoke=prepare(PROFILE,self.api,'remove',self.store,r);q=self.request('Claude',revoke,r)
        self.assertEqual(execute(self.store,q,'Claude',PROFILE,revoke,self.api,r)['status'],'verified')
        self.assertEqual(decode(self.api.raw)[0],decode(POLICY)[0])
        with self.assertRaises(DecisionError):execute(self.store,q,'Claude',PROFILE,revoke,self.api,r)
    def test_etag_conflict_no_replay(self):
        plan=prepare(PROFILE,self.api,'add');r=self.request('Dot',plan);self.api.etag='"rev-2"';self.api.calls=[]
        self.assertEqual(execute(self.store,r,'Dot',PROFILE,plan,self.api)['status'],'uncertain')
        self.assertEqual(self.api.calls,['get']);self.assertEqual(self.api.raw,POLICY)
        with self.assertRaises(DecisionError):execute(self.store,r,'Dot',PROFILE,plan,self.api)
        with self.assertRaises(DecisionError):self.store.verified_receipt(r)
    def test_existing_rule_cannot_be_claimed_as_owned(self):
        plan=prepare(PROFILE,self.api,'add');self.api.raw=plan.policy;self.api.etag='"rev-2"'
        plan=prepare(PROFILE,self.api,'add');self.assertFalse(plan.changed);r=self.request('Antigravity',plan)
        self.assertEqual(execute(self.store,r,'Antigravity',PROFILE,plan,self.api)['outcome'],'already_present')
        with self.assertRaises(DecisionError):prepare(PROFILE,self.api,'remove',self.store,r)
if __name__=='__main__':unittest.main()
