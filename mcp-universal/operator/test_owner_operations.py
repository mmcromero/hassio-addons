import dataclasses,os,tempfile,unittest,threading
from pathlib import Path
from owner_operations import Binding,OwnerOperations,DecisionError,sha
from service_transfer import TransferProfile,TransferPlan,Challenge,Envelope,seal,open_envelope,binding_for,transfer,public
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

OWNER='a'*32
PROFILE=TransferProfile('artifact_read','source_host','artifact_service','b'*64,'ha_consumer','local_fixture_app','source_token')
PLAN=TransferPlan(PROFILE.revision,'c'*64,'initial')
FIXTURE=b'synthetic-fixture-value-only'

class Source:
    def __init__(self):self.calls=[];self.ready=True;self.corrupt=False;self.error=False;self.prior=None
    def check_profile(self,p):self.calls.append('check');return self.ready and p==PROFILE
    def seal(self,p,c):
        self.calls.append('seal')
        if self.error:raise RuntimeError(FIXTURE.decode())
        if self.prior:return self.prior
        e=seal(p,c,FIXTURE)
        return dataclasses.replace(e,ciphertext=e.ciphertext[:-1]+bytes([e.ciphertext[-1]^1])) if self.corrupt else e

class Recipient:
    def __init__(self):self.calls=[];self.state='c'*64;self.options={'other':'preserved'};self.ready=True;self.fail=False;self.verify_ok=True;self.race=False
    def check_profile(self,p):self.calls.append('check');return self.ready and p==PROFILE
    def revision(self,p,mode):self.calls.append('revision');return self.state
    def apply(self,p,expected,mode,secret):
        self.calls.append('apply')
        if self.race or expected!=self.state or self.fail:return False
        self.options[p.recipient_field]=secret;self.state='d'*64;return True
    def verify(self,p,secret):self.calls.append('verify');return self.verify_ok and self.options.get(p.recipient_field)==secret

