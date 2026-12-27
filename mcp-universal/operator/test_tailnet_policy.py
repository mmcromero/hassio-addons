import dataclasses,json,unittest
from tailnet_policy import Profile,PolicyError,add_grant,apply_plan,decode,remove_grant

# RFC6598 examples only; these are not live nodes or real credentials.
PROFILE=Profile('artifact_reader','100.64.0.11','100.64.0.12',10001,'example.invalid/cap/artifacts','[{"action":["list","read"],"resources":["artifacts"]}]',False)
POLICY='''{
  // keep this comment intact
  "grants": [
    {"src":["tag:already"],"dst":["tag:other"],"ip":["tcp:443"]}, // unrelated rule
  ],
  "ssh": [{"action":"check","src":["autogroup:member"],"dst":["autogroup:self"],"users":["autogroup:nonroot"]}],
  "tests": [{"src":"100.64.0.11","deny":["100.64.0.12:22"]}],
  "hosts":{"weird":"// literal comment /* inside a string */"},
}'''
ETAG='"rev-1"'

class API:
    def __init__(self,raw=POLICY,etag=ETAG):self.raw=raw;self.etag=etag;self.calls=[];self.valid=True;self.accept=True;self.race=False;self.readback_wrong=False
    def get(self):self.calls.append('get');return self.raw,self.etag
    def validate(self,raw):self.calls.append('validate');return self.valid
    def compare_and_set(self,raw,etag):
        self.calls.append('cas')
        if self.race or etag!=self.etag or not self.accept:return False
        if not self.readback_wrong:self.raw=raw;self.etag='"rev-2"'
        return True

