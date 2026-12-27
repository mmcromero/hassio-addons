import os,json,tempfile,unittest
from pathlib import Path
from urllib.parse import parse_qs
import httpx
from tailnet_oauth import OAuthProvider,CredentialFile,SCOPES,URL
from owner_operations import DecisionError
FIXTURE={'client_id':'synthetic-id','client_secret':'synthetic-secret-only-fixture-123','tailnet':'example.test'}
TOKEN='synthetic-access-token-only-fixture'
class OAuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/CredentialFile.name
        self.path.write_text(json.dumps(FIXTURE));self.path.chmod(0o600)
        self.creds=CredentialFile(self.tmp.name,os.geteuid());self.now=0;self.calls=[]
    def tearDown(self):self.creds.close();self.tmp.cleanup()
    def provider(self,reply=None):
        def request(r):
            self.calls.append(r)
            self.assertEqual(str(r.url),URL)
            body=parse_qs(r.content.decode())
            self.assertEqual(body['grant_type'],['client_credentials'])
            self.assertEqual(set(body['scope'][0].split()),SCOPES)
            return reply if reply is not None else httpx.Response(200,json={'access_token':TOKEN,'token_type':'Bearer','expires_in':3600,'scope':' '.join(SCOPES)})
        p=OAuthProvider(self.creds,transport=httpx.MockTransport(request),clock=lambda:self.now)
        self.addCleanup(p.close)
        return p
    def test_cache_rotation_and_refresh(self):
        p=self.provider();self.assertEqual(p(),TOKEN);self.assertEqual(p(),TOKEN);self.assertEqual(len(self.calls),1)
        self.now=3541;self.assertEqual(p(),TOKEN);self.assertEqual(len(self.calls),2)
        self.path.write_text(json.dumps({**FIXTURE,'client_secret':'replacement-synthetic-fixture-123'}));self.assertEqual(p(),TOKEN);self.assertEqual(len(self.calls),3)
        self.path.unlink()
        with self.assertRaises(DecisionError):p()
    def test_bad_scope_redirect_and_sanitized_error(self):
        for reply in (httpx.Response(302,headers={'location':'https://example.test'}),httpx.Response(403,text=FIXTURE['client_secret']),
                httpx.Response(200,json={'access_token':TOKEN,'token_type':'Bearer','expires_in':3600,'scope':'all'})):
            with self.assertRaisesRegex(DecisionError,'tailnet_oauth_unavailable'):self.provider(reply)()
    def test_implied_read_scopes_are_allowed_but_not_other_scopes(self):
        reply={'access_token':TOKEN,'token_type':'Bearer','expires_in':3600,'scope':' '.join(SCOPES|{'policy_file:read','devices:posture_attributes:read'})}
        self.assertEqual(self.provider(httpx.Response(200,json=reply))(),TOKEN)
        reply['scope']+=' devices:core'
        with self.assertRaises(DecisionError):self.provider(httpx.Response(200,json=reply))()
    def test_insecure_or_linked_credentials_denied(self):
        p=self.provider();self.path.chmod(0o644)
        with self.assertRaisesRegex(DecisionError,'tailnet_credential_unavailable'):p()
        other=self.path.with_name('other');self.path.rename(other);other.chmod(0o600);self.path.symlink_to(other)
        with self.assertRaises(DecisionError):p()
        self.path.unlink();os.link(other,self.path)
        with self.assertRaises(DecisionError):p()
        self.assertEqual(self.calls,[])

class ManagerTests(unittest.TestCase):
    def test_verify_before_save_and_unchanged_policy(self):
        from tailnet_oauth import CredentialManager
        calls=[]
        def auth(r):
            return httpx.Response(200,json={'access_token':TOKEN,'token_type':'Bearer','expires_in':3600,'scope':' '.join(SCOPES)})
        def api(r):
            calls.append((r.method,str(r.url)))
            self.assertEqual(r.headers['Authorization'],'Bearer '+TOKEN)
            return httpx.Response(200,headers={'etag':'"valid"','content-type':'application/hujson'},text='{"grants":[]}')
        with tempfile.TemporaryDirectory() as td:
            m=CredentialManager(td,os.geteuid(),oauth_transport=httpx.MockTransport(auth),api_transport=httpx.MockTransport(api))
            try:
                self.assertEqual(m.status()['status'],'unavailable')
                self.assertEqual(m.configure('a'*32,FIXTURE),{'status':'configured','read_verified':True})
                self.assertEqual(m.status()['status'],'configured')
                self.assertEqual(m.get()[1],'"valid"')
                self.assertTrue(all(method=='GET' for method,_ in calls))
                with self.assertRaises(DecisionError):m.configure('a'*32,{**FIXTURE,'tailnet':'different.test'})
                self.assertEqual(m.file.read()[0],FIXTURE)
            finally:m.close()
    def test_failed_validation_does_not_write(self):
        from tailnet_oauth import CredentialManager
        with tempfile.TemporaryDirectory() as td:
            m=CredentialManager(td,os.geteuid(),oauth_transport=httpx.MockTransport(lambda r:httpx.Response(403,text='secret fixture')))
            try:
                with self.assertRaisesRegex(DecisionError,'tailnet_credential_not_saved'):m.configure('a'*32,FIXTURE)
                self.assertFalse((Path(td)/CredentialFile.name).exists())
            finally:m.close()
