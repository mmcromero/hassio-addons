import httpx,unittest
from tailnet_api import TailnetAPI
from owner_operations import DecisionError
from test_tailnet_policy import POLICY,PROFILE,ETAG
from tailnet_policy import add_grant
TOKEN='synthetic-fixture-token-only'
class Tests(unittest.TestCase):
    def test_fixed_origin_hujson_validate_if_match_no_redirect(self):
        calls=[];plan=add_grant(POLICY,ETAG,PROFILE)
        def mock(req):
            calls.append(req);self.assertEqual(req.url.host,'api.tailscale.com');self.assertEqual(req.url.scheme,'https');self.assertEqual(req.headers['authorization'],'Bearer '+TOKEN)
            if req.method=='GET':return httpx.Response(200,headers={'Content-Type':'application/hujson','ETag':ETAG},content=POLICY.encode())
            if req.url.path.endswith('/validate'):
                self.assertEqual(req.headers['Content-Type'],'application/hujson');self.assertNotIn('If-Match',req.headers);self.assertEqual(req.content,plan.policy.encode());return httpx.Response(200,content=b'')
            self.assertEqual(req.headers['If-Match'],ETAG);self.assertEqual(req.content,plan.policy.encode());return httpx.Response(200,content=b'{}')
        a=TailnetAPI('example.invalid',lambda:TOKEN,transport=httpx.MockTransport(mock));self.addCleanup(a.close)
        self.assertEqual(a.get(),(POLICY,ETAG));self.assertTrue(a.validate(plan.policy));self.assertTrue(a.compare_and_set(plan.policy,ETAG));self.assertEqual([r.url.path for r in calls],['/api/v2/tailnet/example.invalid/acl','/api/v2/tailnet/example.invalid/acl/validate','/api/v2/tailnet/example.invalid/acl'])
    def test_200_error_body_validation_and_412_no_retry(self):
        calls=[]
        def mock(req):
            calls.append(req);return httpx.Response(200,content=b'{"message":"invalid"}') if req.url.path.endswith('/validate') else httpx.Response(412,content=b'no')
        a=TailnetAPI('example.invalid',lambda:TOKEN,transport=httpx.MockTransport(mock));self.addCleanup(a.close)
        self.assertFalse(a.validate(POLICY));self.assertFalse(a.compare_and_set(POLICY,ETAG));self.assertEqual(len(calls),2)
        with self.assertRaises(DecisionError):a.compare_and_set(POLICY,'*')
        self.assertEqual(len(calls),2)
    def test_redirect_and_bad_etag_fail_closed(self):
        calls=[]
        def mock(req):calls.append(req);return httpx.Response(307,headers={'Location':'https://unrelated.invalid/'})
        a=TailnetAPI('example.invalid',lambda:TOKEN,transport=httpx.MockTransport(mock));self.addCleanup(a.close)
        with self.assertRaises(DecisionError):a.get()
        self.assertEqual(len(calls),1);self.assertEqual(calls[0].url.host,'api.tailscale.com')
        b=TailnetAPI('example.invalid',lambda:TOKEN,transport=httpx.MockTransport(lambda r:httpx.Response(200,headers={'Content-Type':'application/hujson','ETag':'*'},content=POLICY.encode())));self.addCleanup(b.close)
        with self.assertRaises(DecisionError):b.get()
    def test_invalid_tenant_and_secret_exception_sanitized(self):
        for name in ('-','https://x','a/b','a?b',''):
            with self.assertRaises(DecisionError):TailnetAPI(name,lambda:TOKEN)
        a=TailnetAPI('example.invalid',lambda:(_ for _ in ()).throw(ValueError(TOKEN)),transport=httpx.MockTransport(lambda r:None));self.addCleanup(a.close)
        with self.assertRaises(DecisionError) as c:a.get()
        self.assertNotIn(TOKEN,str(c.exception))
if __name__=='__main__':unittest.main()