class Tests(unittest.TestCase):
    def test_append_preserves_every_unrelated_byte_and_field(self):
        p=add_grant(POLICY,ETAG,PROFILE)
        original,updated=decode(POLICY)[0],decode(p.policy)[0]
        self.assertEqual(updated,{**original,'grants':original['grants']+[PROFILE.rule()]})
        a,b=p.policy.split('\n    {"src":["100.64.0.11"]',1)
        self.assertTrue(POLICY.startswith(a));self.assertNotIn('policy',p.receipt());self.assertNotIn('keep this comment',repr(p))
        self.assertIn('unrelated rule',p.policy);self.assertIn('keep this comment intact',p.policy)
    def test_empty_grants_and_no_trailing_comma(self):
        for source in ('{"grants":[]}', '{"grants":[{"src":["x"],"dst":["y"],"ip":["tcp:443"]}]}','{"grants":[ /* empty */ ]}'):
            old=decode(source)[0];p=add_grant(source,ETAG,PROFILE);self.assertEqual(decode(p.policy)[0],{'grants':old['grants']+[PROFILE.rule()]})
    def test_legacy_explicit_acl_and_implicit_default(self):
        for raw in ('{"acls":[],}', '{"acls":[]}'):
            self.assertEqual(decode(add_grant(raw,ETAG,PROFILE).policy)[0],{'acls':[],'grants':[PROFILE.rule()]})
        with self.assertRaises(PolicyError):add_grant('{"hosts":{}}',ETAG,PROFILE)
    def test_bad_inputs(self):
        for raw in ('{"grants":[],"grants":[]}', '{"grants":[{"src":1,"src":2}]}','{"grants":[]/*','{"grants":{}}','{"grants":[]}{}','{"grants":[NaN]}','{"grants":[1]}'):
            with self.subTest(raw=raw),self.assertRaises(PolicyError):add_grant(raw,ETAG,PROFILE)
        for etag in ('', '*','ts-default','W/"rev-1"','"a\r\nInjected: x"'):
            with self.assertRaises(PolicyError):add_grant(POLICY,etag,PROFILE)
    def test_exact_network_capability_no_broad_selector(self):
        p=dataclasses.replace(PROFILE,allow_network=True); self.assertEqual(p.rule()['ip'],['tcp:10001'])
        for kw in ({'source':'*'},{'destination':'tag:server'},{'source':'100.64.0.0/10'},{'source':'8.8.8.8'},{'source':'100.64.0.12'},{'port':22},{'port':True},{'capability':'tailscale.com/cap/ssh'},{'parameters_json':'[{"token":"secret"}]'},{'parameters_json':'[{"action":["*"]}]'}, {'parameters_json':'[{"action":["read"],"action":["write"]}]'}, {'allow_network':1}):
            with self.subTest(kw=kw),self.assertRaises(PolicyError):dataclasses.replace(PROFILE,**kw).rule()
    def test_idempotency_and_validate_then_compare_and_set(self):
        plan=add_grant(POLICY,ETAG,PROFILE); api=API()
        self.assertEqual(apply_plan(plan,plan.receipt(),PROFILE,api),'verified'); self.assertEqual(api.calls,['get','validate','cas','get'])
        p2=add_grant(api.raw,api.etag,PROFILE);self.assertFalse(p2.changed);api.calls=[]
        self.assertEqual(apply_plan(p2,p2.receipt(),PROFILE,api),'already_present');self.assertEqual(api.calls,['get'])
    def test_stale_revision_or_profile_or_receipt_never_writes(self):
        plan=add_grant(POLICY,ETAG,PROFILE)
        for api,receipt,profile in ((API(etag='"rev-2"'),plan.receipt(),PROFILE),(API(raw=POLICY+'\n'),plan.receipt(),PROFILE),(API(),{**plan.receipt(),'etag':'"rev-2"'},PROFILE),(API(),plan.receipt(),dataclasses.replace(PROFILE,port=10002))):
            with self.assertRaises(PolicyError):apply_plan(plan,receipt,profile,api)
            self.assertNotIn('cas',api.calls)
    def test_native_rejection_and_uncertain_response_do_not_retry(self):
        p=add_grant(POLICY,ETAG,PROFILE)
        for mode,expected in (('valid',['get','validate']),('accept',['get','validate','cas']),('race',['get','validate','cas']),('readback_wrong',['get','validate','cas','get'])):
            api=API();setattr(api,mode,not getattr(api,mode))
            with self.assertRaises(PolicyError):apply_plan(p,p.receipt(),PROFILE,api)
            self.assertEqual(api.calls,expected)
    def test_revoke_only_owned_exact_row(self):
        a=add_grant(POLICY,ETAG,PROFILE);api=API();self.assertEqual(apply_plan(a,a.receipt(),PROFILE,api),'verified')
        r=remove_grant(api.raw,api.etag,PROFILE,a.receipt());self.assertEqual(r.operation,'remove');self.assertEqual(decode(r.policy)[0],decode(POLICY)[0]);self.assertIn('keep this comment intact',r.policy)
        self.assertEqual(apply_plan(r,r.receipt(),PROFILE,api,prior_receipt=a.receipt()),'verified')
        self.assertEqual(decode(api.raw)[0],decode(POLICY)[0]); self.assertFalse(remove_grant(api.raw,api.etag,PROFILE,a.receipt()).changed)
        for receipt in (None,{}, {**a.receipt(),'changed':False}, {**a.receipt(),'profile':'other'}):
            with self.assertRaises(PolicyError):remove_grant(a.policy,'"rev-2"',PROFILE,receipt)
        duplicate=json.dumps({'grants':[PROFILE.rule(),PROFILE.rule()]})
        with self.assertRaises(PolicyError):remove_grant(duplicate,ETAG,PROFILE,a.receipt())
    def test_revoke_first_and_only_rule_keeps_other_rule(self):
        a=add_grant(POLICY,ETAG,PROFILE)
        for grants in ([PROFILE.rule()], [PROFILE.rule(),{'src':['existing'],'dst':['other'],'ip':['tcp:443']}], [{'src':['existing'],'dst':['other'],'ip':['tcp:443']},PROFILE.rule()]):
            raw=json.dumps({'grants':grants});r=remove_grant(raw,ETAG,PROFILE,a.receipt())
            self.assertEqual(decode(r.policy)[0],{'grants':[g for g in grants if g!=PROFILE.rule()]})

    def test_modified_plan_cannot_apply(self):
        p=add_grant(POLICY,ETAG,PROFILE);bad=dataclasses.replace(p,policy='{"grants":[]}');api=API()
        with self.assertRaises(PolicyError):apply_plan(bad,bad.receipt(),PROFILE,api)
        self.assertNotIn('cas',api.calls)

if __name__=='__main__':unittest.main()