class Decisions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.store=OwnerOperations(self.dir);self.closed=False
    def tearDown(self):
        if not self.closed:self.store.close()
        self.tmp.cleanup()
    def proposed(self,agent='Muse'):
        b=binding_for(agent,PROFILE,PLAN);rid,status=self.store.propose(b);self.assertEqual(status,'pending');return b,rid
    def approved(self,agent='Muse'):
        b,rid=self.proposed(agent);self.assertEqual(self.store.decide(rid,OWNER,'approve',b),'approved');return b,rid
    def test_identity_exact_revision_and_owner_decision(self):
        b,r=self.proposed();self.assertEqual(self.store.status('Dot',r),'unknown')
        self.assertEqual(self.store.status('Muse',r),'pending');self.assertEqual(self.store.propose(b),(r,'pending'))
        with self.assertRaises(DecisionError):self.store.claim(r,b)
        with self.assertRaises(DecisionError):self.store.decide(r,'not-owner','approve',b)
        with self.assertRaises(DecisionError):self.store.decide(r,OWNER,'approve',dataclasses.replace(b,plan_revision='d'*64))
        self.assertEqual(self.store.decide(r,OWNER,'approve',b),'approved')
        with self.assertRaises(DecisionError):self.store.claim(r,dataclasses.replace(b,agent='Dot'))
        e=self.store.claim(r,b);self.assertEqual(self.store.status('Muse',r),'consumed')
        with self.assertRaises(DecisionError):self.store.claim(r,b)
        self.assertEqual(self.store.finish(e,True),'verified');self.assertEqual(self.store.propose(b),(r,'verified'))
        with self.assertRaises(DecisionError):self.store.finish(e,True)
    def test_revoke_decline_and_race(self):
        b,r=self.approved();self.assertEqual(self.store.decide(r,OWNER,'revoke',b),'revoked')
        with self.assertRaises(DecisionError):self.store.claim(r,b)
        b,r=self.proposed('Claude');self.assertEqual(self.store.decide(r,OWNER,'decline',b),'declined')
        self.assertEqual(self.store.propose(b),(r,'declined'))
        b,r=self.approved('Antigravity');out=[]
        def run():
            try:out.append(self.store.claim(r,b))
            except DecisionError:out.append(None)
        ts=[threading.Thread(target=run) for _ in range(8)]
        for t in ts:t.start()
        for t in ts:t.join()
        self.assertEqual(sum(x is not None for x in out),1)
    def test_restart_recovery_and_exclusive_lease_no_replay(self):
        b,r=self.approved(); self.store.claim(r,b)
        with self.assertRaises(DecisionError):OwnerOperations(self.dir)
        self.store.close();self.store=OwnerOperations(self.dir)
        self.assertEqual(self.store.status('Muse',r),'uncertain');self.assertEqual(self.store.propose(b),(r,'uncertain'))
        with self.assertRaises(DecisionError):self.store.claim(r,b)
    def test_pending_and_approved_persist_without_expiry(self):
        b,r=self.proposed();c,q=self.approved('Claude');self.store.close();self.store=OwnerOperations(self.dir)
        self.assertEqual(self.store.status('Muse',r),'pending');self.assertEqual(self.store.status('Claude',q),'approved')
    def test_scope_persists_and_revision_never_widens(self):
        b,r=self.proposed()
        self.assertEqual(self.store.allow_scoped(r,b),'pending')
        sid=self.store.enable_scope(OWNER,b)
        self.assertEqual(self.store.allow_scoped(r,b),'approved')
        self.store.close();self.store=OwnerOperations(self.dir)
        new=dataclasses.replace(b,plan_revision='d'*64)
        q,_=self.store.propose(new)
        self.assertEqual(self.store.allow_scoped(q,new),'approved')
        changed=dataclasses.replace(b,profile_revision='f'*64)
        other,_=self.store.propose(changed)
        self.assertEqual(self.store.allow_scoped(other,changed),'pending')
        self.store.disable_scope(OWNER,sid)
        self.assertEqual(self.store.status('Muse',q),'revoked')
        with self.assertRaises(DecisionError):self.store.claim(q,new)
    def test_private_modes_and_symlink_rejected(self):
        self.store.close();self.closed=True
        path=self.dir/'owner-operations.sqlite3';path.chmod(0o644)
        with self.assertRaises(DecisionError):OwnerOperations(self.dir)
        path.unlink();path.symlink_to('/dev/null')
        with self.assertRaises(OSError):OwnerOperations(self.dir)
    def test_transfer_approved_same_for_all_agents_and_no_secret_in_receipt(self):
        for agent in ('Muse','Dot','Claude','Antigravity'):
            b,r=self.approved(agent);s=Source();d=Recipient()
            result=transfer(self.store,r,agent,PROFILE,PLAN,s,d)
            self.assertEqual(result,{'request_id':r,'status':'verified'})
            self.assertEqual(d.options,{'other':'preserved','source_token':FIXTURE})
            self.assertEqual(d.calls.count('apply'),1);self.assertEqual(s.calls.count('seal'),1)
            with self.assertRaises(DecisionError):transfer(self.store,r,agent,PROFILE,PLAN,s,d)
        self.assertNotIn(FIXTURE,(self.dir/'owner-operations.sqlite3').read_bytes())
    def test_transfer_no_peer_or_revision_or_owner_no_source_read(self):
        b,r=self.proposed();s=Source();d=Recipient()
        with self.assertRaises(DecisionError):transfer(self.store,r,'Muse',PROFILE,PLAN,s,d)
        self.assertEqual(s.calls,[]);self.store.decide(r,OWNER,'approve',b)
        with self.assertRaises(DecisionError):transfer(self.store,r,'Dot',PROFILE,PLAN,s,d)
        self.assertEqual(s.calls,[]);d.state='d'*64
        with self.assertRaises(DecisionError):transfer(self.store,r,'Muse',PROFILE,PLAN,s,d)
        self.assertNotIn('seal',s.calls); self.assertNotIn('apply',d.calls)
        s.ready=False;d.state='c'*64
        with self.assertRaises(DecisionError):transfer(self.store,r,'Muse',PROFILE,PLAN,s,d)
        self.assertNotIn('seal',s.calls)
    def test_corrupt_replay_and_errors_fail_closed_and_no_retry(self):
        for agent,case in [('Muse','corrupt'),('Dot','error'),('Claude','race'),('Antigravity','verify')]:
            b,r=self.approved(agent);s=Source();d=Recipient()
            if case=='verify':d.verify_ok=False
            elif case=='race':d.race=True
            else:setattr(s,case,True)
            result=transfer(self.store,r,agent,PROFILE,PLAN,s,d)
            self.assertEqual(result['status'],'uncertain');self.assertNotIn(FIXTURE.decode(),repr(result));self.assertEqual(s.calls.count('seal'),1)
            self.assertLessEqual(d.calls.count('apply'),1)
            if case in ('corrupt','error'):self.assertNotIn('apply',d.calls)
            with self.assertRaises(DecisionError):transfer(self.store,r,agent,PROFILE,PLAN,s,d)
    def test_envelope_context_bound_and_not_printed(self):
        private=X25519PrivateKey.generate();c=Challenge('1'*32,'2'*32,PROFILE.revision,PLAN.revision,public(private));e=seal(PROFILE,c,FIXTURE)
        self.assertEqual(open_envelope(private,c,e),FIXTURE);self.assertNotIn(FIXTURE,e.ciphertext);self.assertEqual(repr(e),'Envelope()')
        with self.assertRaises(DecisionError):open_envelope(private,dataclasses.replace(c,execution_id='3'*32),e)
        with self.assertRaises(DecisionError):open_envelope(X25519PrivateKey.generate(),c,e)
        with self.assertRaises(DecisionError):seal(PROFILE,c,b'with newline\n')
        with self.assertRaises(DecisionError):dataclasses.replace(PROFILE,recipient_app='local_mcp_universal')

if __name__=='__main__':unittest.main()
