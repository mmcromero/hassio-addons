import base64, hashlib, tempfile, unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from contextlib import asynccontextmanager
import httpx
from mcp import types
from client_oauth import ClientOAuth,SCOPE,ACCESS_TTL,digest,new_token
from gateway import make_app,principal

ORIGIN="https://gateway.example.invalid"
CLIENT="https://chatgpt.com/oauth/client.json"
REDIRECT="https://chatgpt.com/connector_platform_oauth_redirect"

class Fake:
    def __init__(self):
        self.identities={i:{"sha256":digest(i+"-"+"x"*64)} for i in ("Dot","Claude")}
    async def invoke(self,*args):
        return types.CallToolResult(content=[types.TextContent(type="text",text=principal.get())])

class ClientOAuthTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def fixture(self):
        self.now=1000
        self.fake=Fake()
        self.pair=new_token()
        self.cfg={"origin":ORIGIN,"identity":"Dot","client_id":CLIENT,"pairing_sha256":digest(self.pair)}
        with tempfile.TemporaryDirectory() as temp:
            self.db=Path(temp)/"grants.sqlite3"
            self.oauth=ClientOAuth(self.cfg,self.fake.identities,self.db,lambda:self.now)
            app=make_app({"allowed_hosts":["gateway.example.invalid"]},self.fake,self.oauth)
            async with app.app.router.lifespan_context(app.app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=ORIGIN) as self.client:
                    yield
    def request(self):
        verifier=new_token()
        self.verifier=verifier
        self.auth={"client_id":CLIENT,"redirect_uri":REDIRECT,"resource":ORIGIN+"/mcp-universal",
                   "response_type":"code","code_challenge_method":"S256","state":"random-state",
                   "scope":SCOPE,"ui_locales":"en-US","code_challenge":base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")}
        return self.auth
    async def pair_start(self):
        response=await self.client.get("/mcp-universal-auth/authorize",params=self.request())
        self.assertEqual(response.status_code,302,response.text)
        req=parse_qs(urlsplit(response.headers["location"]).query)["request"][0]
        page=await self.client.get(response.headers["location"])
        self.assertEqual(page.status_code,200)
        self.assertEqual(page.headers["referrer-policy"],"strict-origin")
        self.assertIn('value="'+req+'"',page.text)
        return req
    async def confirm(self,req,pair=None,origin=ORIGIN):
        return await self.client.post("/mcp-universal-auth/consent",data={"request":req,"pair":pair or self.pair},headers={"Origin":origin})
    async def token(self,code,**overrides):
        p={"grant_type":"authorization_code","client_id":CLIENT,"resource":ORIGIN+"/mcp-universal",
           "redirect_uri":REDIRECT,"code":code,"code_verifier":self.verifier}
        p.update(overrides)
        return await self.client.post("/mcp-universal-auth/token",data=p)
    async def rpc(self,bearer=None):
        hdr={"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
        if bearer:hdr["Authorization"]="Bearer "+bearer
        return await self.client.post("/mcp",headers=hdr,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"memoria_ler_nota","arguments":{"path":"foo"}}})
    async def test_real_flow_refresh_and_legacy(self):
        async with self.fixture():
            unauth=await self.rpc()
            self.assertEqual(unauth.status_code,401)
            self.assertIn("resource_metadata",unauth.headers["www-authenticate"])
            md=(await self.client.get("/.well-known/oauth-protected-resource/mcp-universal")).json()
            self.assertEqual(md["resource"],ORIGIN+"/mcp-universal")
            self.assertEqual((await self.client.get("/.well-known/oauth-authorization-server/mcp-universal-auth")).json()["issuer"],md["authorization_servers"][0])
            req=await self.pair_start()
            self.assertEqual((await self.confirm(req,new_token())).status_code,400)
            self.assertEqual((await self.confirm(req,origin="https://evil.invalid")).status_code,400)
            self.assertEqual((await self.confirm(req,origin="null")).status_code,400)
            confirmed=await self.confirm(req,pair=" "+self.pair+" ")
            self.assertEqual(confirmed.status_code,302,confirmed.text)
            self.assertTrue(confirmed.headers["location"].startswith(REDIRECT+"?"))
            code=parse_qs(urlsplit(confirmed.headers["location"]).query)["code"][0]
            self.assertEqual((await self.confirm(req)).status_code,400)
            self.assertEqual((await self.token(code,code_verifier=new_token())).status_code,400)
            self.assertEqual((await self.token(code,resource="https://other.invalid")).status_code,400)
            self.assertEqual((await self.token(code,redirect_uri="https://other.invalid")).status_code,400)
            t=await self.token(code)
            self.assertEqual(t.status_code,200,t.text)
            grant=t.json()
            self.assertEqual((await self.token(code)).status_code,400)
            self.assertEqual((await self.rpc(grant["access_token"])).json()["result"]["content"][0]["text"],"Dot")
            self.assertEqual((await self.rpc("Claude-"+"x"*64)).json()["result"]["content"][0]["text"],"Claude")
            self.assertEqual((await self.rpc(self.pair)).status_code,401)
            self.now+=ACCESS_TTL
            self.assertEqual((await self.rpc(grant["access_token"])).status_code,401)
            self.oauth=ClientOAuth(self.cfg,self.fake.identities,self.db,lambda:self.now)
            p={"grant_type":"refresh_token","client_id":CLIENT,"resource":ORIGIN+"/mcp-universal","refresh_token":grant["refresh_token"]}
            renewed=await self.client.post("/mcp-universal-auth/token",data=p)
            self.assertEqual(renewed.status_code,200,renewed.text)
            self.assertEqual((await self.client.post("/mcp-universal-auth/token",data=p)).status_code,400)
            self.assertEqual(self.oauth.identify(renewed.json()["access_token"]),"Dot")
            await self.client.post("/mcp-universal-auth/revoke",data={"client_id":CLIENT,"token":renewed.json()["refresh_token"]})
            self.assertIsNone(self.oauth.identify(renewed.json()["access_token"]))
            req=await self.pair_start()
            self.assertEqual((await self.confirm(req)).status_code,400)
            self.assertNotIn(self.pair.encode(),self.db.read_bytes())
    async def test_redirect_resource_and_client_closed(self):
        async with self.fixture():
            for change in ({"redirect_uri":"https://evil.invalid"},{"resource":"https://other.invalid"},
                           {"client_id":"https://evil.invalid"},{"code_challenge_method":"plain"},{"scope":"admin"},{"ui_locales":"<script>"},{"unknown":"x"}):
                p=self.request();p.update(change)
                self.assertEqual((await self.client.get("/mcp-universal-auth/authorize",params=p)).status_code,400)
            self.assertEqual((await self.client.get("/mcp-universal-auth/consent?request="+new_token())).status_code,400)
            self.assertEqual((await self.client.get("/mcp-universal-auth/authorize",params=self.request(),headers={"Host":"evil.invalid"})).status_code,400)
            self.assertEqual((await self.client.get("/mcp-universal-auth/register")).status_code,404)
    async def test_no_owner_deadline_restart_and_identity_binding(self):
        async with self.fixture():
            req=await self.pair_start()
            self.now+=3*86400
            self.client.cookies.clear()
            # A browser can be closed and reopened and the same authorization
            # request can be opened even after the gateway process restarts.
            restarted=ClientOAuth(self.cfg,self.fake.identities,self.db,lambda:self.now)
            page=await self.client.get("/mcp-universal-auth/consent",params={"request":req})
            self.assertEqual(page.status_code,200)
            browser=self.client.cookies.get("__Host-universal-pairing")
            code=parse_qs(urlsplit(restarted.confirm(req,self.pair,browser)).query)["code"][0]
            token=(await self.token(code)).json()["access_token"]
            self.assertEqual(self.oauth.identify(token),"Dot")
            new={"Dot":{"sha256":digest("replacement")}}
            changed=ClientOAuth(self.cfg,new,self.db,lambda:self.now)
            self.assertIsNone(changed.identify(token))

    async def test_abandoned_callback_does_not_consume_pairing(self):
        async with self.fixture():
            req1=await self.pair_start()
            code1=parse_qs(urlsplit((await self.confirm(req1)).headers["location"]).query)["code"][0]
            self.now+=86400
            self.assertEqual((await self.token(code1)).status_code,400)
            req2=await self.pair_start()
            code2=parse_qs(urlsplit((await self.confirm(req2)).headers["location"]).query)["code"][0]
            self.assertEqual((await self.token(code2)).status_code,200)
            req3=await self.pair_start()
            self.assertEqual((await self.confirm(req3)).status_code,400)

    async def test_two_approved_requests_only_one_grant(self):
        async with self.fixture():
            req1=await self.pair_start()
            v1=self.verifier
            code1=parse_qs(urlsplit((await self.confirm(req1)).headers["location"]).query)["code"][0]
            req2=await self.pair_start()
            code2=parse_qs(urlsplit((await self.confirm(req2)).headers["location"]).query)["code"][0]
            self.assertEqual((await self.token(code2)).status_code,200)
            self.assertEqual((await self.token(code1,code_verifier=v1)).status_code,400)
