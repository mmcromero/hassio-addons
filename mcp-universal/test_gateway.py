import base64, asyncio, hashlib, unittest, tempfile, json
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch
import httpx
from mcp import types
from gateway import make_app, Broker

TOKEN="synthetic-claude-"+("x"*40)
DIGEST=hashlib.sha256(TOKEN.encode()).hexdigest()
class Fake:
    identities={"Claude":{"sha256":DIGEST}}
    def __init__(self): self.calls=[]
    async def invoke(self,service,tool,args):
        from gateway import principal
        assert principal.get()=="Claude"
        self.calls.append((service,tool,args))
        return types.CallToolResult(content=[types.TextContent(type="text",text="fixture-ok")])
    async def request(self, service):
        assert service=="editorial"
        return {"consultar_conexao":types.Tool(name="consultar_conexao",description="Consultar conexão da central editorial",inputSchema={"type":"object","properties":{}})}

class GatewayTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def fixture(self):
        self.fake=Fake()
        self.app=make_app({"allowed_hosts":["testserver"]},broker=self.fake)
        self.life=self.app.app.router.lifespan_context(self.app.app)
        async with self.life:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url="http://testserver") as self.client:
                self.headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                yield
    async def rpc(self, method, params={}, headers=None):
        r=await self.client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":method,"params":params},headers=self.headers if headers is None else headers)
        return r
    async def test_auth(self):
        async with self.fixture():
            self.assertEqual((await self.rpc("tools/list",headers={})).status_code,401)
            self.assertEqual((await self.rpc("tools/list",headers={**self.headers,"Authorization":"Bearer "+"x"*64})).status_code,401)
            self.assertEqual((await self.client.get("/other",headers=self.headers)).status_code,404)
    async def test_discovery_and_call(self):
        async with self.fixture():
            r=await self.rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"fixture","version":"1"}})
            self.assertEqual(r.status_code,200,r.text)
            r=await self.rpc("tools/list")
            self.assertEqual(r.status_code,200,r.text)
            names={x["name"] for x in r.json()["result"]["tools"]}
            self.assertEqual(names,{"memoria_listar_notas","memoria_buscar_notas","memoria_ler_nota","memoria_criar_nota","localizar_ferramentas","executar_ferramenta","preparar_concessao"})
            r=await self.rpc("tools/call",{"name":"memoria_ler_nota","arguments":{"path":"40-Agentes/Dot/AGENTS.md"}})
            self.assertEqual(r.json()["result"]["content"][0]["text"],"fixture-ok",r.text)
            self.assertEqual(self.fake.calls[-1][0:2],("memoria","ler_nota"))
            r=await self.rpc("tools/call",{"name":"localizar_ferramentas","arguments":{"query":"editorial"}})
            self.assertIn("editorial.consultar_conexao",r.text)
            r=await self.rpc("tools/call",{"name":"executar_ferramenta","arguments":{"name":"editorial.consultar_conexao","arguments":{}}})
            self.assertEqual(r.json()["result"]["content"][0]["text"],"fixture-ok")
            self.assertEqual(self.fake.calls[-1][0:2],("editorial","consultar_conexao"))
            r=await self.rpc("tools/call",{"name":"executar_ferramenta","arguments":{"name":"editorial.publicar","arguments":{}}})
            self.assertTrue(r.json()["result"]["isError"])
            self.assertEqual(len(self.fake.calls),2)
    async def test_compact_catalog_pagination_and_exact_lookup(self):
        from unittest.mock import AsyncMock
        async with self.fixture():
            tools={name:types.Tool(name=name,description=("descrição "+name+" ") * 100,
                      inputSchema={"type":"object","properties":{"arg":{"type":"string"}}})
                   for name in ("consultar_conexao","consultar_envio","listar_contas")}
            async def discover(args):
                r=await self.rpc("tools/call",{"name":"localizar_ferramentas","arguments":args})
                self.assertEqual(r.status_code,200)
                result=r.json()["result"]
                return result.get("structuredContent") or json.loads(result["content"][0]["text"])
            with patch.object(self.fake,"request",AsyncMock(return_value=tools)):
                first=await discover({"query":"editorial","limit":2,"detail":"names"})
                self.assertEqual(first["total"],3)
                self.assertEqual(len(first["tools"]),2)
                self.assertTrue(all(set(x)=={"name"} for x in first["tools"]))
                tail=await discover({"query":"editorial","limit":2,"detail":"names","after":first["next_after"]})
                self.assertEqual(tail["tools"],[{"name":"editorial.listar_contas"}])
                self.assertIsNone(tail["next_after"])
                summary=await discover({"query":"editorial","detail":"summary","limit":50})
                self.assertTrue(all(set(x)=={"name","description"} and len(x["description"])<=240 for x in summary["tools"]))
                exact=await discover({"query":"editorial.consultar_envio","detail":"schema"})
                self.assertEqual([x["name"] for x in exact["tools"]],["editorial.consultar_envio"])
                self.assertIn("inputSchema",exact["tools"][0])
                self.assertIn("error",await discover({"query":"editorial","limit":9}))
                self.assertIn("error",await discover({"query":"editorial","detail":"names","after":"editorial.removido"}))
                self.assertLess(len(json.dumps(first)),len(json.dumps(exact)))
                filtered=await discover({"query":"editorial conexao","detail":"names"})
                self.assertEqual(filtered["tools"],[{"name":"editorial.consultar_conexao"}])
                self.assertEqual((await discover({"query":"editorial nonexistent","detail":"names"}))["total"],0)
                self.assertIn("error",await discover({"query":"editorial","detail":"summary","after":first["next_after"]}))
                # Older clients may expose only query and limit. This syntax
                # reuses the exact projection, cursor and authentication.
                compat=await discover({"query":"editorial @names","limit":2})
                self.assertEqual(compat,first)
                compat_tail=await discover({"query":"editorial @names @after="+compat["next_after"],"limit":2})
                self.assertEqual(compat_tail,tail)
                self.assertEqual(await discover({"query":"editorial @summary","limit":50}),summary)
                self.assertIn("error",await discover({"query":"editorial @names","detail":"summary"}))
                self.assertIn("error",await discover({"query":"editorial @names @after="+("0"*64)+":editorial.consultar_envio"}))
                self.assertIn("error",await discover({"query":"editorial @names @after="+compat["next_after"],"fresh":True}))
                # A catalog mutation before the old cursor must not be silently skipped.
                tools["enviar_para_revisao"]=types.Tool(name="enviar_para_revisao",description="Enviar",inputSchema={"type":"object"})
                self.assertIn("error",await discover({"query":"editorial","detail":"names","after":first["next_after"]}))
                renewed=await discover({"query":"editorial","detail":"names","limit":50})
                self.assertEqual(renewed["total"],4)

    async def test_editorial_parity_allowlist(self):
        from gateway import EDITORIAL, principal
        expected={"consultar_conexao","consultar_envio","enviar_para_revisao","validar_arquivo_temporario","enviar_arquivo_temporario_para_revisao","listar_contas","validar_arquivo_drive","enviar_arquivo_drive_para_revisao"}
        self.assertEqual(EDITORIAL,expected)
        self.assertNotIn("publicar", EDITORIAL)

    async def test_per_identity_allowlist(self):
        from gateway import principal
        cfg={"identities":{"Claude":{"sha256":DIGEST,"routes":{"memoria":{"url":"https://example.invalid/mcp","tools":["ler_nota"],"header":"Authorization","credential_file":"/private/key"}}}}}
        b=Broker(cfg)
        tok=principal.set("Claude")
        try:
            self.assertEqual(b.route("memoria","ler_nota")["tools"],["ler_nota"])
            with self.assertRaises(PermissionError): b.route("memoria","criar_nota")
            with self.assertRaises(PermissionError): b.route("editorial","consultar_conexao")
        finally: principal.reset(tok)


class RealProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_upstream_servers(self):
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.responses import JSONResponse
        import gateway
        def upstream(name,expected_header,expected_value):
            server=FastMCP(name,stateless_http=True,json_response=True,
                  transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=[name+".invalid"],allowed_origins=[]))
            if name=="memoria":
                @server.tool()
                def ler_nota(path:str)->str:
                    return "note:"+path
            else:
                @server.tool()
                def consultar_conexao()->dict:
                    """Consulta conexão editorial."""
                    return {"ok":True}
            app=server.streamable_http_app()
            async def wrapped(scope,receive,send):
                if scope["type"]=="http" and (expected_header.encode(),expected_value.encode()) not in scope["headers"]:
                    return await JSONResponse({"error":"unauthorized"},status_code=401)(scope,receive,send)
                return await app(scope,receive,send)
            return app,wrapped
        key="fixture-secret-"+("a"*40)
        real_client=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"secret";f.write_text(key)
            m,ma=upstream("memoria","authorization","Bearer "+key)
            e,ea=upstream("editorial","x-editorial-key",key)
            def client_factory(**kw):
                header=kw["headers"]; a=ma if "Authorization" in header else ea
                return real_client(transport=httpx.ASGITransport(app=a),**kw)
            cfg={"allowed_hosts":["testserver"],"identities":{"Claude":{"sha256":DIGEST,"routes":{
                "memoria":{"url":"https://memoria.invalid/mcp","tools":["ler_nota"],"header":"Authorization","credential_file":str(f)},
                "editorial":{"url":"https://editorial.invalid/mcp","tools":["consultar_conexao"],"header":"X-Editorial-Key","credential_file":str(f)}}}}}
            app=make_app(cfg)
            async with AsyncExitStack() as stack:
                for a in (m,e,app.app):
                    await stack.enter_async_context(a.router.lifespan_context(a))
                c=await stack.enter_async_context(real_client(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
                h={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                async def call(name,args):
                    r=await c.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
                    return r.json()["result"]
                with patch.object(gateway.httpx,"AsyncClient",side_effect=client_factory):
                    a=await call("memoria_ler_nota",{"path":"40-Agentes/Dot/AGENTS.md"})
                    self.assertFalse(a.get("isError"),a); self.assertIn("note:",str(a))
                    a=await call("localizar_ferramentas",{"query":"editorial"})
                    self.assertIn("editorial.consultar_conexao",str(a))
                    a=await call("executar_ferramenta",{"name":"editorial.consultar_conexao","arguments":{}})
                    self.assertFalse(a.get("isError"),a); self.assertIn("ok",str(a))
                    a=await call("executar_ferramenta",{"name":"editorial.enviar_para_revisao","arguments":{}})
                    self.assertTrue(a.get("isError"))




class ForjaOAuthTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from gateway import ForjaOAuth
        self.config={"issuer":"https://forja.invalid:10000/oci-auth",
                     "resource":"https://forja.invalid:10000/mcp",
                     "client_id":"fabrica-mcp-universal",
                     "redirect_uri":"https://gateway.invalid/mcp-universal/forja-oauth/callback"}
        self.oauth=ForjaOAuth(self.config)
        self.route={"url":self.config["resource"],"header":"Authorization","oauth":True,
                    "tools":["forja_trivy_snapshot_list","forja_trivy_snapshot_refresh"]}
        self.identities={"Dot":{"sha256":DIGEST,"routes":{"forja":self.route}},
                         "Claude":{"sha256":"b"*64,"routes":{}}}

    async def test_private_transport_preserves_tls_and_host(self):
        import gateway
        calls=[]
        async def inspect(req):
            calls.append(req)
            self.assertEqual(req.url.host,"100.64.42.1")
            self.assertEqual(req.headers["host"],"forja.invalid:10000")
            self.assertEqual(req.extensions["sni_hostname"],"forja.invalid")
            return httpx.Response(200,json={"ok":True})
        transport=gateway.PrivateForjaTransport(self.config["resource"],"100.64.42.1",httpx.MockTransport(inspect))
        async with httpx.AsyncClient(transport=transport) as c:
            self.assertEqual((await c.get(self.config["issuer"]+"/token")).status_code,200)
            with self.assertRaises(ValueError): await c.get("https://other.invalid:10000/token")
            with self.assertRaises(ValueError): await c.get(self.config["resource"], headers={"Host":"other.invalid"})
        self.assertEqual(len(calls),1)
        with self.assertRaises(ValueError):
            gateway.PrivateForjaTransport(self.config["resource"],"192.0.2.1")

    async def test_pkce_callback_and_identity_isolation(self):
        from urllib.parse import parse_qs, urlsplit
        import base64, gateway
        auth=parse_qs(urlsplit(self.oauth.begin("Dot")).query)
        state=auth["state"][0]
        token="z"*43
        calls=[]
        def handler(req):
            calls.append(req)
            values=parse_qs(req.content.decode())
            challenge=base64.urlsafe_b64encode(hashlib.sha256(values["code_verifier"][0].encode()).digest()).decode().rstrip("=")
            self.assertEqual(challenge,auth["code_challenge"][0])
            self.assertEqual(values["resource"],[self.config["resource"]])
            self.assertEqual(str(req.url),self.config["issuer"]+"/token")
            return httpx.Response(200,json={"access_token":token,"token_type":"Bearer","expires_in":7200})
        real=httpx.AsyncClient
        with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw: real(transport=httpx.MockTransport(handler),**kw)):
            with self.assertRaises(gateway.ForjaCallbackError) as err:
                await self.oauth.complete({"code":["c"*43],"state":["a"*43]},self.identities)
            self.assertEqual(err.exception.reason,"state_unavailable")
            self.assertEqual(calls,[])
            await self.oauth.complete({"code":["c"*43],"state":[state]},self.identities)
            self.assertEqual(self.oauth.credential("Dot"),token)
            with self.assertRaises(PermissionError): self.oauth.credential("Claude")
            with self.assertRaises(gateway.ForjaCallbackError) as err:
                await self.oauth.complete({"code":["c"*43],"state":[state]},self.identities)
            self.assertEqual(err.exception.reason,"state_unavailable")
            self.assertEqual(len(calls),1)

    async def test_four_identity_grants_and_callback_failures(self):
        from gateway import ForjaOAuth, ForjaCallbackError
        from urllib.parse import parse_qs, urlsplit
        from unittest.mock import AsyncMock
        identities={n:{"sha256":hashlib.sha256(n.encode()).hexdigest(),"routes":{"forja":self.route}}
                    for n in ("Dot","Muse","Claude","Antigravity")}
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d); directory.chmod(0o700)
            a=ForjaOAuth(self.config,identities=identities,state_dir=directory)
            try:
                states={n:parse_qs(urlsplit(a.begin(n)).query)["state"][0] for n in identities}
                pair=dict(access_token="a"*43,refresh_token="b"*43,expires_in=7200,
                          refresh_token_expires_in=10000,scope="oci:security",token_type="Bearer")
                a._token_request=AsyncMock(return_value=pair)
                await a.complete({"code":["c"*43],"state":[states["Dot"]]},identities)
                a._token_request.return_value=pair|{"access_token":"m"*43,"refresh_token":"n"*43}
                await a.complete({"code":["d"*43],"state":[states["Muse"]]},identities)
                self.assertEqual(a.credential("Dot"),"a"*43)
                self.assertEqual(a.credential("Muse"),"m"*43)
                self.assertNotIn("Claude",a.tokens);self.assertNotIn("Antigravity",a.tokens)
                a._token_request.side_effect=httpx.ReadTimeout("sensitive provider detail")
                with self.assertRaises(ForjaCallbackError) as err:
                    await a.complete({"code":["e"*43],"state":[states["Claude"]]},identities)
                self.assertEqual(err.exception.reason,"upstream_timeout")
                self.assertNotIn("sensitive",str(err.exception))
                with self.assertRaises(ForjaCallbackError) as replay:
                    await a.complete({"code":["e"*43],"state":[states["Claude"]]},identities)
                self.assertEqual(replay.exception.reason,"state_unavailable")
                req=httpx.Request("POST","https://forja.invalid/token")
                a._token_request.side_effect=httpx.HTTPStatusError("private response",request=req,response=httpx.Response(400,request=req))
                with self.assertRaises(ForjaCallbackError) as err:
                    await a.complete({"code":["f"*43],"state":[states["Antigravity"]]},identities)
                self.assertEqual(err.exception.reason,"upstream_denied")
                # Preserve both existing grants after an injected durable-save failure.
                a._token_request.side_effect=None
                a._token_request.return_value=pair|{"access_token":"x"*43}
                new=parse_qs(urlsplit(a.begin("Muse")).query)["state"][0]
                with patch.object(a,"_save",side_effect=OSError("private filesystem detail")):
                    with self.assertRaises(ForjaCallbackError) as err:
                        await a.complete({"code":["w"*43],"state":[new]},identities)
                self.assertEqual(err.exception.reason,"grant_storage_failed")
                self.assertEqual(a.credential("Muse"),"m"*43)
                self.assertEqual(a.credential("Dot"),"a"*43)
            finally:a.close()
            a=ForjaOAuth(self.config,identities=identities,state_dir=directory)
            try:
                self.assertEqual(a.credential("Muse"),"m"*43)
                self.assertEqual(a.credential("Dot"),"a"*43)
                self.assertEqual(set(a.tokens),{"Dot","Muse"})
            finally:a.close()

    async def test_callback_log_is_sanitized_and_http_response_uniform(self):
        from gateway import CALLBACK
        from urllib.parse import parse_qs, urlsplit
        from unittest.mock import AsyncMock
        cfg={"allowed_hosts":["testserver"],"identities":self.identities,"forja_oauth":self.config}
        app=make_app(cfg)
        app.oauth._token_request=AsyncMock(side_effect=httpx.ReadTimeout("SECRET_UPSTREAM_BODY"))
        secret_state=parse_qs(urlsplit(app.oauth.begin(__import__("gateway").FORJA_OWNER_GRANT)).query)["state"][0]
        code="s"*43
        async with app.app.router.lifespan_context(app.app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://testserver") as c:
                with self.assertLogs("gateway.forja",level="WARNING") as log:
                    first=await c.get(CALLBACK,headers={"Host":"gateway.invalid"},params={"code":code,"state":secret_state})
                    second=await c.get(CALLBACK,headers={"Host":"gateway.invalid"},params={"code":code,"state":secret_state})
                self.assertEqual(first.status_code,400)
                self.assertEqual(first.json(),second.json())
                self.assertEqual(first.headers["cache-control"],"no-store")
                self.assertIn("FORJA_OAUTH_CALLBACK=FAILED:upstream_timeout",log.output[0])
                self.assertIn("FORJA_OAUTH_CALLBACK=FAILED:state_unavailable",log.output[1])
                for value in (secret_state,code,"SECRET_UPSTREAM_BODY"):
                    self.assertNotIn(value,str(log.output)+first.text+second.text)
                app.oauth._token_request.assert_awaited_once()

    async def test_token_exchange_uses_issuer_aligned_timeout_without_retry(self):
        import gateway
        calls=[]
        real=httpx.AsyncClient
        def handler(req):
            calls.append(req.extensions["timeout"])
            return httpx.Response(400,request=req,json={"error":"invalid_grant"})
        with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw)):
            for grant_type in ("authorization_code","refresh_token"):
                with self.assertRaises(httpx.HTTPStatusError):
                    await self.oauth._token_request({"grant_type":grant_type})
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[0]["read"],125.0)
        self.assertEqual(calls[1]["read"],125.0)

    async def test_closed_routes_and_no_static_forja_key(self):
        from gateway import principal
        b=Broker({"identities":self.identities,"forja_oauth":self.config})
        t=principal.set("Dot")
        try:
            self.assertEqual(b.route("forja","forja_trivy_snapshot_list"),self.route)
            with self.assertRaises(PermissionError): b.route("forja","forja_admin_start")
            with self.assertRaises(PermissionError): b.route("forja","forja_agent_update")
            with self.assertRaises(PermissionError): await b.request("forja")
        finally: principal.reset(t)
        t=principal.set("Claude")
        try:
            with self.assertRaises(PermissionError): b.route("forja")
        finally: principal.reset(t)
        bad={"identities":{"Dot":{"sha256":DIGEST,"routes":{"forja":{**self.route,"credential_file":"/private/not-oauth"}}}},
             "forja_oauth":self.config}
        with self.assertRaises(ValueError): Broker(bad)

    async def test_cancel_is_route_gated_not_granted_by_catalog(self):
        from gateway import principal
        b=Broker({"identities":self.identities,"forja_oauth":self.config})
        token=principal.set("Dot")
        try:
            with self.assertRaises(PermissionError): b.route("forja","forja_build_cancel")
            self.route["tools"].append("forja_build_cancel")
            b=Broker({"identities":self.identities,"forja_oauth":self.config})
            self.assertEqual(b.route("forja","forja_build_cancel"),self.route)
        finally:
            principal.reset(token)
        token=principal.set("Claude")
        try:
            with self.assertRaises(PermissionError): b.route("forja","forja_build_cancel")
        finally:
            principal.reset(token)

    async def test_daily_build_requires_explicit_route_permissions(self):
        from gateway import FORJA, principal
        build = {"forja_job_admit", "forja_job_start", "forja_job_status", "forja_job_result"}
        self.assertTrue(build <= FORJA)
        self.assertIn("forja_admin_start",FORJA)  # only behind protected host grant
        self.assertNotIn("forja_oci_publish",FORJA)
        self.assertIn("forja_agent_update",FORJA)
        token = principal.set("Dot")
        try:
            b = Broker({"identities":self.identities,"forja_oauth":self.config})
            for name in build:
                with self.assertRaises(PermissionError): b.route("forja", name)
            self.route["tools"].extend(sorted(build))
            b = Broker({"identities":self.identities,"forja_oauth":self.config})
            for name in build: self.assertEqual(b.route("forja",name), self.route)
            with self.assertRaises(PermissionError): b.route("forja","forja_admin_start")
        finally: principal.reset(token)
        token=principal.set("Claude")
        try:
            for name in build:
                with self.assertRaises(PermissionError): b.route("forja",name)
        finally: principal.reset(token)

    async def test_daily_http_catalog_parity_and_panel_isolation(self):
        import gateway,time
        from copy import deepcopy
        from manual_access import DEFAULTS,ManualPolicy,READ,WRITE,BLOCKED
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.responses import JSONResponse
        self.assertEqual(len(gateway.FORJA_HTTP_27),27)
        self.assertEqual(len(gateway.FORJA),60)
        self.assertEqual(len(gateway.FORJA_READ),24)
        seen=[]
        server=FastMCP("forja",stateless_http=True,json_response=True,
             transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                 allowed_hosts=["forja.invalid:10000"],allowed_origins=[]))
        def handler(name):
            def fixture()->dict:
                seen.append(name);return {"fixture":name}
            return fixture
        for name in gateway.FORJA|{"forja_oci_publish"}:
            if name=="forja_agent_bootstrap":
                from typing import Annotated
                from pydantic import Field
                def bootstrap(expected_commit:Annotated[str,Field(pattern=r"^[0-9a-f]{40}$")])->dict:
                    seen.append("forja_agent_bootstrap")
                    return {"fixture":"forja_agent_bootstrap","commit":expected_commit}
                server.add_tool(bootstrap,name=name)
            else:
                server.add_tool(handler(name),name=name)
        upstream=server.streamable_http_app()
        async def protected(scope,receive,send):
            if scope["type"]=="http" and (b"authorization",b"Bearer "+b"z"*43) not in scope["headers"]:
                return await JSONResponse({"error":"unauthorized"},status_code=401)(scope,receive,send)
            return await upstream(scope,receive,send)
        self.route["tools"]=sorted(gateway.FORJA_LEGACY_TETO)
        cfg={"allowed_hosts":["testserver"],"identities":self.identities,"forja_oauth":self.config}
        modes=deepcopy(DEFAULTS);modes["dot"]["forja"]=READ
        broker=Broker(cfg,manual_policy=ManualPolicy(modes))
        broker.oauth.tokens[__import__("gateway").FORJA_OWNER_GRANT]=("z"*43,time.monotonic()+200)
        real=httpx.AsyncClient
        stamp=gateway.principal.set("Dot")
        try:
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(upstream.router.lifespan_context(upstream))
                with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw:real(transport=httpx.ASGITransport(app=protected),**kw)):
                    reads=await broker.discover("forja")
                    self.assertEqual(set(reads),gateway.FORJA_READ)
                    for name in gateway.FORJA-gateway.FORJA_READ:
                        self.assertTrue((await broker.invoke("forja",name,{})).isError)
                    self.assertEqual(seen,[])
                    modes["dot"]["forja"]=WRITE;broker.manual_policy=ManualPolicy(modes)
                    all_tools=await broker.discover("forja")
                    self.assertEqual(set(all_tools),gateway.FORJA)
                    for name in sorted(gateway.FORJA):
                        payload={"expected_commit":"a"*40} if name=="forja_agent_bootstrap" else {}
                        result=await broker.invoke("forja",name,payload)
                        self.assertFalse(result.isError,name)
                    self.assertEqual(set(seen),gateway.FORJA)
                    self.assertEqual(len(seen),60)
                    self.assertTrue((await broker.invoke("forja","forja_agent_bootstrap",{})).isError)
                    self.assertTrue((await broker.invoke("forja","forja_agent_bootstrap",{"expected_commit":"bad"})).isError)
                    self.assertTrue((await broker.invoke("forja","forja_oci_publish",{})).isError)
                    self.assertEqual(len(seen),60)
                    modes["dot"]["forja"]=BLOCKED;broker.manual_policy=ManualPolicy(modes)
                    with self.assertRaises(PermissionError):await broker.discover("forja")
        finally:gateway.principal.reset(stamp)
        stamp=gateway.principal.set("Claude")
        try:
            modes["claude"]["forja"]=WRITE;broker.manual_policy=ManualPolicy(modes)
            self.assertEqual(set(broker.route("forja")["tools"]),gateway.FORJA)
        finally:gateway.principal.reset(stamp)

    async def test_real_forja_mcp(self):
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.responses import JSONResponse
        import gateway, time
        server=FastMCP("forja",stateless_http=True,json_response=True,
             transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                 allowed_hosts=["forja.invalid:10000"],allowed_origins=[]))
        @server.tool()
        def forja_trivy_snapshot_list()->dict:
            return {"snapshots":[]}
        @server.tool()
        def forja_admin_start()->dict:
            raise AssertionError("Not allowed")
        upstream=server.streamable_http_app()
        async def protected(scope,receive,send):
            if scope["type"]=="http" and (b"authorization",b"Bearer "+b"z"*43) not in scope["headers"]:
                return await JSONResponse({"error":"unauthorized"},status_code=401)(scope,receive,send)
            return await upstream(scope,receive,send)
        cfg={"allowed_hosts":["testserver"],"identities":self.identities,"forja_oauth":self.config}
        broker=Broker(cfg)
        broker.oauth.tokens[__import__("gateway").FORJA_OWNER_GRANT]=("z"*43,time.monotonic()+200)
        app=make_app(cfg,broker=broker)
        real=httpx.AsyncClient
        async with AsyncExitStack() as stack:
            for a in (app.app,upstream):
                await stack.enter_async_context(a.router.lifespan_context(a))
            c=await stack.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
            headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
            async def call(name,args):
                r=await c.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
                return r.json()["result"]
            with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw: real(transport=httpx.ASGITransport(app=protected),**kw)):
                a=await call("localizar_ferramentas",{"query":"forja snapshot"})
                self.assertIn("forja.forja_trivy_snapshot_list",str(a))
                self.assertNotIn("forja_admin_start",str(a))
                a=await call("executar_ferramenta",{"name":"forja.forja_trivy_snapshot_list","arguments":{}})
                self.assertFalse(a.get("isError"),a)
                self.assertIn("snapshots",str(a))
                a=await call("executar_ferramenta",{"name":"forja.forja_admin_start","arguments":{}})
                self.assertTrue(a["isError"])

    async def test_owner_grant_multiple_identities_enforced_before_upstream(self):
        from contextlib import AsyncExitStack
        from copy import deepcopy
        from unittest.mock import AsyncMock
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.responses import JSONResponse
        from manual_access import ManualPolicy, DEFAULTS, READ, BLOCKED
        import gateway, time

        calls=[]
        server=FastMCP("forja",stateless_http=True,json_response=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                allowed_hosts=["forja.invalid:10000"],allowed_origins=[]))
        @server.tool()
        def forja_trivy_snapshot_list()->dict:
            calls.append("read")
            return {"snapshots":[]}
        @server.tool()
        def forja_trivy_snapshot_refresh()->dict:
            calls.append("write")
            return {"accepted":True}
        @server.tool()
        def forja_admin_start()->dict:
            raise AssertionError("Outside provider ceiling")
        upstream=server.streamable_http_app()
        async def protected(scope,receive,send):
            if scope["type"]=="http" and (b"authorization",b"Bearer "+b"z"*43) not in scope["headers"]:
                return await JSONResponse({"error":"unauthorized"},status_code=401)(scope,receive,send)
            return await upstream(scope,receive,send)

        tokens={name:"synthetic-"+name+"-"+"x"*40 for name in ("Dot","Muse","Claude","Antigravity")}
        identities={name:{"sha256":hashlib.sha256(value.encode()).hexdigest(),
                     "routes":{"forja":deepcopy(self.route)}} for name,value in tokens.items()}
        opts=deepcopy(DEFAULTS)
        opts["muse"]["forja"]=READ
        opts["claude"]["forja"]=BLOCKED
        opts["antigravity"]["forja"]=BLOCKED
        identities["Antigravity"]["routes"]={}
        cfg={"allowed_hosts":["testserver"],"identities":identities,"forja_oauth":self.config}
        broker=Broker(cfg,manual_policy=ManualPolicy(opts))
        broker.oauth.tokens[__import__("gateway").FORJA_OWNER_GRANT]=("z"*43,time.monotonic()+600)
        broker.oauth.tokens["Muse"]=("m"*43,time.monotonic()+600) # legacy grant never used
        real=httpx.AsyncClient
        app=make_app(cfg,broker=broker)
        async with AsyncExitStack() as stack:
            for a in (app.app,upstream):
                await stack.enter_async_context(a.router.lifespan_context(a))
            c=await stack.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
            async def call(agent,name,args):
                h={"Authorization":"Bearer "+tokens[agent],"Accept":"application/json, text/event-stream",
                   "MCP-Protocol-Version":"2025-03-26"}
                r=await c.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                   "params":{"name":name,"arguments":args}})
                self.assertEqual(r.status_code,200)
                return r.json()["result"]
            with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw: real(transport=httpx.ASGITransport(app=protected),**kw)), patch.object(broker.oauth,"usable",wraps=broker.oauth.usable) as grant, patch.object(broker.oauth,"begin",wraps=broker.oauth.begin) as begin:
                discovery=await call("Muse","localizar_ferramentas",{"query":"forja"})
                self.assertIn("forja.forja_trivy_snapshot_list",str(discovery))
                self.assertNotIn("forja_trivy_snapshot_refresh",str(discovery))
                name="executar_ferramenta"
                query={"name":"forja.forja_trivy_snapshot_list","arguments":{}}
                write={"name":"forja.forja_trivy_snapshot_refresh","arguments":{}}
                self.assertFalse((await call("Muse",name,query)).get("isError"))
                self.assertFalse((await call("Dot",name,write)).get("isError"))
                self.assertEqual(calls,["read","write"])
                total=grant.call_count
                for agent,args in [("Muse",write),("Claude",query),("Antigravity",query)]:
                    self.assertTrue((await call(agent,name,args))["isError"])
                for agent in ("Claude","Antigravity"):
                    self.assertIn("error",str(await call(agent,"iniciar_autorizacao_forja",{})))
                self.assertEqual(grant.call_count,total)
                self.assertIn("ready",str(await call("Dot","iniciar_autorizacao_forja",{})))
                self.assertIn("ready",str(await call("Muse","iniciar_autorizacao_forja",{})))
                begin.assert_not_called()
                self.assertTrue(all(c.args==(gateway.FORJA_OWNER_GRANT,) for c in grant.call_args_list))
                # Central revocation/unavailability must never fall back to the
                # legacy individual Muse grant, nor expose login URLs to Muse.
                broker.oauth.tokens.pop(gateway.FORJA_OWNER_GRANT)
                denied=await call("Muse",name,query)
                self.assertTrue(denied["isError"])
                self.assertIn("central",str(denied))
                self.assertEqual(calls,["read","write"])
                self.assertIn("authorization_url",str(await call("Muse","iniciar_autorizacao_forja",{})))
                begin.assert_called_once_with(gateway.FORJA_OWNER_GRANT)

    async def test_upstream_stale_token_never_triggers_external_connector_pairing(self):
        import time, gateway
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from starlette.responses import JSONResponse
        from unittest.mock import AsyncMock
        server=FastMCP("forja",stateless_http=True,json_response=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                allowed_hosts=["forja.invalid:10000"],allowed_origins=[]))
        @server.tool()
        def forja_trivy_snapshot_list()->dict:
            return {"snapshots":[]}
        upstream=server.streamable_http_app()
        calls=[]
        async def rejected(scope,receive,send):
            if scope["type"]=="http" and scope["method"]=="POST":
                msg=await receive()
                req=json.loads(msg["body"])
                if req["method"]=="tools/call":
                    calls.append(req["params"]["name"])
                    return await JSONResponse({"jsonrpc":"2.0","id":req["id"],"result":{
                        "isError":True,"content":[{"type":"text","text":"Authentication required."}],
                        "_meta":{"mcp/www_authenticate":['Bearer error="invalid_token", error_description="Authentication required"']}}})(scope,receive,send)
                first=True
                async def replay():
                    nonlocal first
                    if first:
                        first=False
                        return msg
                    return await receive()
                return await upstream(scope,replay,send)
            return await upstream(scope,receive,send)
        cfg={"allowed_hosts":["testserver"],"identities":self.identities,"forja_oauth":self.config}
        b=Broker(cfg)
        slot=gateway.FORJA_OWNER_GRANT
        b.oauth.tokens[slot]=("z"*43,time.monotonic()+600)
        b.oauth.refreshes[slot]=("r"*43,time.time()+10000)
        stamp=gateway.principal.set("Dot")
        real=httpx.AsyncClient
        try:
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(upstream.router.lifespan_context(upstream))
                with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw:real(transport=httpx.ASGITransport(app=rejected),**kw)):
                    result=await b.invoke("forja","forja_trivy_snapshot_list",{})
                    self.assertTrue(result.isError)
                    self.assertIsNone(result.meta)
                    self.assertIn("central",result.content[0].text)
                    self.assertEqual(calls,["forja_trivy_snapshot_list"])
                    self.assertLess(b.oauth.tokens[slot][1],time.monotonic())
                    self.assertEqual(b.oauth.refreshes[slot][0],"r"*43)
                    rotated={"access_token":"a"*43,"refresh_token":"s"*43,"refresh_token_expires_in":10000,
                             "token_type":"Bearer","scope":"oci:security","expires_in":7200}
                    with patch.object(b.oauth,"_token_request",AsyncMock(return_value=rotated)) as refresh:
                        self.assertEqual(await b.oauth.usable(slot),"a"*43)
                        refresh.assert_awaited_once()
                    await b.oauth.invalidate_rejected_access(slot,"z"*43)
                    self.assertGreater(b.oauth.tokens[slot][1],time.monotonic())
        finally:gateway.principal.reset(stamp)

    async def test_cancelled_request_does_not_abandon_single_use_refresh(self):
        import time
        from gateway import FORJA_OWNER_GRANT
        from unittest.mock import AsyncMock
        b=Broker({"identities":self.identities,"forja_oauth":self.config})
        slot=FORJA_OWNER_GRANT
        b.oauth.refreshes[slot]=("r"*43,time.time()+10000)
        entered=asyncio.Event();complete=asyncio.Event()
        async def exchange(params):
            entered.set()
            await complete.wait()
            return {"access_token":"a"*43,"refresh_token":"s"*43,"refresh_token_expires_in":10000,
                    "token_type":"Bearer","scope":"oci:security","expires_in":7200}
        with patch.object(b.oauth,"_token_request",AsyncMock(side_effect=exchange)) as rotate:
            first=asyncio.create_task(b.oauth.usable(slot))
            await entered.wait()
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):await first
            self.assertIn(slot,b.oauth.refresh_tasks)
            second=asyncio.create_task(b.oauth.usable(slot))
            complete.set()
            self.assertEqual(await second,"a"*43)
            rotate.assert_awaited_once()
            self.assertEqual(await b.oauth.usable(slot),"a"*43)
            self.assertEqual(b.oauth.refreshes[slot][0],"s"*43)

    async def test_owner_grant_concurrent_refresh_single_rotation(self):
        from copy import deepcopy
        from unittest.mock import AsyncMock
        from gateway import principal
        import time
        identities={n:{"sha256":hashlib.sha256(n.encode()).hexdigest(),
                       "routes":{"forja":deepcopy(self.route)}} for n in ("Dot","Muse")}
        b=Broker({"identities":identities,"forja_oauth":self.config})
        b.oauth.refreshes["Dot"]=("r"*43,time.time()+10000)
        pair={"access_token":"a"*43,"expires_in":7200,"refresh_token":"s"*43,
              "refresh_token_expires_in":10000,"token_type":"Bearer","scope":"oci:security"}
        async def access(agent):
            stamp=principal.set(agent)
            try:
                b.route("forja","forja_trivy_snapshot_list")
                return await b.oauth.usable("Dot")
            finally: principal.reset(stamp)
        with patch.object(b.oauth,"_token_request",AsyncMock(return_value=pair)) as exchange:
            first,second=await asyncio.gather(access("Dot"),access("Muse"))
            self.assertEqual(first,second)
            self.assertEqual(exchange.await_count,1)
            self.assertEqual(set(b.oauth.locks),{"Dot"})
            self.assertNotIn("Muse",b.oauth.refreshes)

    async def test_callback_and_gateway_tools(self):
        from gateway import principal, CALLBACK
        from urllib.parse import parse_qs, urlsplit
        import gateway
        cfg={"allowed_hosts":["testserver"],"identities":self.identities,"forja_oauth":self.config}
        app=make_app(cfg)
        async with app.app.router.lifespan_context(app.app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://testserver") as c:
                headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                async def call(name,args):
                    r=await c.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
                    return r.json()["result"]
                a=await call("localizar_ferramentas",{"query":"forja snapshot"})
                self.assertIn("autorização GitHub",str(a))
                a=await call("iniciar_autorizacao_forja",{})
                result=a.get("structuredContent") or json.loads(a["content"][0]["text"])
                state=parse_qs(urlsplit(result["authorization_url"]).query)["state"][0]
                real=httpx.AsyncClient
                def handler(r):
                    return httpx.Response(200,json={"access_token":"z"*43,"token_type":"Bearer","expires_in":7200})
                with patch.object(gateway.httpx,"AsyncClient",side_effect=lambda **kw: real(transport=httpx.MockTransport(handler),**kw)):
                    r=await c.get(CALLBACK,headers={"Host":"gateway.invalid"},params={"code":"c"*43,"state":state})
                    self.assertEqual(r.status_code,200,r.text)
                    self.assertNotIn("z"*43,r.text)
                    r=await c.get(CALLBACK,headers={"Host":"gateway.invalid"},params={"code":"c"*43,"state":state})
                    self.assertEqual(r.status_code,400)
                a=await call("executar_ferramenta",{"name":"forja.forja_admin_start","arguments":{}})
                self.assertTrue(a["isError"])

    async def test_refresh_persistence_rotation_and_fail_closed(self):
        from gateway import ForjaOAuth, OAuthRequired
        import time
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d); directory.chmod(0o700)
            def start():
                return ForjaOAuth(self.config,identities=self.identities,state_dir=directory)
            a=start()
            pair=dict(access_token="a"*43,refresh_token="r"*43,expires_in=90,
                      refresh_token_expires_in=10000,scope="oci:security",token_type="Bearer")
            a._install("Dot",pair)
            with self.assertRaises(BlockingIOError): start()
            self.assertEqual((directory/"grants.json").stat().st_mode&0o777,0o600)
            a.close()
            a=start()
            reply=pair|dict(access_token="b"*43,refresh_token="s"*43,expires_in=7200)
            a._token_request=AsyncMock(return_value=reply)
            self.assertEqual(await a.usable("Dot",force=True),"b"*43)
            a._token_request.assert_awaited_once()
            self.assertEqual(a._token_request.call_args.args[0]["refresh_token"],"r"*43)
            a.close()
            a=start(); self.assertEqual(await a.usable("Dot"),"b"*43)
            with self.assertRaises(OAuthRequired): await a.usable("Claude")
            a.tokens["Dot"]=("b"*43,time.monotonic()-1)
            a._token_request=AsyncMock(side_effect=ValueError("revoked"))
            with self.assertRaises(OAuthRequired): await a.usable("Dot")
            a.close()
            a=start()
            with self.assertRaises(OAuthRequired): await a.usable("Dot")
            a.close()

class ForjaCentralRecoverableTests(unittest.IsolatedAsyncioTestCase):
    async def test_persist_private_request_id_and_recover_after_timeout(self):
        from gateway import ForjaOAuth, ForjaRefreshTemporary, ForjaRefreshDenied, FORJA_OWNER_GRANT, OAuthRequired
        from unittest.mock import AsyncMock
        import time, json
        cfg={"issuer":"https://forja.example.invalid/oci-auth","resource":"https://forja.example.invalid/mcp",
            "client_id":"fabrica-mcp-universal","redirect_uri":"https://gateway.example.invalid/forja-oauth/callback"}
        slot=FORJA_OWNER_GRANT
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); root.chmod(0o700)
            def start():return ForjaOAuth(cfg,state_dir=root,central_owner=True)
            first={"access_token":"a"*43,"refresh_token":"r"*43,"expires_in":90,
                   "refresh_token_expires_in":10000,"scope":"oci:security","token_type":"Bearer"}
            second=first|{"access_token":"b"*43,"refresh_token":"s"*43,"expires_in":7200}
            a=start();a._install(slot,first)
            a._token_request=AsyncMock(side_effect=TimeoutError)
            with self.assertRaises(ForjaRefreshTemporary):await a.usable(slot)
            req=a._token_request.call_args.args[0]
            self.assertIn("rotation_id",req)
            self.assertEqual(req["rotation_id"],json.loads((root/"grants.json").read_text())["grants"][slot]["rotation_id"])
            self.assertEqual(a.refreshes[slot][0],"r"*43)
            with self.assertRaises(ForjaRefreshTemporary):a.credential(slot)
            a.close();a=start()
            a._token_request=AsyncMock(return_value=second)
            self.assertEqual(await a.usable(slot),"b"*43)
            self.assertEqual(a._token_request.call_args.args[0],req)
            self.assertNotIn("rotation_id",json.loads((root/"grants.json").read_text())["grants"][slot])
            a.tokens[slot]=("b"*43,time.monotonic()-1)
            a._token_request=AsyncMock(side_effect=ForjaRefreshDenied("invalid_grant"))
            with self.assertRaises(OAuthRequired):await a.usable(slot)
            self.assertEqual(json.loads((root/"grants.json").read_text())["grants"],{})
            a.close()

    async def test_generic_http_error_never_discards(self):
        from gateway import ForjaOAuth, ForjaRefreshTemporary, FORJA_OWNER_GRANT
        from unittest.mock import AsyncMock
        cfg={"issuer":"https://forja.example.invalid/oci-auth","resource":"https://forja.example.invalid/mcp",
            "client_id":"fabrica-mcp-universal","redirect_uri":"https://gateway.example.invalid/forja-oauth/callback"}
        slot=FORJA_OWNER_GRANT
        a=ForjaOAuth(cfg,central_owner=True)
        a._install(slot,{"access_token":"a"*43,"refresh_token":"r"*43,"expires_in":90,
            "refresh_token_expires_in":10000,"scope":"oci:security","token_type":"Bearer"})
        a._token_request=AsyncMock(side_effect=ValueError("malformed"))
        with self.assertRaises(ForjaRefreshTemporary):await a.usable(slot)
        self.assertIn(slot,a.rotation_ids)
        self.assertEqual(a.refreshes[slot][0],"r"*43)

    async def test_only_exact_invalid_grant_response_is_definitive(self):
        from gateway import ForjaOAuth, ForjaRefreshDenied
        from unittest.mock import patch
        cfg={"issuer":"https://forja.example.invalid/oci-auth","resource":"https://forja.example.invalid/mcp",
            "client_id":"fabrica-mcp-universal","redirect_uri":"https://gateway.example.invalid/forja-oauth/callback"}
        oauth=ForjaOAuth(cfg,central_owner=True)
        original=httpx.AsyncClient
        for code,body,expected in [(400,{"error":"invalid_grant"},ForjaRefreshDenied),
            (400,{"error":"invalid_request"},httpx.HTTPStatusError),
            (503,{"error":"temporarily_unavailable"},httpx.HTTPStatusError)]:
            transport=httpx.MockTransport(lambda req:httpx.Response(code,json=body))
            with patch("gateway.httpx.AsyncClient",side_effect=lambda **kw:original(transport=transport,**kw)):
                with self.assertRaises(expected):await oauth._token_request({"grant_type":"refresh_token","rotation_id":"n"*43})

    async def test_expired_receipt_recovers_refresh_then_rotates_without_exposing_stale_access(self):
        from gateway import ForjaOAuth, FORJA_OWNER_GRANT
        from unittest.mock import AsyncMock
        cfg={"issuer":"https://forja.example.invalid/oci-auth","resource":"https://forja.example.invalid/mcp",
            "client_id":"fabrica-mcp-universal","redirect_uri":"https://gateway.example.invalid/forja-oauth/callback"}
        slot=FORJA_OWNER_GRANT
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);root.chmod(0o700)
            a=ForjaOAuth(cfg,state_dir=root,central_owner=True)
            pair={"access_token":"a"*43,"refresh_token":"r"*43,"expires_in":90,
                "refresh_token_expires_in":10000,"scope":"oci:security","token_type":"Bearer"}
            a._install(slot,pair)
            receipt=pair|{"access_token":"b"*43,"refresh_token":"s"*43,"expires_in":1,"recovery_only":True}
            next_pair=pair|{"access_token":"c"*43,"refresh_token":"t"*43,"expires_in":7200}
            calls=[]
            async def fetch(req):
                calls.append(req)
                if len(calls)==1:return receipt
                self.assertEqual(req["refresh_token"],"s"*43)
                self.assertNotEqual(req["rotation_id"],calls[0]["rotation_id"])
                self.assertLess(a.tokens[slot][1],__import__("time").monotonic())
                return next_pair
            a._token_request=AsyncMock(side_effect=fetch)
            self.assertEqual(await a.usable(slot),"c"*43)
            self.assertEqual(len(calls),2)
            a.close()

if __name__=="__main__": unittest.main()

class HomeAssistantRouteTests(unittest.IsolatedAsyncioTestCase):
    def make_config(self,path):
        return {"allowed_hosts":["testserver"],"identities":{"Claude":{"sha256":DIGEST,"routes":{"ha":{
            "url":"http://127.0.0.1:9583","header":"Secret-Path","credential_file":str(path),"tools":["ha_get_state"]}}},
            "Dot":{"sha256":"b"*64,"routes":{}}}}

    async def test_local_only_closed_permissions(self):
        from gateway import principal,HA
        self.assertEqual(len(HA),77)
        self.assertIn("ha_call_service",HA)
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"credential";f.write_text("a"*40);f.chmod(0o640)
            cfg=self.make_config(f)
            b=Broker(cfg);t=principal.set("Dot")
            try:
                with self.assertRaises(PermissionError):b.route("ha","ha_get_state")
            finally:principal.reset(t)
            t=principal.set("Claude")
            try:
                self.assertEqual(b.route("ha","ha_get_state")["url"],"http://127.0.0.1:9583")
                with self.assertRaises(PermissionError):b.route("ha","ha_call_service")
                with self.assertRaises(PermissionError):b.route("ha","ha_get_overview")
                with self.assertRaises(PermissionError):b.route("ha","ha_manage_app")
            finally:principal.reset(t)
            for url in ("http://192.168.1.10:9583","http://127.0.0.1:9583/extra","http://127.0.0.1:9583?x=y","http://localhost:9583","https://127.0.0.1:9583","http://127.0.0.1:9584"):
                cfg=self.make_config(f);cfg["identities"]["Claude"]["routes"]["ha"]["url"]=url
                with self.assertRaises(ValueError):Broker(cfg)
            cfg=self.make_config(f);cfg["identities"]["Claude"]["routes"]["ha"]["tools"].append("ha_call_service")
            with self.assertRaises(ValueError):Broker(cfg)
    async def test_extra_read_scope_and_compact_private_values(self):
        from gateway import ha_args,ha_project_result,HA_EXTRA_READ,types
        from jsonschema import Draft202012Validator
        from gateway import ha_advertised_tool
        self.assertEqual(len(HA_EXTRA_READ),3)
        valid={"template":"{{ 1 + 1 }}","strict":True,"timeout":10}
        self.assertEqual(ha_args("ha_eval_template",valid),valid)
        for bad in ({"template":"{{ states('sensor.x') }}","condition":{}},
                    {"template":"{{ state_attr('sensor.foo', 'access_token') }}"},
                    {"condition":{},"variables":{"password":"hidden"}},
                    {"template":"{{ 1 }}","timeout":100}):
            with self.assertRaises(PermissionError):ha_args("ha_eval_template",bad)
        def result(data):
            return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))],
                                        structuredContent=data)
        projected=ha_project_result("ha_eval_template",result({"success":True,"result":2,"template":"secret input"}))
        self.assertEqual(projected.structuredContent,{"success":True,"result":2})
        private=ha_project_result("ha_eval_template",result({"success":True,"result":{"access_token":"private"}}))
        self.assertTrue(private.isError)
        raw=result({"success":True,"exposed_entities":{"light.fixture":{"conversation":True,"unknown":True}},"count":1})
        exposure=ha_project_result("ha_get_entity_exposure",raw)
        self.assertEqual(exposure.structuredContent["exposed_entities"],{"light.fixture":{"conversation":True}})
        with self.assertRaises(PermissionError):ha_args("ha_get_entity_exposure",{"assistant":"other"})
        png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+c0E0AAAAASUVORK5CYII="
        original=types.CallToolResult(content=[types.ImageContent(type="image",data=png,mimeType="image/png")])
        image=ha_project_result("ha_get_camera_image",original)
        self.assertFalse(image.isError)
        self.assertEqual(image.content[1].data,png)
        self.assertTrue(ha_project_result("ha_get_camera_image",
            types.CallToolResult(content=[types.ImageContent(type="image",data=png,mimeType="image/jpeg")])).isError)
        with self.assertRaises(PermissionError):ha_args("ha_get_camera_image",{"entity_id":"light.fixture"})
        with self.assertRaises(PermissionError):ha_args("ha_get_camera_image",{"entity_id":"camera.fixture","width":640})
        advertised=ha_advertised_tool(types.Tool(name="ha_get_camera_image",inputSchema={}))
        self.assertTrue(advertised.annotations.readOnlyHint)
        self.assertTrue(Draft202012Validator(advertised.inputSchema).is_valid({"entity_id":"camera.fixture"}))
        self.assertFalse(Draft202012Validator(advertised.inputSchema).is_valid({"entity_id":"light.fixture"}))

    async def test_control_service_and_bulk_scope(self):
        from gateway import ha_args,ha_advertised_tool,MANUAL_READ_TOOLS,HA_CONTROL,types
        self.assertFalse(HA_CONTROL & MANUAL_READ_TOOLS["ha"])
        valid={"domain":"light","service":"turn_on","entity_id":"light.fixture","data":{"brightness_pct":30}}
        self.assertEqual(ha_args("ha_call_service",valid),valid)
        for bad in (
             {"domain":"shell_command","service":"execute"},
             {"domain":"hassio","service":"app_restart","data":{"addon":"protected"}},
             {"ws_command":"config_entries/delete","data":{}},
             {"domain":"light","service":"turn_on"},
             {**valid,"entity_id":"lock.fixture"},
             {**valid,"entity_id":"light.fixture,light.other"},
             {**valid,"data":{"entity_id":"lock.fixture"}},
             {**valid,"data":{"target":{"entity_id":"lock.fixture"}}},
             {**valid,"data":{"password":"hidden"}},
             {"domain":"light","service":"turn_on","data":{"area_id":"all"}},
             {**valid,"result_fields":["state"],"result_attribute_keys":["brightness"]}):
            with self.assertRaises(PermissionError):ha_args("ha_call_service",bad)
        multi={**valid,"entity_id":"light.fixture,light.other","wait":False}
        self.assertEqual(ha_args("ha_call_service",multi),multi)
        scope={"selector":{"domain":"light","area_ids":["fixture"],"exclude_entity_ids":["light.excluded"]},"action":"off","dry_run":True}
        self.assertEqual(ha_args("ha_bulk_control",scope),scope)
        batch={"operations":[{"entity_id":"light.fixture","action":"off"},{"entity_id":"switch.fixture","action":"on"}],"parallel":False}
        self.assertEqual(ha_args("ha_bulk_control",batch),batch)
        for bad in ({**batch,"dry_run":True}, {**scope,"operations":batch["operations"]},
                    {"selector":{"domain":"light"},"action":"off"},
                    {"selector":{"domain":"script","area_ids":["fixture"]},"action":"on"},
                    {"operations":[{"entity_id":"script.fixture","action":"on"}]},
                    {"operations":[{"entity_id":"light.fixture","action":"on","parameters":{"access_token":"hidden"}}]},
                    {"operations":[{"entity_id":"light.fixture","action":"on"}]*101}):
            with self.assertRaises(PermissionError):ha_args("ha_bulk_control",bad)
        item=ha_advertised_tool(types.Tool(name="ha_call_service",inputSchema={}))
        self.assertFalse(item.annotations.readOnlyHint)
        self.assertNotIn("ws_command",item.inputSchema["properties"])
        route={"event_types":["fdi_fixture"]}
        self.assertEqual(ha_args("ha_call_event",{"event_type":"fdi_fixture","data":{"value":1}},route)["event_type"],"fdi_fixture")
        for event in ("other","state_changed","homeassistant_stop"):
            with self.assertRaises(PermissionError):ha_args("ha_call_event",{"event_type":event},route)
        with self.assertRaises(PermissionError):ha_args("ha_call_event",{"event_type":"fdi_fixture"})
        from gateway import validate_ha_grants
        with self.assertRaises(ValueError):validate_ha_grants({"tools":["ha_call_event"],"event_types":["state_changed"]})
        with self.assertRaises(ValueError):validate_ha_grants({"tools":["ha_call_event"]})
        self.assertEqual(validate_ha_grants({"tools":["ha_call_event"],"event_types":["fdi_fixture"]}),{})

    async def test_control_dot_only_migration_and_read_mode(self):
        from gateway import HA_BASELINE_35,HA_CONTROL,HA_CONFIG_C2,principal
        from manual_access import ManualPolicy,DEFAULTS,READ,WRITE
        from copy import deepcopy
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"key";f.write_text("a"*40);f.chmod(0o640)
            cfg=self.make_config(f)
            base=cfg["identities"]["Claude"]["routes"]["ha"]
            base["tools"]=sorted(HA_BASELINE_35)
            base["app_lifecycle"]={"fixture_app":["update"]}
            cfg["identities"]["Dot"]["routes"]["ha"]=deepcopy(base)
            modes=deepcopy(DEFAULTS);modes["dot"]["ha"]=WRITE;modes["claude"]["ha"]=WRITE
            broker=Broker(cfg,manual_policy=ManualPolicy(modes))
            stamp=principal.set("Dot")
            try:
                self.assertEqual(set(broker.route("ha")["tools"]) & HA_CONTROL,HA_CONTROL-{"ha_call_event"})
                self.assertEqual(set(broker.route("ha")["tools"]) & HA_CONFIG_C2,HA_CONFIG_C2)
                self.assertTrue(broker.route("ha")["config_details"])
                modes["dot"]["ha"]=READ;broker.manual_policy=ManualPolicy(modes)
                self.assertFalse(set(broker.route("ha")["tools"]) & (HA_CONTROL|HA_CONFIG_C2))
                with self.assertRaises(PermissionError):broker.route("ha","ha_call_service")
            finally:principal.reset(stamp)
            stamp=principal.set("Claude")
            try:
                self.assertEqual(set(broker.route("ha")["tools"]) & HA_CONTROL,HA_CONTROL-{"ha_call_event"})
                self.assertTrue(broker.route("ha")["config_details"])
            finally:principal.reset(stamp)

    async def test_typed_configuration_c1(self):
        from gateway import ha_args,ha_advertised_tool,MANUAL_READ_TOOLS,HA_C1,types
        self.assertEqual(len(HA_C1),13)
        self.assertFalse(HA_C1 & MANUAL_READ_TOOLS["ha"])
        accepted={
            "ha_config_set_calendar_event":{"entity_id":"calendar.fixture","summary":"Fixture","start":"2026-12-26","end":"2026-12-27"},
            "ha_config_remove_calendar_event":{"entity_id":"calendar.fixture","uid":"fixture@calendar"},
            "ha_config_set_category":{"scope":"automation","name":"Fixture"},
            "ha_config_remove_category":{"scope":"automation","category_id":"fixture"},
            "ha_config_set_label":{"name":"Fixture","areas":["fixture"]},
            "ha_config_remove_label":{"label_id":"fixture"},
            "ha_config_set_group":{"object_id":"fixture","entities":[]},
            "ha_config_remove_group":{"object_id":"fixture","wait":True},
            "ha_set_todo_item":{"entity_id":"todo.fixture","summary":"Fixture"},
            "ha_remove_todo_item":{"entity_id":"todo.fixture","item":["fixture"]},
            "ha_set_area_or_floor":{"kind":"floor","name":"Fixture","level":0},
            "ha_set_zone":{"name":"Fixture","latitude":0,"longitude":0,"radius":100},
            "ha_remove_zone":{"zone_id":"zone.fixture"}
        }
        self.assertEqual(set(accepted),HA_C1)
        for name,args in accepted.items():
            self.assertEqual(ha_args(name,args),args)
            self.assertFalse(ha_advertised_tool(types.Tool(name=name,inputSchema={})).annotations.readOnlyHint)
            with self.assertRaises(PermissionError):ha_args(name,{**args,"raw_command":"fixture"})
        invalid=[
            ("ha_config_set_calendar_event",{**accepted["ha_config_set_calendar_event"],"end":"2026-12-26"}),
            ("ha_config_set_calendar_event",{**accepted["ha_config_set_calendar_event"],"recurrence_range":"THISANDFUTURE"}),
            ("ha_config_remove_calendar_event",{"entity_id":"todo.fixture","uid":"x"}),
            ("ha_config_set_group",{"object_id":"fixture","entities":[],"add_entities":["light.fixture"]}),
            ("ha_config_set_group",{"object_id":"fixture","add_entities":["light.fixture"],"remove_entities":["light.fixture"]}),
            ("ha_set_todo_item",{"entity_id":"todo.fixture","item":"fixture","summary":"wrong"}),
            ("ha_set_todo_item",{"entity_id":"todo.fixture","summary":"fixture","due_date":"2026-12-26","due_datetime":"2026-12-26T10:00"}),
            ("ha_remove_todo_item",{"entity_id":"todo.fixture"}),
            ("ha_remove_todo_item",{"entity_id":"todo.fixture","item":"fixture","remove_completed":True}),
            ("ha_set_area_or_floor",{"kind":"floor","name":"Fixture","labels":[]}),
            ("ha_set_area_or_floor",{"kind":"area","name":"Fixture","humidity_entity_id":"light.fixture"}),
            ("ha_set_zone",{"name":"Fixture","latitude":91,"longitude":0}),
            ("ha_set_zone",{"zone_id":"zone.home","latitude":0}),
            ("ha_remove_zone",{"zone_id":"HOME"}),
        ]
        for name,args in invalid:
            with self.assertRaises(PermissionError):ha_args(name,args)

    async def test_config_c2_storage_hash_and_scoped_actions(self):
        from gateway import ha_args,ha_advertised_tool,ha_project_result,HA_CONFIG_C2,MANUAL_READ_TOOLS,types
        self.assertEqual(len(HA_CONFIG_C2),6)
        self.assertFalse(HA_CONFIG_C2 & MANUAL_READ_TOOLS["ha"])
        route={"config_details":True}
        body={"alias":"Fixture","triggers":[],"conditions":[],"actions":[{"action":"light.turn_on","target":{"entity_id":"light.fixture"}}]}
        raw={"success":True,"automation_id":"fixture","entity":{"entity_id":"automation.fixture"},"source":{"kind":"storage","editable":True},"config_hash":"a"*16,"config":body}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        compact=ha_project_result("ha_config_get_automation",result(raw))
        self.assertEqual(compact.structuredContent["config_hash"],"a"*16)
        self.assertNotIn("config",compact.structuredContent)
        full=ha_project_result("ha_config_get_automation",result(raw),include_config=True,detail_target="automation.fixture")
        self.assertEqual(full.structuredContent["config"],body)
        for data,target in (({**raw,"source":{"kind":"yaml","editable":True}},"automation.fixture"),
                            ({**raw,"config":{**body,"webhook_id":"private"}},"automation.fixture"),
                            ({**raw,"config":{**body,"description":"https://example.invalid/?token=private"}},"automation.fixture"),
                            (raw,"automation.other")):
            response=ha_project_result("ha_config_get_automation",result(data),include_config=True,detail_target=target)
            self.assertNotIn("config",response.structuredContent)
            self.assertNotIn("private",json.dumps(response.structuredContent.get("config",{})))
        args={"entity_id":"automation.fixture","include_config":True}
        with self.assertRaises(PermissionError):ha_args("ha_config_get_automation",args)
        self.assertEqual(ha_args("ha_config_get_automation",args,route),{"entity_id":"automation.fixture"})
        self.assertIn("include_config",ha_advertised_tool(types.Tool(name="ha_config_get_automation",inputSchema={}),route).inputSchema["properties"])
        receipt="I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-0123abcd"
        write={"entity_id":"automation.fixture","config_hash":"a"*16,"BestPracticeKey":receipt,"config":body}
        self.assertEqual(ha_args("ha_config_set_automation",write,route),write)
        for bad in ({k:v for k,v in write.items() if k!="config_hash"},
                    {**write,"python_transform":"arbitrary"},
                    {**write,"enabled":True},
                    {**write,"BestPracticeKey":"invalid"},
                    {**write,"create_only":True},
                    {**write,"config":{**body,"actions":[{"action":"shell_command.fixture"}]}},
                    {**write,"config":{**body,"actions":[{"action":"{{ dynamic }}","target":{"entity_id":"light.fixture"}}]}},
                    {**write,"config":{**body,"actions":[{"action":"light.turn_on","target":{"entity_id":"lock.fixture"}}]}},
                    {**write,"config":{**body,"actions":[{"choose":[{"conditions":[],"sequence":[{"action":"homeassistant.restart"}]}]}]}},
                    {**write,"config":{**body,"actions":[{"repeat":{"while":[],"sequence":[]}}]}}):
            with self.assertRaises(PermissionError):ha_args("ha_config_set_automation",bad,route)
        with self.assertRaises(PermissionError):ha_args("ha_config_set_automation",write)
        self.assertEqual(ha_args("ha_config_set_script",{"create_only":True,"BestPracticeKey":receipt,"config":{"alias":"Fixture","sequence":[]}},route)["create_only"],True)
        self.assertEqual(ha_args("ha_config_remove_scene",{"scene_id":"scene.fixture","config_hash":"b"*16,"confirm":True},route)["confirm"],True)
        with self.assertRaises(PermissionError):ha_args("ha_config_remove_scene",{"scene_id":"scene.fixture","config_hash":"b"*16},route)

    async def test_config_c2_preflight_no_mutation_on_hash_scope_or_revocation(self):
        from gateway import ha_config_call,types
        calls=[]
        body={"alias":"Fixture","sequence":[{"action":"light.turn_on","target":{"entity_id":"light.fixture"}}]}
        data={"success":True,"script_id":"fixture","source":{"kind":"storage","editable":True},"config_hash":"a"*16,"config":body}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,args,**kwargs):
                calls.append((name,args))
                return result(data if name=="ha_config_get_script" else {"success":True,"script_id":"fixture","config":{"password":"hidden"},"config_hash":"b"*16})
        client=Client()
        available={name:types.Tool(name=name,inputSchema={"type":"object"}) for name in ("ha_config_get_script","ha_config_set_script","ha_config_remove_script")}
        args={"script_id":"fixture","config_hash":"a"*16,"BestPracticeKey":"I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-0123abcd","config":body}
        r=await ha_config_call(client,available,"ha_config_set_script",args,"synthetic-secret",lambda:None)
        self.assertFalse(r.isError)
        self.assertEqual([n for n,a in calls],["ha_config_get_script","ha_config_set_script"])
        self.assertEqual(calls[-1][1]["config_hash"],"a"*16)
        self.assertNotIn("hidden",r.model_dump_json())
        calls.clear()
        r=await ha_config_call(client,available,"ha_config_set_script",{**args,"config_hash":"c"*16},"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        calls.clear()
        data["config"]={"sequence":[{"action":"shell_command.fixture"}]}
        r=await ha_config_call(client,available,"ha_config_set_script",args,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        data["config"]=body;calls.clear()
        def revoked():raise PermissionError("revoked")
        with self.assertRaises(PermissionError):await ha_config_call(client,available,"ha_config_set_script",args,"synthetic-secret",revoked)
        self.assertEqual(len(calls),1)
        calls.clear()
        r=await ha_config_call(client,available,"ha_config_set_script",{"create_only":True,"config":body,"BestPracticeKey":args["BestPracticeKey"]},"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),1)
        self.assertRegex(calls[0][1]["script_id"],r"^fdi_[a-f0-9]{32}$")

    async def test_registry_scoped_changes(self):
        from gateway import HA_REGISTRY,HA_REGISTRY_REMOVE,ha_args,validate_ha_registry_grants,MANUAL_READ_TOOLS
        self.assertEqual(len(HA_REGISTRY),5);self.assertFalse(HA_REGISTRY&MANUAL_READ_TOOLS["ha"])
        route={"config_details":True}
        basic={"entity_id":"light.fixture","expected_modified_at":{"light.fixture":123.5},"confirm":True,"name":"Fixture"}
        self.assertEqual(ha_args("ha_set_entity",basic,route),basic)
        with self.assertRaises(PermissionError):ha_args("ha_set_entity",basic)
        for bad in ({**basic,"enabled":False},{**basic,"new_entity_id":"light.renamed"},
                    {**basic,"options":{"anything":{"x":1}}},{**basic,"new_device_name":"other"},
                    {**basic,"expected_modified_at":{"light.other":123.5}},
                    {**basic,"entity_id":"update.fixture","expected_modified_at":{"update.fixture":1}}):
            with self.assertRaises(PermissionError):ha_args("ha_set_entity",bad,route)
        route["registry_grants"]={"ha_set_entity":["light.fixture"],"ha_remove_entity":["light.fixture"],"ha_remove_area_or_floor":["area:fixture"]}
        rename={**basic,"new_entity_id":"light.renamed"}
        self.assertEqual(ha_args("ha_set_entity",rename,route),rename)
        with self.assertRaises(PermissionError):ha_args("ha_set_entity",{**rename,"new_entity_id":"switch.renamed"},route)
        remove={k:v for k,v in basic.items() if k!="name"}
        self.assertEqual(ha_args("ha_remove_entity",remove,route),remove)
        with self.assertRaises(PermissionError):ha_args("ha_remove_entity",remove,{"config_details":True})
        self.assertEqual(ha_args("ha_remove_area_or_floor",{"kind":"area","id":"fixture","expected_modified_at":1,"confirm":True},route)["id"],"fixture")
        with self.assertRaises(PermissionError):ha_args("ha_remove_area_or_floor",{"kind":"floor","id":"fixture","expected_modified_at":1,"confirm":True},route)
        with self.assertRaises(ValueError):validate_ha_registry_grants({"tools":[],"registry_grants":{"ha_remove_entity":["*"]}})
        with self.assertRaises(ValueError):validate_ha_registry_grants({"tools":[],"registry_grants":{"ha_remove_entity":["update.fixture"]}})
        with self.assertRaises(ValueError):validate_ha_registry_grants({"tools":[],"registry_grants":{"ha_remove_device":["mcp_universal"]}})

    async def test_registry_readback_guard(self):
        from gateway import ha_registry_call,types
        calls=[]
        row={"entity_id":"light.fixture","modified_at":123.5,"platform":"hue"}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,args,**kw):
                calls.append((name,args))
                return result({"success":True,"entity_entries":[row]} if name=="ha_get_entity" else {"success":True,"options":{"password":"hidden"}})
        available={n:types.Tool(name=n,inputSchema={"type":"object"}) for n in ("ha_get_entity","ha_set_entity","ha_remove_entity")}
        args={"entity_id":"light.fixture","expected_modified_at":{"light.fixture":123.5},"confirm":True,"name":"Fixture"}
        r=await ha_registry_call(Client(),available,"ha_set_entity",args,"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual([n for n,a in calls],["ha_get_entity","ha_set_entity"])
        self.assertNotIn("expected_modified_at",calls[-1][1]);self.assertNotIn("hidden",r.model_dump_json())
        calls.clear();row["modified_at"]=124
        r=await ha_registry_call(Client(),available,"ha_set_entity",args,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        calls.clear();row["modified_at"]=123.5;row["platform"]="hassio"
        r=await ha_registry_call(Client(),available,"ha_set_entity",args,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)

    async def test_storage_helpers_no_generic_flows(self):
        from gateway import ha_args,ha_helper_list_result,ha_helper_row_hash,HA_HELPER_NAMES,MANUAL_READ_TOOLS,types
        self.assertFalse(HA_HELPER_NAMES&MANUAL_READ_TOOLS["ha"])
        route={"config_details":True}
        receipt="I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-0123abcd"
        create={"helper_type":"input_number","action":"create","name":"Fixture","config":{"min":0,"max":10},"confirm":True,"BestPracticeKey":receipt}
        self.assertEqual(ha_args("ha_config_set_helper",create,route),create)
        for bad in ({**create,"helper_type":"config_subentry"},{**create,"flow_id":"fixture"},{**create,"config":{"min":10,"max":0}},
                    {**create,"helper_type":"input_text","config":{"mode":"password"}},
                    {**create,"helper_type":"input_text","config":{"initial":"private"}},
                    {**create,"action":"update","helper_id":"fixture"},
                    {**create,"helper_type":"schedule","config":{"monday":[{"from":"09:00:00","to":"10:00:00"},{"from":"09:30:00","to":"11:00:00"}]}}):
            with self.assertRaises(PermissionError):ha_args("ha_config_set_helper",bad,route)
        row={"id":"fixture","entity_id":"input_number.fixture","name":"Fixture","min":0,"max":10}
        h=ha_helper_row_hash("input_number",row);self.assertRegex(h,r"^[a-f0-9]{64}$")
        raw={"success":True,"helpers":[row],"has_more":False}
        result=types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(raw))],structuredContent=raw)
        self.assertEqual(ha_helper_list_result(result,"input_number").structuredContent["helpers"][0]["config_hash"],h)
        private={"id":"fixture","entity_id":"input_text.fixture","mode":"password","initial":"DO_NOT_LEAK"}
        raw={"success":True,"helpers":[private],"has_more":False}
        result=types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(raw))],structuredContent=raw)
        projected=ha_helper_list_result(result,"input_text")
        self.assertNotIn("DO_NOT_LEAK",projected.model_dump_json())
        self.assertNotIn("config_hash",projected.structuredContent["helpers"][0])
        rm={"helper_type":"input_number","target":"input_number.fixture","config_hash":h,"confirm":True}
        with self.assertRaises(PermissionError):ha_args("ha_remove_helpers_integrations",rm,route)
        route["registry_grants"]={"ha_remove_helpers_integrations":["input_number:input_number.fixture"]}
        self.assertEqual(ha_args("ha_remove_helpers_integrations",rm,route),rm)

    async def test_helper_update_preflight(self):
        from gateway import ha_helper_call,ha_helper_row_hash,types
        calls=[];row={"id":"fixture","entity_id":"input_boolean.fixture","name":"Old"}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,args,**kw):
                calls.append((name,args));return result({"success":True,"helpers":[row],"has_more":False} if name=="ha_config_list_helpers" else {"success":True,"entity_id":"input_boolean.fixture","config":{"password":"hidden"}})
        available={n:types.Tool(name=n,inputSchema={"type":"object"}) for n in ("ha_config_list_helpers","ha_config_set_helper")}
        a={"helper_type":"input_boolean","action":"update","helper_id":"fixture","config_hash":ha_helper_row_hash("input_boolean",row),"confirm":True,"name":"New"}
        r=await ha_helper_call(Client(),available,"ha_config_set_helper",a,"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),2);self.assertNotIn("config_hash",calls[-1][1]);self.assertNotIn("hidden",r.model_dump_json())
        calls.clear();row["name"]="Changed"
        r=await ha_helper_call(Client(),available,"ha_config_set_helper",a,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)

    async def test_dashboard_scope_and_resource_grants(self):
        from gateway import ha_args,ha_dash_resource_hash,HA_DASH_NAMES,MANUAL_READ_TOOLS,types
        self.assertFalse(HA_DASH_NAMES&MANUAL_READ_TOOLS["ha"])
        route={"config_details":True}
        view={"title":"Fixture","path":"fixture","cards":[{"type":"tile","entity":"light.fixture","tap_action":{"action":"more-info"}}]}
        body={"views":[view]}
        receipt="I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-0123abcd"
        write={"url_path":"fixture-dashboard","config_hash":"a"*16,"view_path":"fixture","config":view,"BestPracticeKey":receipt,"confirm":True}
        self.assertEqual(ha_args("ha_config_set_dashboard",write,route),write)
        for bad in ({**write,"config_hash":"invalid"},{**write,"python_transform":"arbitrary"},
                    {**write,"config":{**view,"path":"other"}},{**write,"config":{**view,"cards":[{"type":"custom:malicious"}]}},
                    {**write,"config":{**view,"cards":[{"type":"iframe","url":"https://example.invalid"}]}},
                    {**write,"config":{**view,"cards":[{"type":"button","tap_action":{"action":"perform-action","perform_action":"shell_command.fixture"}}]}},
                    {**write,"config":{**view,"cards":[{"type":"markdown","content":"<script>bad</script>"}]}},
                    {**write,"require_admin":False}):
            with self.assertRaises(PermissionError):ha_args("ha_config_set_dashboard",bad,route)
        self.assertEqual(ha_args("ha_config_set_dashboard",{"create_only":True,"title":"Fixture","config":body,"BestPracticeKey":receipt,"confirm":True},route)["create_only"],True)
        read={"url_path":"fixture-dashboard","view_path":"fixture","include_config":True}
        with self.assertRaises(PermissionError):ha_args("ha_config_get_dashboard",read)
        self.assertEqual(ha_args("ha_config_get_dashboard",read,route),read)
        rm={"url_path":"fixture-dashboard","config_hash":"a"*16,"confirm":True}
        with self.assertRaises(PermissionError):ha_args("ha_config_delete_dashboard",rm,route)
        route["registry_grants"]={"ha_config_delete_dashboard":["fixture-dashboard"],"ha_config_set_dashboard_resource":["css:/local/fixture.css","id:fixture"],"ha_config_delete_dashboard_resource":["fixture"]}
        self.assertEqual(ha_args("ha_config_delete_dashboard",rm,route),rm)
        url={"resource_type":"css","url":"/local/fixture.css","confirm":True}
        self.assertEqual(ha_args("ha_config_set_dashboard_resource",url,route),url)
        for bad in ({**url,"url":"https://example.invalid/fixture.css"},{**url,"url":"/local/../fixture.css"},{**url,"content":"untrusted code"},{**url,"resource_type":"module","url":"/local/fixture.js"}):
            with self.assertRaises(PermissionError):ha_args("ha_config_set_dashboard_resource",bad,route)
        self.assertRegex(ha_dash_resource_hash({"id":"fixture","url":"/local/fixture.css","type":"css"}),r"^[a-f0-9]{64}$")
        self.assertIsNone(ha_dash_resource_hash({"id":"fixture","url":"https://example.invalid/fixture.css","type":"css"}))

    async def test_dashboard_view_patch_and_read_preflight(self):
        from gateway import ha_dash_read,ha_dash_write,types
        calls=[];view={"title":"Old","path":"fixture","cards":[{"type":"tile","entity":"light.fixture"}]}
        listing={"success":True,"dashboards":[{"url_path":"fixture-dashboard","mode":"storage"}]}
        details={"success":True,"url_path":"fixture-dashboard","view_path":"fixture","stored_config":True,"view_index":1,"view_count":2,"config_hash":"a"*16,"view":view}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,args,**kw):
                calls.append((name,args))
                return result(listing if args.get("list_only") else details if name=="ha_config_get_dashboard" else {"success":True,"config":{"secret":"hidden"},"url_path":"fixture-dashboard"})
        available={n:types.Tool(name=n,inputSchema={"type":"object"}) for n in ("ha_config_get_dashboard","ha_config_set_dashboard")}
        read={"url_path":"fixture-dashboard","view_path":"fixture","include_config":True}
        r=await ha_dash_read(Client(),available,read,"synthetic-secret")
        self.assertEqual(r.structuredContent["view"],view);self.assertEqual(len(calls),2)
        calls.clear()
        write={"url_path":"fixture-dashboard","view_path":"fixture","config":{**view,"title":"New"},"config_hash":"a"*16,"confirm":True,"BestPracticeKey":"I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-0123abcd"}
        r=await ha_dash_write(Client(),available,"ha_config_set_dashboard",write,"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),3)
        self.assertEqual(calls[-1][1]["patch"],[{"op":"replace","path":"/views/1","value":{**view,"title":"New"}}])
        self.assertEqual(calls[-1][1]["config_hash"],"a"*16);self.assertNotIn("hidden",r.model_dump_json())
        calls.clear();details["config_hash"]="b"*16
        r=await ha_dash_write(Client(),available,"ha_config_set_dashboard",write,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),2)
        calls.clear();listing["dashboards"][0]["mode"]="yaml"
        r=await ha_dash_read(Client(),available,read,"synthetic-secret")
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)

    async def test_admin_scopes_and_read_modes(self):
        from gateway import ha_args,ha_admin_schema,HA_ADMIN_NEW,HA_ADMIN_NEW_READ,MANUAL_READ_TOOLS,validate_ha_admin_grants
        self.assertEqual(len(HA_ADMIN_NEW),6);self.assertEqual(HA_ADMIN_NEW&MANUAL_READ_TOOLS["ha"],HA_ADMIN_NEW_READ)
        route={"config_details":True,"admin_write":True}
        radio={"radio":"zigbee","action":"network_status"}
        self.assertEqual(ha_args("ha_manage_radio",radio,route),radio)
        for tool,args in (("ha_restart",{"confirm":True}),("ha_reload_core",{"target":"all","confirm":True}),
                          ("ha_reload_core",{"entry_id":"fixture","confirm":True}),
                          ("ha_manage_radio",{"radio":"zigbee","action":"ping","device_id":"fixture","confirm":True}),
                          ("ha_set_integration",{"entry_id":"fixture","enabled":False,"confirm":True}),
                          ("ha_manage_hacs",{"action":"download","repository_id":"example/repo","version":"v1.0","confirm":True})):
            with self.assertRaises(PermissionError):ha_args(tool,args,route)
        self.assertEqual(ha_args("ha_reload_core",{"target":"automations","confirm":True},route)["target"],"automations")
        route["admin_grants"]={"ha_restart":["normal"],"ha_reload_core":["entry:fixture"],"ha_manage_radio":["zigbee:ping:fixture"],"ha_set_integration":["enabled:fixture"],"ha_manage_hacs":["download:example/repo@v1.0"]}
        self.assertTrue(ha_args("ha_restart",{"confirm":True},route)["confirm"])
        with self.assertRaises(PermissionError):ha_args("ha_restart",{"confirm":True,"safe_mode":True},route)
        ping={"radio":"zigbee","action":"ping","device_id":"fixture","confirm":True}
        self.assertEqual(ha_args("ha_manage_radio",ping,route),ping)
        with self.assertRaises(PermissionError):ha_args("ha_manage_radio",ping,{**route,"admin_write":False})
        with self.assertRaises(PermissionError):ha_args("ha_set_integration",{"entry_id":"fixture","ws_command":"arbitrary","confirm":True},route)
        self.assertEqual(ha_args("ha_manage_hacs",{"action":"download","repository_id":"example/repo","version":"v1.0","confirm":True},route)["version"],"v1.0")
        with self.assertRaises(ValueError):validate_ha_admin_grants({"tools":[],"admin_grants":{"ha_manage_hacs":["download:example/repo@latest"]}})
        self.assertNotIn("remove_device",ha_admin_schema("ha_manage_radio",route)["properties"]["action"]["enum"])
        report={"report_type":"runtime_bug","title":"Fixture","description":"Fixture failure"}
        self.assertEqual(ha_args("ha_report_issue",report,route),report)
        with self.assertRaises(PermissionError):ha_args("ha_report_issue",{**report,"tool_calls":"raw secret"},route)

    async def test_admin_report_and_exact_hacs_preflight(self):
        from gateway import ha_admin_call,types
        calls=[];hacs={"id":"123","full_name":"example/repo","domain":"fixture","replaces_built_in":False,"can_install":True,"available_version":"v1.0","releases":["v1.0"]}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,a,**kw):
                calls.append((name,a))
                if name=="ha_get_hacs_info":return result({"success":True,"data":hacs})
                if name=="ha_report_issue":return result({"log_count":2,"issue_url":"DO_NOT_LEAK","raw_log":"DO_NOT_LEAK"})
                return result({"success":True,"response":"DO_NOT_LEAK"})
        available={n:types.Tool(name=n,inputSchema={"type":"object"}) for n in ("ha_get_hacs_info","ha_manage_hacs","ha_report_issue")}
        a={"action":"download","repository_id":"example/repo","version":"v1.0","confirm":True}
        r=await ha_admin_call(Client(),available,"ha_manage_hacs",a,"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),2);self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())
        calls.clear();hacs["replaces_built_in"]=True
        r=await ha_admin_call(Client(),available,"ha_manage_hacs",a,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        calls.clear()
        r=await ha_admin_call(Client(),available,"ha_report_issue",{"report_type":"runtime_bug","title":"Fixture","description":"Fixture failure"},"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertTrue(r.structuredContent["draft_only"]);self.assertFalse(r.structuredContent["external_submission_performed"])
        self.assertEqual(calls[0][1]["fields"],["log_count","startup_log_count"])
        self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())

    async def test_mixed_a_modes_and_exact_grants(self):
        from gateway import ha_args
        route={"config_details":True,"admin_write":True}
        read={"mode":"get","include_schema":True}
        self.assertEqual(ha_args("ha_manage_energy_prefs",read,route),read)
        change={"mode":"set","config":{"energy_sources":[]},"config_hash":{"energy_sources":"a"*16},"confirm":True}
        self.assertEqual(ha_args("ha_manage_energy_prefs",change,route),change)
        with self.assertRaises(PermissionError):ha_args("ha_manage_energy_prefs",change,{**route,"admin_write":False})
        with self.assertRaises(PermissionError):ha_args("ha_manage_energy_prefs",{**change,"config_hash":{"device_consumption":"b"*16}},route)
        with self.assertRaises(PermissionError):ha_args("ha_manage_theme",{"action":"set_engine_theme","value":{},"confirm":True},route)
        self.assertEqual(ha_args("ha_manage_theme",{"action":"set_engine_theme","value":{},"expected_current":None,"confirm":True},route)["value"],{})
        change={"action":"install","entity_ids":"update.fixture","confirm":True}
        with self.assertRaises(PermissionError):ha_args("ha_manage_updates",change,route)
        route["admin_grants"]={"ha_manage_updates":["install:update.fixture","install_critical:update.core_fixture","ignore_repair:fixture:notice"]}
        self.assertEqual(ha_args("ha_manage_updates",change,route),change)
        with self.assertRaises(PermissionError):ha_args("ha_manage_updates",{"action":"install","categories":["addons"],"confirm":True},route)
        with self.assertRaises(PermissionError):ha_args("ha_manage_updates",{"action":"install","entity_ids":"update.core_fixture","critical_confirm":True,"confirm":True},route)
        self.assertTrue(ha_args("ha_manage_updates",{"action":"install","entity_ids":"update.core_fixture","critical_confirm":True,"backup":False,"confirm":True},route)["critical_confirm"])
        self.assertEqual(ha_args("ha_manage_updates",{"action":"ignore_repair","repairs":[{"domain":"fixture","issue_id":"notice"}],"confirm":True},route)["action"],"ignore_repair")

    async def test_mixed_updates_preflight_and_no_bulk_infra(self):
        from gateway import ha_mixed_a_call,types
        calls=[];row={"entity_id":"update.fixture","category":"devices","can_install":True,"update_available":True,"in_progress":False}
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,a,**kw):
                calls.append((name,a));return result({"success":True,"updates":[row]} if a.get("action")=="list" else {"success":True})
        available={"ha_manage_updates":types.Tool(name="ha_manage_updates",inputSchema={"type":"object"})}
        a={"action":"install","entity_ids":"update.fixture","confirm":True}
        r=await ha_mixed_a_call(Client(),available,"ha_manage_updates",a,"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),2)
        calls.clear();row["category"]="addons"
        r=await ha_mixed_a_call(Client(),available,"ha_manage_updates",a,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        calls.clear();row["category"]="core"
        r=await ha_mixed_a_call(Client(),available,"ha_manage_updates",a,"synthetic-secret",lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        calls.clear()
        r=await ha_mixed_a_call(Client(),available,"ha_manage_updates",{**a,"critical_confirm":True,"backup":False},"synthetic-secret",lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),2);self.assertNotIn("critical_confirm",calls[-1][1])

    async def test_mixed_b_backup_blueprint_pipeline_modes(self):
        from gateway import ha_args,ha_blueprint_validate_yaml
        route={"config_details":True,"admin_write":True}
        self.assertEqual(ha_args("ha_manage_backup",{"scope":"snapshot","action":"create","confirm":True},route)["action"],"create")
        with self.assertRaises(PermissionError):ha_args("ha_manage_backup",{"scope":"snapshot","action":"create","confirm":True,"include_database":True},route)
        restore={"scope":"snapshot","action":"restore","backup_id":"a"*8,"restore_addons":[],"restore_database":False,"restore_folders":[],"safety_backup":False,"recovery_key_confirmed":True,"confirm":True}
        with self.assertRaises(PermissionError):ha_args("ha_manage_backup",restore,route)
        route["admin_grants"]={"ha_manage_backup":["restore_snapshot:"+"a"*8],"ha_manage_blueprints":["save:automation:fdi/fixture.yaml"],"ha_manage_pipeline":["create:conversation.home_assistant","update:fixture"]}
        self.assertEqual(ha_args("ha_manage_backup",restore,route),restore)
        with self.assertRaises(PermissionError):ha_args("ha_manage_backup",{**restore,"restore_addons":["local_mcp_universal"]},route)
        with self.assertRaises(PermissionError):ha_args("ha_manage_backup",restore,{**route,"admin_write":False})
        yaml_text="""blueprint:
  name: Fixture
  domain: automation
  input:
    lamp:
      selector:
        entity:
          domain: light
triggers: []
actions:
  - action: light.turn_on
    target:
      entity_id: !input lamp
"""
        ha_blueprint_validate_yaml(yaml_text,"automation")
        save={"action":"save","domain":"automation","path":"fdi/fixture.yaml","yaml":yaml_text,"confirm":True}
        self.assertEqual(ha_args("ha_manage_blueprints",save,route),save)
        for bad in (yaml_text.replace("light.turn_on","shell_command.fixture"),yaml_text.replace("light.turn_on","!input lamp"),
                    yaml_text.replace("domain: light","domain: lock"),yaml_text.replace("name: Fixture","name: Fixture\n  name: Duplicate"),
                    yaml_text.replace("triggers: []","triggers: &x []"),yaml_text.replace("!input lamp","!secret lamp")):
            with self.assertRaises(PermissionError):ha_blueprint_validate_yaml(bad,"automation")
        with self.assertRaises(PermissionError):ha_args("ha_manage_blueprints",{**save,"overwrite":True},route)
        local={"action":"create","name":"Fixture","base_pipeline_id":"local","conversation_engine":"conversation.home_assistant","confirm":True}
        self.assertEqual(ha_args("ha_manage_pipeline",local,route),local)
        for bad in ({**local,"conversation_engine":"conversation.openai"},{**local,"tts_engine":"tts.cloud"},
                    {**local,"make_preferred":True},{"action":"process","sentence":"act now","confirm":True}):
            with self.assertRaises(PermissionError):ha_args("ha_manage_pipeline",bad,route)

    async def test_mixed_b_live_guards_and_safe_backup_view(self):
        from gateway import ha_mixed_b_call,ha_backup_edit_hash,types
        calls=[];rows=[{"backup_id":"aaaaaaaa","name":"First","addons":[],"folders":[],"database_included":False}]
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        class Client:
            async def call_tool(self,name,a,**kw):
                calls.append((name,a))
                if a.get("action")=="list" and name=="ha_manage_backup":return result({"success":True,"backups":rows,"count":len(rows),"total":len(rows)})
                if a.get("action")=="view":return result({"success":True,"data":{"domain":"automation","entity_id":"automation.fixture","config":{"password":"DO_NOT_LEAK"}}})
                if a.get("action")=="list" and name=="ha_manage_pipeline":return result({"success":True,"pipelines":[{"id":"fixture","conversation_engine":"conversation.openai","tts_engine":""}]})
                return result({"success":True})
        available={n:types.Tool(name=n,inputSchema={"type":"object"}) for n in ("ha_manage_backup","ha_manage_pipeline")}
        route={"config_details":True,"admin_write":True,"admin_grants":{"ha_manage_pipeline":["set_preferred:fixture"]}}
        a={"scope":"snapshot","action":"delete","backup_id":"aaaaaaaa","confirm":True,"recovery_key_confirmed":True}
        r=await ha_mixed_b_call(Client(),available,"ha_manage_backup",a,"synthetic-secret",route,lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)
        calls.clear();rows.append({"backup_id":"bbbbbbbb","name":"Second","addons":[],"folders":[],"database_included":False})
        r=await ha_mixed_b_call(Client(),available,"ha_manage_backup",a,"synthetic-secret",route,lambda:None)
        self.assertFalse(r.isError);self.assertEqual(len(calls),2);self.assertNotIn("recovery_key_confirmed",calls[-1][1])
        calls.clear()
        r=await ha_mixed_b_call(Client(),available,"ha_manage_backup",{"scope":"edits","action":"view","backup_name":"automation.fixture.yaml"},"synthetic-secret",route,lambda:None)
        self.assertTrue(r.structuredContent["details_omitted"]);self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())
        calls.clear()
        r=await ha_mixed_b_call(Client(),available,"ha_manage_pipeline",{"action":"set_preferred","pipeline_id":"fixture","confirm":True},"synthetic-secret",route,lambda:None)
        self.assertTrue(r.isError);self.assertEqual(len(calls),1)

    async def test_detail_read_bounds_and_private_projection(self):
        from gateway import ha_args,ha_detail_project,types
        route={"config_details":True}
        a={"entry_id":"fixture","include_diagnostics":True,"diagnostics_fields":["issues"]}
        native=ha_args("ha_get_integration",a,route)
        self.assertFalse(native["include_options"]);self.assertEqual(native["diagnostics_truncate_at_bytes"],20000)
        for bad in ({"entry_id":"fixture","include_options":True},{"entry_id":"fixture","include_diagnostics":True},
                    {"entry_id":"fixture","include_diagnostics":True,"diagnostics_fields":["network_key"]},
                    {"include_ws_commands":True}):
            with self.assertRaises(PermissionError):ha_args("ha_get_integration",bad,route)
        with self.assertRaises(PermissionError):ha_args("ha_get_logs",{"source":"logbook","include_excerpt":True},route)
        log={"source":"supervisor","slug":"fixture","include_excerpt":True}
        self.assertNotIn("include_excerpt",ha_args("ha_get_logs",log,route))
        def result(data):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))],structuredContent=data)
        r=ha_detail_project("ha_get_logs",result({"success":True,"log":"error: fixture failed\npassword=DO_NOT_LEAK\nhttps://example.invalid/path?code=DO_NOT_LEAK"}),log)
        self.assertFalse(r.isError);self.assertIn("fixture failed",r.model_dump_json());self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())
        r=ha_detail_project("ha_get_integration",result({"success":True,"entry":{"entry_id":"fixture","domain":"sun","options":{"password":"DO_NOT_LEAK"}},"diagnostics":{"network_key":"DO_NOT_LEAK"}}),a)
        self.assertFalse(r.isError);self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())
        self.assertEqual(r.structuredContent["entry"]["entry_id"],"fixture")
        trace={"automation_id":"automation.fixture","run_id":"run1"}
        native=ha_args("ha_get_automation_traces",trace,route);self.assertEqual(native["entity_id"],"automation.fixture");self.assertTrue(native["detailed"])
        raw={"success":True,"run_id":"run1","entity_id":"automation.fixture","trace":{"action/0":[{"timestamp":"2026-12-24T12:00:00Z","changed_variables":{"secret":"DO_NOT_LEAK"},"result":{"success":True,"params":{"password":"DO_NOT_LEAK"}}}]}}
        r=ha_detail_project("ha_get_automation_traces",result(raw),trace)
        self.assertEqual(r.structuredContent["steps"][0]["result"],{"success":True});self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())
        with self.assertRaises(PermissionError):ha_args("ha_get_history",{"entity_ids":["light.fixture"]*10,"limit":1000},route)
        self.assertTrue(ha_args("ha_get_history",{"entity_ids":"light.fixture"},route)["minimal_response"])
        self.assertFalse(ha_args("ha_get_history",{"entity_ids":"light.fixture","minimal_response":False},route)["minimal_response"])
        with self.assertRaises(PermissionError):ha_args("ha_get_history",{"entity_ids":"light.fixture","core_options":{"arbitrary":True}},route)

    async def test_live_service_preflight_and_results(self):
        from gateway import ha_check_service,ha_project_result,types
        calls=[]
        def result(data):
            return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))],structuredContent=data)
        class Client:
            row={"domain":"light","service":"turn_on"}
            async def call_tool(self,name,args,**kwargs):
                calls.append((name,args))
                return result({"success":True,"services":{"light.turn_on":self.row}})
        client=Client();available={"ha_list_services":types.Tool(name="ha_list_services",inputSchema={"type":"object"})}
        args={"domain":"light","service":"turn_on"}
        self.assertTrue(await ha_check_service(client,available,args,"synthetic-secret"))
        self.assertEqual(calls[0][0],"ha_list_services")
        client.row={"domain":"light","service":"turn_off"}
        self.assertFalse(await ha_check_service(client,available,args,"synthetic-secret"))
        client.row={"domain":"light","service":"turn_on","private":"synthetic-secret"}
        self.assertFalse(await ha_check_service(client,available,args,"synthetic-secret"))
        self.assertFalse(await ha_check_service(client,{},args,"synthetic-secret"))
        payload={"success":True,"results":[{"entity_id":"light.fixture","success":True},{"entity_id":"switch.fixture","success":False,"error":"not found"}]}
        self.assertEqual(ha_project_result("ha_bulk_control",result(payload)).structuredContent,payload)
        self.assertTrue(ha_project_result("ha_call_service",result({"success":True,"result":{"access_token":"hidden"}})).isError)

    async def test_service_dispatch_protocol_live_guard(self):
        import gateway
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from manual_access import ManualPolicy,DEFAULTS,READ,WRITE
        from copy import deepcopy
        calls=[];registered=[True];key="synthetic-ha-"+"b"*40
        fixture=FastMCP("ha fixture",stateless_http=True,json_response=True,streamable_http_path="/"+key,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=["127.0.0.1:9583"],allowed_origins=[]))
        @fixture.tool()
        def ha_list_services(domain:str,limit:int=200,offset:int=0,fields:list[str]|None=None,service_fields:list[str]|None=None)->dict:
            calls.append("registry")
            return {"success":True,"services":{"light.turn_on":{"domain":"light","service":"turn_on"}} if registered[0] else {}}
        @fixture.tool()
        def ha_call_service(domain:str,service:str,entity_id:str,data:dict|None=None)->dict:
            calls.append("dispatch")
            return {"success":True,"result":[{"entity_id":entity_id,"state":"on"}]}
        up=fixture.streamable_http_app();real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"key";f.write_text(key);f.chmod(0o640);cfg=self.make_config(f)
            cfg["identities"]["Claude"]["routes"]["ha"]["tools"]=["ha_call_service","ha_list_services"]
            modes=deepcopy(DEFAULTS);modes["claude"]["ha"]=WRITE
            broker=Broker(cfg,manual_policy=ManualPolicy(modes));app=make_app(cfg,broker)
            async with AsyncExitStack() as st:
                for a in (up,app.app):await st.enter_async_context(a.router.lifespan_context(a))
                cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
                headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                async def call(args):
                    r=await cli.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"executar_ferramenta","arguments":{"name":"ha.ha_call_service","arguments":args}}})
                    return r.json()["result"]
                def clients(**kw):return real(transport=httpx.ASGITransport(app=up),**kw)
                args={"domain":"light","service":"turn_on","entity_id":"light.fixture"}
                with patch.object(gateway.httpx,"AsyncClient",side_effect=clients):
                    self.assertFalse((await call(args)).get("isError"))
                    self.assertEqual(calls,["registry","dispatch"])
                    registered[0]=False
                    self.assertTrue((await call(args)).get("isError"))
                    self.assertEqual(calls,["registry","dispatch","registry"])
                    self.assertTrue((await call({**args,"domain":"hassio","service":"app_restart"})).get("isError"))
                    self.assertEqual(calls,["registry","dispatch","registry"])
                    modes["claude"]["ha"]=READ;broker.manual_policy=ManualPolicy(modes)
                    self.assertTrue((await call(args)).get("isError"))
                    self.assertEqual(calls,["registry","dispatch","registry"])

    async def test_protected_secret_path(self):
        from gateway import ha_secret_path
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"credential";f.write_text("a"*40);f.chmod(0o640)
            self.assertEqual(ha_secret_path(f),"a"*40)
            f.chmod(0o644)
            with self.assertRaises(ValueError):ha_secret_path(f)
            f.chmod(0o640);s=Path(td)/"link";s.symlink_to(f)
            with self.assertRaises(OSError):ha_secret_path(s)
            f.write_text("a"*40+"/other")
            with self.assertRaises(ValueError):ha_secret_path(f)
    async def test_protocol_discovery_call_and_denial(self):
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        import gateway
        calls=[];key="synthetic-ha-"+"a"*40
        fixture=FastMCP("ha fixture",stateless_http=True,json_response=True,streamable_http_path="/"+key,
                  transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=["127.0.0.1:9583"],allowed_origins=[]))
        @fixture.tool()
        def ha_get_state(entity_id:str)->dict:
            calls.append(entity_id);return {"state":"on" if entity_id!="leak" else key}
        @fixture.tool()
        def ha_call_service()->dict:
            calls.append("forbidden");return {"ok":True}
        up=fixture.streamable_http_app(); real=httpx.AsyncClient
        async def inspect(scope,receive,send):
            self.assertEqual(scope["path"],"/"+key)
            self.assertFalse(any(k==b"authorization" for k,v in scope["headers"]))
            return await up(scope,receive,send)
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/"key";f.write_text(key);f.chmod(0o640);app=make_app(self.make_config(f))
            async with AsyncExitStack() as st:
                for a in (up,app.app):await st.enter_async_context(a.router.lifespan_context(a))
                cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
                h={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                async def call(name,args):
                    r=await cli.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}});return r.json()["result"]
                def clients(**kw):
                    self.assertFalse(kw.get("follow_redirects"));self.assertFalse(kw.get("trust_env"))
                    return real(transport=httpx.ASGITransport(app=inspect),**kw)
                with patch.object(gateway.httpx,"AsyncClient",side_effect=clients):
                    a=await call("localizar_ferramentas",{"query":"ha"});self.assertIn("ha.ha_get_state",str(a));self.assertNotIn("ha_call_service",str(a));self.assertNotIn(key,str(a))
                    a=await call("executar_ferramenta",{"name":"ha.ha_get_state","arguments":{"entity_id":"switch.test"}});self.assertFalse(a.get("isError"),a);self.assertIn("on",str(a))
                    a=await call("executar_ferramenta",{"name":"ha.ha_call_service","arguments":{}});self.assertTrue(a.get("isError"));self.assertEqual(calls,["switch.test"])
                    a=await call("executar_ferramenta",{"name":"ha.ha_get_state","arguments":{"entity_id":"leak"}});self.assertTrue(a.get("isError"));self.assertNotIn(key,str(a))

class AtlasExtendedPolicyTests(unittest.TestCase):
    def test_closed_catalog_and_scoped_reads(self):
        from atlas_policy import ATLAS_NATIVE,ATLAS_READ_CANDIDATE,ATLAS_WRITE_ROUTINE,ATLAS_WRITE_SCOPED,ATLAS_BRIDGE,ATLAS_PROVIDER,atlas_read_policy,atlas_read_schema,atlas_exact_digest,validate_atlas_grants
        self.assertEqual(len(ATLAS_NATIVE),206)
        self.assertFalse(ATLAS_READ_CANDIDATE & (ATLAS_WRITE_ROUTINE|ATLAS_WRITE_SCOPED|ATLAS_BRIDGE|ATLAS_PROVIDER))
        schema={"type":"object","properties":{"per_page":{"type":"integer"},"page":{"type":"integer"},"dry_run":{"type":"boolean"}}}
        self.assertEqual(atlas_read_policy("awfah-comments-list-comments",{"page":2},{},schema)["per_page"],10)
        self.assertNotIn("dry_run",atlas_read_schema("awfah-comments-list-comments",schema)["properties"])
        for bad in ({"dry_run":True},{"confirm_token":"secret"},{"per_page":100}):
            with self.assertRaises(PermissionError):atlas_read_policy("awfah-comments-list-comments",bad,{},schema)
        self.assertEqual(atlas_read_policy("awfah-options-get-option",{"name":"blogname"},{},{}),{"name":"blogname"})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-options-get-option",{"name":"api_key"},{},{})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-options-list-options",{"with_values":True},{},{})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-content-model-get-meta",{"object":"user","id":1,"key":"_sku"},{},{})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-content-model-list-items",{"post_type":"private_internal"},{},{})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-site-view-get-page-html",{"url":"https://other.invalid/"},{},{})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-site-view-get-page-html",{"url":"/","logged_in":True},{},{})
        self.assertEqual(atlas_read_policy("awfah-site-view-get-page-html",{"url":"/product/x/"},{},{}),{"url":"/product/x/"})
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-site-data-list-files",{"root":"plugin:fixture","path":"wp-config.php"},{},{})
        args={"root":"plugin:fixture","path":"wp-content/plugins/fixture/main.php"}
        with self.assertRaises(PermissionError):atlas_read_policy("awfah-site-data-read-file",args,{},{})
        route={"atlas_grants":{"awfah-site-data-read-file":[atlas_exact_digest(args)]}}
        self.assertEqual(atlas_read_policy("awfah-site-data-read-file",args,route,{}),{"root":"plugin:fixture","path":"main.php"})
        with self.assertRaises(ValueError):validate_atlas_grants({"atlas_grants":{"awfah-site-data-read-file":["*"]}})
        with self.assertRaises(PermissionError):atlas_read_policy("jetpack-forms-get-responses",{}, {}, {})
        self.assertEqual(atlas_read_policy("awfah-images-find-images",{"query":"lamp","source":"openverse"},{},{})["source"],"openverse")

    def test_native_file_paths_and_pagination(self):
        from atlas_policy import atlas_read_policy,atlas_read_result,atlas_exact_digest,types
        name="awfah-site-data-list-files"; root="plugin:fixture"
        for path in ("src","src/","wp-content/plugins/fixture/src"):
            a=atlas_read_policy(name,{"root":root,"path":path},{},{})
            self.assertEqual(a["path"],"src")
        for path in ("/src","../src","src/../x","src//x","src/.git","src/.env","wp-content/plugins/other/src","src/private_key.txt"):
            with self.assertRaises(PermissionError):atlas_read_policy(name,{"root":root,"path":path},{},{})
        args={"root":root,"path":"src/main.php"}
        route={"atlas_grants":{"awfah-site-data-read-file":[atlas_exact_digest(args)]}}
        self.assertEqual(atlas_read_policy("awfah-site-data-read-file",args,route,{}),args)
        rows=[{"path":"src/file%d.php"%i,"type":"file"} for i in range(23)]
        result=types.CallToolResult(content=[],structuredContent={"root":root,"path":"src","results":rows,"total":23})
        out=atlas_read_result(name,result,{},{"root":root,"path":"src","page":2,"per_page":10})
        self.assertFalse(out.isError);self.assertEqual(out.structuredContent["results"],rows[10:20])
        self.assertEqual(out.structuredContent["pages"],3)
        out=atlas_read_result(name,result,{},{"root":root,"path":"other","page":1,"per_page":10})
        self.assertTrue(out.isError)

    def test_theme_preview_read_only_same_site_exact_theme_without_nonce(self):
        from atlas_policy import ATLAS_READ_CANDIDATE,atlas_read_policy,atlas_read_result,atlas_read_schema,types
        name="awfah-plugins-get-theme-preview-link";args={"theme":"block-builder"}
        self.assertIn(name,ATLAS_READ_CANDIDATE)
        self.assertEqual(atlas_read_policy(name,args,{},{}),args)
        self.assertEqual(atlas_read_schema(name,{})["required"],["theme"])
        for a in ({"theme":"../secret"},{"theme":"https://else.test"},{"theme":"ok","dry_run":True}):
            with self.assertRaises(PermissionError):atlas_read_policy(name,a,{},{})
        def native(url):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps({"url":url}))],structuredContent={"url":url,"private_token":"DO_NOT_LEAK"})
        result=atlas_read_result(name,native("https://umdoislab.com.br/wp-admin/customize.php?theme=block-builder&_wpnonce=DO_NOT_LEAK"),{},args)
        self.assertFalse(result.isError);self.assertEqual(result.structuredContent["preview_url"],"https://umdoislab.com.br/wp-admin/customize.php?theme=block-builder")
        self.assertNotIn("DO_NOT_LEAK",result.model_dump_json());self.assertFalse(result.structuredContent["changes_active_theme"])
        for url in ("https://other.test/wp-admin/customize.php?theme=block-builder","https://umdoislab.com.br/wp-admin/customize.php?theme=wrong","https://umdoislab.com.br/wp-admin/themes.php?theme=block-builder","https://umdoislab.com.br/wp-admin/customize.php?theme=block-builder&theme=wrong"):
            self.assertTrue(atlas_read_result(name,native(url),{},args).isError)
        result=atlas_read_result(name,native("https://umdoislab.com.br/wp-admin/site-editor.php?wp_theme_preview=block-builder"),{},args)
        self.assertFalse(result.isError);self.assertTrue(result.structuredContent["requires_wordpress_login"])

    def test_atlas_reads_redact_private_without_losing_business_fields(self):
        from atlas_policy import atlas_read_result,types
        def result(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        r=atlas_read_result("woocommerce-orders-query",result({"orders":[{"id":42,"total":"12.00","payment_token":"DO_NOT_LEAK","billing":{"first_name":"Fixture"}}]}),{}, {})
        self.assertFalse(r.isError);self.assertEqual(r.structuredContent["orders"][0]["total"],"12.00")
        self.assertNotIn("DO_NOT_LEAK",r.model_dump_json());self.assertEqual(r.structuredContent["private_fields_omitted"],1)
        r=atlas_read_result("awfah-options-list-options",result({"items":[{"name":"x","value":"DO_NOT_LEAK"}]}),{}, {})
        self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())
        r=atlas_read_result("awfah-site-view-get-page-html",result({"html":"nonce=\"DO_NOT_LEAK\""}),{}, {})
        self.assertTrue(r.isError);self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())

class AtlasWritePolicyTests(unittest.TestCase):
    def test_exact_sensitive_grant_and_block_hash(self):
        from atlas_policy import atlas_write_policy,atlas_write_grant_digest
        schema={"type":"object","properties":{"id":{"type":"integer"},"force":{"type":"boolean"},"dry_run":{"type":"boolean"}},"required":["id"]}
        name="awfah-pages-wp-delete-page";args={"id":9,"force":True}
        with self.assertRaises(PermissionError):atlas_write_policy(name,args,{},schema)
        route={"atlas_grants":{name:[atlas_write_grant_digest(args)]}}
        self.assertEqual(atlas_write_policy(name,{**args,"dry_run":True},route,schema),{**args,"dry_run":True})
        with self.assertRaises(PermissionError):atlas_write_policy(name,{"id":10,"force":True},route,schema)
        with self.assertRaises(PermissionError):atlas_write_policy("awfah-blocks-update-block",{"post_id":9,"path":"0","html":"fixture"},{},{})
        a={"post_id":9,"path":"0","content_hash":"a"*64,"html":"<p>fixture</p>"}
        self.assertEqual(atlas_write_policy("awfah-blocks-update-block",a,{},{}),a)
        with self.assertRaises(PermissionError):atlas_write_policy("awfah-blocks-update-block",{**a,"html":"<script>fixture</script>"},{},{})
        with self.assertRaises(PermissionError):atlas_write_policy("awfah-pages-wp-update-page",{"id":9,"confirm_token":"native raw token"},{},{})
    def test_confirmation_handle_exact_principal_action_and_no_replay(self):
        from atlas_policy import AtlasApprovalRegistry,types
        cap=AtlasApprovalRegistry();name="awfah-pages-wp-update-page";args={"id":9,"title":"fixture"}
        def r(d,err=False):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d,isError=err)
        raw="native-approval-fixture-secret-123"
        got=cap.result("Dot",name,args,r({"confirm_token":raw,"status":"approval_required"},True))
        h=got.structuredContent["confirm_token"];self.assertTrue(got.isError);self.assertNotIn(raw,got.model_dump_json())
        with self.assertRaises(PermissionError):cap.translate("Muse",name,{**args,"confirm_token":h})
        with self.assertRaises(PermissionError):cap.translate("Dot",name,{**args,"id":10,"confirm_token":h})
        self.assertEqual(cap.translate("Dot",name,{**args,"confirm_token":h})["confirm_token"],raw)
        with self.assertRaises(PermissionError):cap.translate("Dot",name,{**args,"confirm_token":h})
        preview=cap.result("Dot",name,args,r({"preview_status_id":"preview-fixture-123"})).structuredContent["preview_status_id"]
        self.assertEqual(cap.translate("Dot",name,{**args,"title":"updated","continue_preview":preview})["continue_preview"],"preview-fixture-123")
        with self.assertRaises(PermissionError):cap.translate("Dot",name,{**args,"id":20,"continue_preview":preview})
        with self.assertRaises(PermissionError):cap.translate("Claude",name,{**args,"continue_preview":preview})
        self.assertFalse(cap.result("Dot",name,args,r({"id":9,"status":"updated"})).isError)
        self.assertTrue(cap.result("Dot",name,args,r({"confirm_token":raw,"message":"copy "+raw})).isError)
        self.assertTrue(cap.result("Dot",name,args,types.CallToolResult(content=[types.TextContent(type="text",text="confirm_token fixture")])).isError)
    def test_media_and_list_limits(self):
        from atlas_policy import atlas_write_policy,atlas_write_grant_digest
        name="awfah-media-wp-upload-media"
        with self.assertRaises(PermissionError):atlas_write_policy(name,{"url":"https://127.0.0.1/a.png"},{},{})
        with self.assertRaises(PermissionError):atlas_write_policy(name,{"file":"YWJj"},{},{})
        image=base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode()
        self.assertEqual(atlas_write_policy(name,{"file":image},{},{})["file"],image)
        with self.assertRaises(PermissionError):atlas_write_policy("jetpack-forms-bulk-update-responses",{"ids":list(range(1,22)),"action":"mark_as_spam"},{},{})

class AtlasScopedPolicyTests(unittest.TestCase):
    def test_account_creation_grant_and_typed_projection(self):
        from atlas_policy import atlas_scoped_policy,atlas_write_grant_digest,AtlasApprovalRegistry
        tool="awfah-users-wp-add-user"
        args={"username":"fixture","email":"fixture@example.invalid","roles":["subscriber"]}
        route={"atlas_grants":{tool:[atlas_write_grant_digest(args)]}}
        schema={"type":"object","properties":{"username":{"type":"string"},"email":{"type":"string"},"roles":{"type":"array"},"confirm_token":{"type":"string"},"dry_run":{"type":"boolean"},"continue_preview":{"type":"string"}}}
        self.assertEqual(atlas_scoped_policy(tool,args,route,schema),args)
        for bad in ({**args,"password":"fixture"},{**args,"roles":[]},{**args,"roles":["editor"]},{**args,"continue_preview":"atlas-p-"+"0"*48}):
            with self.assertRaises(Exception):atlas_scoped_policy(tool,bad,route,schema)
        reg=AtlasApprovalRegistry()
        accepted=reg.result("Dot",tool,args,types.CallToolResult(content=[],structuredContent={"id":3,"status":"created"}))
        self.assertFalse(accepted.isError)
        unexpected=reg.result("Dot",tool,args,types.CallToolResult(content=[],structuredContent={"id":3,"status":"created","password":"fixture-private"}))
        self.assertTrue(unexpected.isError);self.assertNotIn("fixture-private",unexpected.model_dump_json())
        raw="ok-"+"a"*20;other="ok-"+"b"*20
        rejected=reg.result("Dot",tool,args,types.CallToolResult(content=[types.TextContent(type="text",text=f'fdi-accounts-create-user "confirm_token": "{raw}" {other}')],isError=True))
        self.assertTrue(rejected.isError);self.assertNotIn("confirm_token",rejected.structuredContent)
        self.assertEqual(reg.entries,{})
    def test_sql_and_privileged_grants(self):
        from atlas_policy import atlas_scoped_policy,atlas_exact_digest,atlas_write_grant_digest,atlas_sql_policy
        raw={"sql":"SELECT ID,post_title FROM wp_posts WHERE post_type='product' ORDER BY ID","limit":10}
        name="awfah-site-data-read-query"
        route={"atlas_grants":{name:[atlas_exact_digest(raw)]}}
        self.assertTrue(atlas_scoped_policy(name,raw,route,{})["sql"].endswith("LIMIT 10"))
        for bad in ("SELECT * FROM wp_posts","SELECT user_pass FROM wp_users","SELECT ID FROM wp_posts UNION SELECT user_pass FROM wp_users","SELECT ID FROM wp_posts WHERE post_password='x'","SELECT ID FROM wp_posts; DROP TABLE wp_posts","SELECT ID FROM wp_posts LIMIT 21"):
            with self.assertRaises(PermissionError):atlas_sql_policy(bad,20)
        def call(tool,args):
            return atlas_scoped_policy(tool,args,{"atlas_grants":{tool:[atlas_write_grant_digest(args)]}},{})
        self.assertEqual(call("awfah-options-update-option",{"name":"blogname","value":"Fixture"})["value"],"Fixture")
        for name,args in (("awfah-options-update-option",{"name":"secret_setting","value":"fixture"}),
                          ("awfah-plugins-deactivate-plugin",{"plugin":"atlasmcp/plugin.php"}),
                          ("awfah-users-set-user-role",{"id":4,"role":"administrator"}),
                          ("awfah-content-model-update-meta",{"id":1,"object":"user","key":"_sku","value":"x"}),
                          ("awfah-rest-api-run-api-function",{"route":"/wp/v2/users","method":"GET"}),
                          ("awfah-store-wc-create-refund",{"order_id":1,"amount":"0","api_refund":True}),
                          ("awfah-snippets-save-snippet",{"type":"php","code":"fixture"}),
                          ("awfah-store-wc-bulk-update-products",{"operation":"set_sale_price","search":"all"}),
                          ("awfah-actions-run-action",{"action":"unreviewed-action"})):
            with self.assertRaises(PermissionError,msg=name):call(name,args)
        self.assertEqual(call("awfah-store-wc-create-refund",{"order_id":1,"amount":"1.00","api_refund":False})["amount"],"1.00")
        self.assertEqual(call("awfah-rest-api-run-api-function",{"route":"/wc/v3/products/10","method":"GET"})["route"],"/wc/v3/products/10")
    def test_native_preview_status_consumes_approval(self):
        from atlas_policy import AtlasApprovalRegistry,types,atlas_scoped_policy
        cap=AtlasApprovalRegistry();name="awfah-pages-wp-update-page";args={"id":1,"title":"fixture"}
        def r(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        got=cap.result("Dot",name,args,r({"preview_status_id":"native-preview-987","confirm_token":"native-approval-987"})).structuredContent
        h=got["preview_status_id"];c=got["confirm_token"]
        a=atlas_scoped_policy("awfah-panels-get-preview-status",{"id":h,"wait_seconds":2},{},{})
        self.assertEqual(cap.preview_translate("Dot",a)["id"],"native-preview-987")
        with self.assertRaises(PermissionError):cap.preview_translate("Muse",a)
        status=cap.preview_result("Dot",a,r({"status":"approved"}))
        self.assertTrue(status.structuredContent["action_already_applied"])
        with self.assertRaises(PermissionError):cap.translate("Dot",name,{**args,"confirm_token":c})
        self.assertNotIn("native-preview-987",status.model_dump_json())
        with self.assertRaises(Exception):atlas_scoped_policy("awfah-panels-get-preview-status",{"id":"native-preview-987"},{},{})

    def test_find_preview_is_bound_and_consumed_before_replace(self):
        from atlas_policy import AtlasApprovalRegistry,types,atlas_write_grant_digest,atlas_scoped_policy
        cap=AtlasApprovalRegistry()
        def r(d):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(d))],structuredContent=d)
        find=cap.find_read_result("Dot",{"search":"a","replace":"b"},r({"preview_id":"native-find-id-fixture","matches":1}))
        self.assertFalse(find.isError)
        h=find.structuredContent["preview_id"];self.assertNotIn("native-find-id-fixture",find.model_dump_json())
        tool="awfah-find-replace-replace-in-content";a={"preview_id":h};route={"atlas_grants":{tool:[atlas_write_grant_digest(a)]}}
        self.assertEqual(atlas_scoped_policy(tool,a,route,{}),a)
        with self.assertRaises(PermissionError):cap.translate("Muse",tool,a)
        self.assertEqual(cap.translate("Dot",tool,a)["preview_id"],"native-find-id-fixture")
        with self.assertRaises(PermissionError):cap.translate("Dot",tool,a)
        confirmation=cap.result("Dot",tool,a,r({"confirm_token":"native-confirm-fixture"})).structuredContent["confirm_token"]
        self.assertEqual(cap.translate("Dot",tool,{**a,"confirm_token":confirmation})["confirm_token"],"native-confirm-fixture")
        self.assertFalse(cap.result("Dot",tool,a,r({"changed":1})).isError)
        with self.assertRaises(PermissionError):cap.translate("Dot",tool,a)

class AtlasRouteTests(unittest.IsolatedAsyncioTestCase):
    def config(self,p):
        from gateway import ATLAS_URL
        return {"allowed_hosts":["testserver"],"identities":{"Dot":{"sha256":DIGEST,"routes":{"atlas":{"url":ATLAS_URL,"header":"Authorization","credential_file":str(p),"tools":["awfah-store-wc-list-product-categories"]}}},"Claude":{"sha256":"b"*64,"routes":{}}}}
    async def test_owner_panel_proposal_legacy_client_and_exact_route(self):
        import gateway
        from copy import deepcopy
        from manual_access import ManualPolicy,DEFAULTS,WRITE
        from owner_panel import OwnerGrants
        from atlas_policy import atlas_scoped_policy
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"key";p.write_text("a"*64);p.chmod(0o640)
            opts=deepcopy(DEFAULTS);opts["dot"]["atlas"]=WRITE;opts["claude"]["atlas"]=WRITE
            cfg=self.config(p)
            claude_token="claude-test-receipt-token-"+("y"*40)
            cfg["identities"]["Claude"]["sha256"]=hashlib.sha256(claude_token.encode()).hexdigest()
            b=Broker(cfg,manual_policy=ManualPolicy(opts))
            b.owner_approvals=OwnerGrants(td,lambda a,k,t,v:a in b.identities and k!="ssh_admin" and gateway.panel_grant_valid(k,t,v))
            app=make_app(cfg,broker=b)
            tool="awfah-users-set-user-role";args={"id":123,"role":"editor"}
            async with app.app.router.lifespan_context(app.app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://testserver") as c:
                    h={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                    async def call(name,a):
                        r=await c.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":a}})
                        self.assertEqual(r.status_code,200);return r.json()["result"]
                    catalog=await call("localizar_ferramentas",{"query":"painel @names","limit":50})
                    self.assertIn("painel.solicitar_concessao",str(catalog))
                    self.assertIn("painel.status_concessao",str(catalog))
                    catalog_data=json.loads(catalog["content"][0]["text"])
                    first=json.loads((await call("localizar_ferramentas",{"query":"painel @names","limit":1}))["content"][0]["text"])
                    second=json.loads((await call("localizar_ferramentas",{"query":"painel @names @after="+first["next_after"],"limit":1}))["content"][0]["text"])
                    self.assertEqual(first["tools"]+second["tools"],catalog_data["tools"])
                    self.assertIsNone(second["next_after"])
                    alias=await call("localizar_ferramentas",{"query":"painel status concessao"})
                    self.assertIn("painel.status_concessao",str(alias));self.assertNotIn("painel.solicitar_concessao",str(alias))
                    request=await call("executar_ferramenta",{"name":"painel.solicitar_concessao","arguments":{"tipo":"atlas","ferramenta":tool,"argumentos":args}})
                    data=json.loads(request["content"][0]["text"])
                    self.assertEqual(data["status"],"pending");self.assertEqual(b.owner_approvals.grants("Dot"),())
                    async def receipt():
                        result=await call("executar_ferramenta",{"name":"painel.status_concessao","arguments":{"solicitacao_id":data["solicitacao_id"]}})
                        return json.loads(result["content"][0]["text"])
                    async def other_receipt():
                        r=await c.post("/mcp",headers={**h,"Authorization":"Bearer "+claude_token},json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"executar_ferramenta","arguments":{"name":"painel.status_concessao","arguments":{"solicitacao_id":data["solicitacao_id"]}}}})
                        self.assertEqual(r.status_code,200)
                        return json.loads(r.json()["result"]["content"][0]["text"])
                    self.assertEqual((await receipt())["status"],"pending")
                    self.assertEqual((await other_receipt())["status"],"unknown")
                    self.assertNotIn("alvo",await receipt())
                    bad=await call("executar_ferramenta",{"name":"painel.status_concessao","arguments":{"solicitacao_id":data["solicitacao_id"],"agent":"Muse"}})
                    self.assertTrue(bad["isError"])
                    invalid=await call("executar_ferramenta",{"name":"painel.aprovar_concessao","arguments":{"id":data["solicitacao_id"]}})
                    self.assertTrue(invalid["isError"])
                    forbidden=await call("executar_ferramenta",{"name":"painel.solicitar_concessao","arguments":{"tipo":"ssh_admin","ferramenta":"ssh_execute","alvo":"forja-01"}})
                    self.assertTrue(forbidden["isError"])
                    before=gateway.principal.set("Dot")
                    try:
                        with self.assertRaises(PermissionError):b.route("atlas",tool)
                        b.owner_approvals.decide(data["solicitacao_id"],"approve")
                        route=b.route("atlas",tool)
                        self.assertEqual(atlas_scoped_policy(tool,args,route,{}),args)
                        with self.assertRaises(PermissionError):atlas_scoped_policy(tool,{"id":124,"role":"editor"},route,{})
                    finally:gateway.principal.reset(before)
                    self.assertEqual((await receipt())["status"],"approved")
                    self.assertEqual((await other_receipt())["status"],"unknown")
                    before=gateway.principal.set("Claude")
                    try:
                        with self.assertRaises(PermissionError):b.route("atlas",tool)
                    finally:gateway.principal.reset(before)
                    b.owner_approvals.decide(data["solicitacao_id"],"revoke")
                    self.assertEqual((await receipt())["status"],"unknown")
                    before=gateway.principal.set("Dot")
                    try:
                        with self.assertRaises(PermissionError):b.route("atlas",tool)
                    finally:gateway.principal.reset(before)

    async def test_account_alias_never_calls_unsafe_origin_and_binds_native_confirmation(self):
        import gateway
        from copy import deepcopy
        from manual_access import ManualPolicy,DEFAULTS,WRITE,READ
        from owner_panel import OwnerGrants
        from atlas_policy import ATLAS_ACCOUNT_ALIASES,atlas_write_grant_digest
        old="awfah-users-wp-delete-user";native=ATLAS_ACCOUNT_ALIASES[old]
        args={"id":9,"reassign":1,"force":True}
        raw="ok-"+"a"*20
        props={"id":{"type":"integer"},"reassign":{"type":"integer"},"force":{"type":"boolean"},
               "dry_run":{"type":"boolean"},"confirm_token":{"type":"string"},"continue_preview":{"type":"string"}}
        safe=types.Tool(name=native,description="Native safe source",inputSchema={"type":"object","properties":props,
              "required":["id","reassign","force"],"additionalProperties":False})
        unsafe=types.Tool(name=old,description="Unsafe origin",inputSchema={"type":"object"})
        catalog=[unsafe];calls=[]
        class Session:
            def __init__(self,*unused):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*unused):pass
            async def initialize(self):pass
            async def list_tools(self,cursor=None):return types.ListToolsResult(tools=catalog)
            async def call_tool(self,name,a,**kwargs):
                calls.append((name,a))
                if name!=native:raise AssertionError("unsafe dispatch")
                if a.get("dry_run"):return types.CallToolResult(content=[],structuredContent={"dry_run":True,"changed":False})
                if a.get("confirm_token")==raw:
                    return types.CallToolResult(content=[],structuredContent={"id":9,"status":"deleted","reassign":1})
                text=f'Approve {native} with "confirm_token": "{raw}". Panel {raw}.'
                return types.CallToolResult(content=[types.TextContent(type="text",text=text)],isError=True)
        @asynccontextmanager
        async def channel(*unused,**kwargs):yield None,None,None
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"credential";p.write_text("a"*64);p.chmod(0o640)
            opts=deepcopy(DEFAULTS);opts["dot"]["atlas"]=WRITE;opts["claude"]["atlas"]=READ
            b=Broker(self.config(p),manual_policy=ManualPolicy(opts))
            b.owner_approvals=OwnerGrants(td,lambda a,k,t,v:a in b.identities and gateway.panel_grant_valid(k,t,v))
            rid,_=b.owner_approvals.propose("Dot","atlas",old,atlas_write_grant_digest(args),args)
            b.owner_approvals.decide(rid,"approve")
            token=gateway.principal.set("Dot")
            try:
                with patch.object(gateway,"streamable_http_client",channel),patch.object(gateway,"ClientSession",Session):
                    self.assertNotIn(old,await b.request("atlas"))
                    self.assertTrue((await b.request("atlas",old,args)).isError)
                    catalog.append(safe.model_copy(update={"inputSchema":{**safe.inputSchema,"additionalProperties":True}}))
                    self.assertNotIn(old,await b.request("atlas"))
                    catalog[-1]=safe
                    self.assertIn(old,await b.request("atlas"));self.assertNotIn(native,await b.request("atlas"))
                    with self.assertRaises(Exception):await b.request("atlas",old,{**args,"reassign":2})
                    preview=await b.request("atlas",old,{**args,"dry_run":True});self.assertEqual(preview.structuredContent["status"],"preview")
                    confirmation=await b.request("atlas",old,args)
                    handle=confirmation.structuredContent["confirm_token"]
                    self.assertNotIn(raw,confirmation.model_dump_json());self.assertTrue(confirmation.isError)
                    with self.assertRaises(PermissionError):b.atlas_approvals.translate("Claude",old,{**args,"confirm_token":handle})
                    done=await b.request("atlas",old,{**args,"confirm_token":handle})
                    self.assertEqual(done.structuredContent["status"],"deleted")
                    with self.assertRaises(PermissionError):await b.request("atlas",old,{**args,"confirm_token":handle})
                    self.assertEqual([x[0] for x in calls],[native,native,native])
                    self.assertEqual(calls[-1][1]["confirm_token"],raw)
            finally:gateway.principal.reset(token)
            token=gateway.principal.set("Claude")
            try:
                with self.assertRaises(PermissionError):b.route("atlas",old)
            finally:gateway.principal.reset(token)

    async def test_permissions_and_fixed_endpoint(self):
        from gateway import ATLAS,principal,atlas_credential
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"key";p.write_text("a"*64);p.chmod(0o640)
            self.assertEqual(atlas_credential(p),"a"*64)
            cfg=self.config(p);b=Broker(cfg)
            t=principal.set("Claude")
            try:
                with self.assertRaises(PermissionError):b.route("atlas")
            finally:principal.reset(t)
            t=principal.set("Dot")
            try:
                with self.assertRaises(PermissionError):b.route("atlas","awfah-store-wc-products-search")
                with self.assertRaises(PermissionError):b.route("atlas","awfah-store-wc-delete-product")
            finally:principal.reset(t)
            for url in ('http://umdoislab.com.br/wp-json/awfah_mcp/mcp','https://example.invalid/mcp','https://umdoislab.com.br/wp-json/awfah_mcp/mcp?x=1'):
                bad=self.config(p);bad['identities']['Dot']['routes']['atlas']['url']=url
                with self.assertRaises(ValueError):Broker(bad)
            bad=self.config(p);bad['identities']['Dot']['routes']['atlas']['tools'].append('awfah-store-wc-delete-product')
            with self.assertRaises(ValueError):Broker(bad)
            p.chmod(0o644)
            with self.assertRaises(ValueError):atlas_credential(p)
    async def test_discovery_and_read_fixed_https(self):
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from contextlib import AsyncExitStack
        from gateway import ATLAS_USER_AGENT,ATLAS_URL
        import gateway
        calls=[];key='synthetic-atlas-'+('a'*40)
        fixture=FastMCP('Atlas',stateless_http=True,json_response=True,streamable_http_path='/wp-json/awfah_mcp/mcp',transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=['umdoislab.com.br'],allowed_origins=[]))
        @fixture.tool(name='awfah-store-wc-list-product-categories')
        def categories(page:int=1,per_page:int=1):
            calls.append((page,per_page));return {'category':'demo' if page!=2 else key}
        @fixture.tool(name='awfah-store-wc-delete-product')
        def delete():
            calls.append('FORBIDDEN');return {'ok':True}
        up=fixture.streamable_http_app(); real=httpx.AsyncClient
        async def inspect(scope,receive,send):
            assert scope['path']=='/wp-json/awfah_mcp/mcp'
            assert (b'authorization',('Bearer '+key).encode()) in scope['headers']
            assert (b'user-agent',ATLAS_USER_AGENT.encode()) in scope['headers']
            return await up(scope,receive,send)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'credential';p.write_text(key);p.chmod(0o640);app=make_app(self.config(p))
            async with AsyncExitStack() as st:
                for a in (up,app.app):await st.enter_async_context(a.router.lifespan_context(a))
                cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url='http://testserver'))
                h={'Authorization':'Bearer '+TOKEN,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'}
                async def call(name,args):
                    r=await cli.post('/mcp',headers=h,json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}});return r.json()['result']
                def clients(**kw):
                    assert not kw.get('follow_redirects') and not kw.get('trust_env')
                    return real(transport=httpx.ASGITransport(app=inspect),**kw)
                with patch.object(gateway.httpx,'AsyncClient',side_effect=clients):
                    answer=await call('localizar_ferramentas',{'query':'atlas categories'});self.assertIn('atlas.awfah-store-wc-list-product-categories',str(answer));self.assertNotIn('delete-product',str(answer))
                    for q in ('atlas.awfah-content-generate-content','awfah-content-generate-content','atlas.awfah-store-wc-delete-product'):
                        missing=await call('localizar_ferramentas',{'query':q})
                        data=json.loads(missing['content'][0]['text'])
                        self.assertEqual(data['tools'],[])
                        self.assertEqual(data['availability']['status'],'not_available')
                    self.assertEqual(calls,[])
                    answer=await call('executar_ferramenta',{'name':'atlas.awfah-store-wc-list-product-categories','arguments':{'page':1,'per_page':1}});self.assertFalse(answer.get('isError'),answer);self.assertIn('demo',str(answer))
                    answer=await call('executar_ferramenta',{'name':'atlas.awfah-store-wc-delete-product','arguments':{}});self.assertTrue(answer['isError']);self.assertEqual(calls,[(1,1)])
                    answer=await call('executar_ferramenta',{'name':'atlas.awfah-store-wc-list-product-categories','arguments':{'page':2,'per_page':1}});self.assertTrue(answer['isError']);self.assertNotIn(key,str(answer))

    def test_operational_read_closed_schemas(self):
        from gateway import ATLAS,ATLAS_OPERATIONAL_READ,atlas_read_arguments,atlas_advertised_tool
        self.assertEqual(len(ATLAS_OPERATIONAL_READ),11)
        self.assertTrue(set(ATLAS_OPERATIONAL_READ)<=ATLAS)
        self.assertEqual(atlas_read_arguments('woocommerce-orders-query',{'id':1}),{'id':1,'per_page':10})
        self.assertEqual(atlas_read_arguments('awfah-store-wc-reports-orders-totals',{}),{})
        for args in ({'confirm_token':'not-allowed'},{'dry_run':True},{'continue_preview':'x'},{'per_page':21},{'per_page':0},{'orderby':'raw'},{'type':'shop_subscription'}):
            with self.assertRaises(PermissionError):atlas_read_arguments('woocommerce-orders-query',args)
        with self.assertRaises(PermissionError):atlas_read_arguments('woocommerce-order-notes-query',{})
        with self.assertRaises(PermissionError):atlas_read_arguments('awfah-store-wc-reports-sales',{'date_min':'2026-12-01'})
        with self.assertRaises(PermissionError):atlas_read_arguments('awfah-store-wc-reports-sales',{'period':'week','date_min':'2026-12-01','date_max':'2026-12-02'})
        upstream=types.Tool(name='woocommerce-orders-query',description='Orders',inputSchema={'type':'object','properties':{'confirm_token':{'type':'string'}}})
        advertised=atlas_advertised_tool(upstream)
        self.assertNotIn('confirm_token',advertised.inputSchema['properties'])
        self.assertFalse(advertised.inputSchema['additionalProperties']);self.assertTrue(advertised.annotations.readOnlyHint)
        for name in ('awfah-store-wc-delete-product','awfah-store-wc-create-refund','woocommerce-order-update-status','awfah-site-data-read-query','awfah-options-get-option','awfah-rest-api-run-api-function'):
            self.assertNotIn(name,ATLAS)

    async def test_operational_reads_cannot_forward_write_or_ungranted_arguments(self):
        import gateway
        from contextlib import AsyncExitStack
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        fixture=FastMCP('Atlas',stateless_http=True,json_response=True,streamable_http_path='/wp-json/awfah_mcp/mcp',transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=['umdoislab.com.br'],allowed_origins=[]))
        calls=[]
        @fixture.tool(name='woocommerce-orders-query')
        def read_orders(id:int=1,per_page:int=100,confirm_token:str=''):
            calls.append((id,per_page,confirm_token));return {'orders':[]}
        @fixture.tool(name='woocommerce-order-update-status')
        def update_order():
            calls.append('FORBIDDEN');return {'ok':True}
        up=fixture.streamable_http_app();real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'key';p.write_text('a'*64);p.chmod(0o640)
            cfg=self.config(p);cfg['identities']['Dot']['routes']['atlas']['tools'].append('woocommerce-orders-query');app=make_app(cfg)
            async with AsyncExitStack() as st:
                for a in (up,app.app):await st.enter_async_context(a.router.lifespan_context(a))
                cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url='http://testserver'))
                h={'Authorization':'Bearer '+TOKEN,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'}
                async def call(name,args):
                    r=await cli.post('/mcp',headers=h,json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}});return r.json()['result']
                with patch.object(gateway.httpx,'AsyncClient',side_effect=lambda **kw:real(transport=httpx.ASGITransport(app=up),**kw)):
                    catalog=await call('localizar_ferramentas',{'query':'atlas orders'});self.assertIn('woocommerce-orders-query',str(catalog));self.assertNotIn('confirm_token',str(catalog))
                    ok=await call('executar_ferramenta',{'name':'atlas.woocommerce-orders-query','arguments':{'id':1}});self.assertFalse(ok.get('isError'),ok)
                    for name,args in [('woocommerce-orders-query',{'confirm_token':'x'}),('woocommerce-orders-query',{'per_page':21}),('woocommerce-order-update-status',{}),('woocommerce-order-notes-query',{'id':1})]:
                        answer=await call('executar_ferramenta',{'name':'atlas.'+name,'arguments':args});self.assertTrue(answer.get('isError'),answer)
                    self.assertEqual(calls,[(1,10,'')])

class PublisherRouteTests(unittest.IsolatedAsyncioTestCase):
    URL='http://100.64.42.1:8776/mcp'
    def config(self,tools=None):
        return {"allowed_hosts":["testserver"],"identities":{"Dot":{"sha256":DIGEST,"routes":{"publisher":{"url":self.URL,"header":"Tailnet","tools":tools or ["publisher_info"]}}},"Claude":{"sha256":"b"*64,"routes":{}}}}
    async def test_endpoint_and_identity(self):
        from gateway import publisher_private_endpoint,principal,PUBLISHER
        self.assertTrue(publisher_private_endpoint(self.URL)); self.assertEqual(len(PUBLISHER),11)
        for url in ('http://192.168.1.1:8776/mcp','http://100.64.42.1:80/mcp','https://100.64.42.1:8776/mcp','http://100.64.42.1:8776/mcp?api=1','http://100.64.42.1:8776/mcp/','http://alice@100.64.42.1:8776/mcp','http://100.128.0.1:8776/mcp'):
            self.assertFalse(publisher_private_endpoint(url));cfg=self.config();cfg['identities']['Dot']['routes']['publisher']['url']=url
            with self.assertRaises(ValueError):Broker(cfg)
        b=Broker(self.config());t=principal.set('Dot')
        try:
            with self.assertRaises(PermissionError):b.route('publisher','publisher_publish')
        finally:principal.reset(t)
        t=principal.set('Claude')
        try:
            with self.assertRaises(PermissionError):b.route('publisher')
        finally:principal.reset(t)
    async def test_fixed_private_protocol_read(self):
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from contextlib import AsyncExitStack
        import gateway
        calls=[]
        fixture=FastMCP('Publisher',stateless_http=True,json_response=True,transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=['100.64.42.1:8776'],allowed_origins=[]))
        @fixture.tool()
        def publisher_info():calls.append('info');return {'identity':'fixture'}
        @fixture.tool()
        def publisher_publish(session:str):calls.append('publish');return {'ok':True}
        up=fixture.streamable_http_app();real=httpx.AsyncClient
        async def inspect(scope,receive,send):
            assert scope['path']=='/mcp';assert not any(k==b'authorization' for k,v in scope['headers']);return await up(scope,receive,send)
        app=make_app(self.config())
        async with AsyncExitStack() as st:
            for a in (up,app.app):await st.enter_async_context(a.router.lifespan_context(a))
            cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url='http://testserver'))
            h={'Authorization':'Bearer '+TOKEN,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'}
            async def call(name,args):
                r=await cli.post('/mcp',headers=h,json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}});return r.json()['result']
            def clients(**kw):
                assert not kw.get('trust_env') and not kw.get('follow_redirects');return real(transport=httpx.ASGITransport(app=inspect),**kw)
            with patch.object(gateway.httpx,'AsyncClient',side_effect=clients):
                result=await call('localizar_ferramentas',{'query':'publicador'});self.assertIn('publisher.publisher_info',str(result));self.assertNotIn('publisher_publish',str(result))
                result=await call('executar_ferramenta',{'name':'publisher.publisher_info','arguments':{}});self.assertFalse(result.get('isError'));self.assertIn('fixture',str(result))
                result=await call('executar_ferramenta',{'name':'publisher.publisher_publish','arguments':{'session':'fixture'}});self.assertTrue(result['isError']);self.assertEqual(calls,['info'])

class SSHRouteTests(unittest.IsolatedAsyncioTestCase):
    def config(self, p):
        from gateway import SSH_URL
        return {"allowed_hosts":["testserver"],"identities":{"Dot":{"sha256":DIGEST,"routes":{"ssh":{
            "url":SSH_URL,"header":"Authorization","credential_file":str(p),"host":"100.64.42.1","user":"ssh_mcp","port":22,
            "tools":["ssh_connect","ssh_list_sessions","ssh_execute","ssh_disconnect"]}}},"Claude":{"sha256":"b"*64,"routes":{}}}}
    def test_restrictions(self):
        from gateway import ssh_arguments, principal
        with tempfile.TemporaryDirectory() as td:
            cfg=self.config(Path(td)/"key")
            b=Broker(cfg);t=principal.set("Dot")
            route=b.route("ssh")
            self.assertEqual(ssh_arguments(route,"ssh_connect",{"host":"100.64.42.1"}),{"host":"100.64.42.1","user":"ssh_mcp","port":22})
            self.assertEqual(ssh_arguments(route,"ssh_execute",{"session_id":"abc","command":"hostname"})["command"],"hostname")
            for tool,args in (("ssh_connect",{"host":"100.64.42.1","key_path":"/config/token"}),("ssh_connect",{"user":"root"}),("ssh_connect",{"host":"192.168.1.1"}),("ssh_connect",{"password":"secret"}),("ssh_execute",{"session_id":"x","command":"id;whoami"}),("ssh_execute",{"session_id":"x","command":"id","sudo":True}),("ssh_execute",{"session_id":"x","command":"id","working_dir":"/tmp"})):
                with self.assertRaises(PermissionError):ssh_arguments(route,tool,args)
            principal.reset(t)
            t=principal.set("Claude")
            try:
                with self.assertRaises(PermissionError):b.route("ssh")
            finally:principal.reset(t)
            for field,value in (("url","http://evil.example:8791/mcp"),("host","192.168.1.1"),("user","root"),("header","Tailnet")):
                bad=self.config(Path(td)/"key");bad["identities"]["Dot"]["routes"]["ssh"][field]=value
                with self.assertRaises(ValueError):Broker(bad)
    async def test_authenticated_route_and_reject_before_upstream(self):
        from mcp.server.fastmcp import FastMCP
        from mcp.server.transport_security import TransportSecuritySettings
        from contextlib import AsyncExitStack
        import gateway
        seen=[]; timestamps=[]
        import time
        key="s"*43
        fixture=FastMCP("ssh-mcp",stateless_http=True,json_response=True,transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=["45c28620-ssh-mcp:8791"],allowed_origins=[]))
        @fixture.tool()
        def ssh_connect(host:str,user:str,port:int):
            seen.append((host,user,port));timestamps.append(time.monotonic()); return {"session_id":"fixture"}
        @fixture.tool()
        def ssh_execute(session_id:str,command:str):
            seen.append(command);timestamps.append(time.monotonic()); return {"stdout":"forja-01"}
        @fixture.tool()
        def ssh_disconnect(session_id:str): return {"ok":True}
        @fixture.tool()
        def ssh_list_sessions(): return []
        up=fixture.streamable_http_app();real=httpx.AsyncClient
        async def inspect(scope,receive,send):
            assert scope["path"]=="/mcp"
            assert (b"authorization",("Bearer "+key).encode()) in scope["headers"]
            return await up(scope,receive,send)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"key";p.write_text(key);p.chmod(0o640);app=make_app(self.config(p))
            async with AsyncExitStack() as st:
                for a in (up,app.app):await st.enter_async_context(a.router.lifespan_context(a))
                cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
                h={"Authorization":"Bearer "+TOKEN,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
                async def call(name,args):
                    r=await cli.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}});return r.json()["result"]
                def clients(**kw):
                    self.assertFalse(kw["follow_redirects"]);self.assertFalse(kw["trust_env"])
                    return real(transport=httpx.ASGITransport(app=inspect),**kw)
                with patch.object(gateway.httpx,"AsyncClient",side_effect=clients):
                    a=await call("localizar_ferramentas",{"query":"ssh"});self.assertIn("ssh.ssh_connect",str(a));self.assertNotIn(key,str(a))
                    a=await call("executar_ferramenta",{"name":"ssh.ssh_connect","arguments":{"host":"100.64.42.1"}});self.assertFalse(a.get("isError"),a)
                    a=await call("executar_ferramenta",{"name":"ssh.ssh_execute","arguments":{"session_id":"fixture","command":"hostname"}});self.assertFalse(a.get("isError"),a)
                    a=await call("executar_ferramenta",{"name":"ssh.ssh_execute","arguments":{"session_id":"fixture","command":"id;whoami"}});self.assertTrue(a["isError"])
                    self.assertEqual(seen,[("100.64.42.1","ssh_mcp",22),"hostname"]);self.assertGreaterEqual(timestamps[1]-timestamps[0],6.0)

class N8NRouteTests(unittest.IsolatedAsyncioTestCase):
    def config(self,p):
        from gateway import N8N_URL
        return {"allowed_hosts":["testserver"],"identities":{"Dot":{"sha256":DIGEST,"routes":{"n8n":{
            "url":N8N_URL,"header":"Authorization","credential_file":str(p),"tools":["search_workflows"]}}},
            "Claude":{"sha256":"b"*64,"routes":{}}}}
    def test_restricted_catalog_endpoint(self):
        from gateway import principal,N8N
        self.assertEqual(len(N8N),57)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"key"; cfg=self.config(p);b=Broker(cfg)
            t=principal.set("Dot")
            try:
                with self.assertRaises(PermissionError):b.route("n8n","execute_workflow")
                with self.assertRaises(PermissionError):b.route("n8n","search_projects")
            finally:principal.reset(t)
            t=principal.set("Claude")
            try:
                with self.assertRaises(PermissionError):b.route("n8n")
            finally:principal.reset(t)
            for k,v in (("url","http://evil.example:5678/mcp-server/http"),("tools",["unknown_workflow"]),("header","Tailnet")):
                bad=self.config(p);bad["identities"]["Dot"]["routes"]["n8n"][k]=v
                with self.assertRaises(ValueError):Broker(bad)
    async def test_stateless_modern_json_auth_no_retries_and_allowlist(self):
        import gateway
        from gateway import principal,N8N_URL,N8N_PROTOCOL
        calls=[];key="test-n8n-key-"+"a"*40
        async def origin(request):
            assert str(request.url)==N8N_URL
            assert request.headers["authorization"]=="Bearer "+key
            assert request.headers["connection"]=="close"
            body=json.loads(request.content);mid=body["method"];idx=body["id"];calls.append(mid)
            assert request.headers["mcp-method"]==mid
            assert request.headers["mcp-protocol-version"]==N8N_PROTOCOL
            assert body["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"]==N8N_PROTOCOL
            assert body["params"]["_meta"]["io.modelcontextprotocol/clientCapabilities"]=={}
            if mid=="server/discover":res={"supportedVersions":[N8N_PROTOCOL]}
            elif mid=="tools/list":
                res={"tools":[{"name":"search_workflows","description":"List workflows","inputSchema":{"type":"object","properties":{"limit":{"type":"integer","minimum":1,"maximum":200}}}},
                              {"name":"execute_workflow","description":"execute","inputSchema":{"type":"object"}}]}
            elif mid=="tools/call":
                assert body["params"]["name"]=="search_workflows"
                assert request.headers["mcp-name"]=="search_workflows"
                v=body["params"]["arguments"]["limit"]
                res={"content":[{"type":"text","text":key if v==2 else "one workflow"}],"isError":False}
            else:raise AssertionError(mid)
            res.update(resultType="complete",_meta={"io.modelcontextprotocol/serverInfo":{"name":"n8n MCP Server","version":"1.0"}})
            return httpx.Response(200,json={"jsonrpc":"2.0","id":idx,"result":res})
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"key";p.write_text(key);p.chmod(0o640);b=Broker(self.config(p));real=httpx.AsyncClient
            def clients(**kw):
                self.assertFalse(kw["trust_env"]);self.assertFalse(kw["follow_redirects"])
                return real(transport=httpx.MockTransport(origin),**kw)
            token=principal.set("Dot")
            try:
                with patch.object(gateway.httpx,"AsyncClient",side_effect=clients):
                    tools=await b.request("n8n");self.assertEqual(set(tools),{"search_workflows"})
                    r=await b.invoke("n8n","search_workflows",{"limit":1});self.assertFalse(r.isError);self.assertIn("one workflow",r.model_dump_json())
                    r=await b.invoke("n8n","execute_workflow",{});self.assertTrue(r.isError)
                    r=await b.invoke("n8n","search_workflows",{"limit":2});self.assertTrue(r.isError);self.assertNotIn(key,r.model_dump_json())
                    r=await b.invoke("n8n","search_workflows",{"limit":0});self.assertTrue(r.isError)
                    self.assertEqual(calls.count("tools/call"),2)
                    self.assertNotIn("notifications/initialized",calls)
                    self.assertNotIn("initialize",calls)
                    self.assertIn("server/discover",calls)
            finally:principal.reset(token)
    async def test_complete_parity_panel_and_real_protocol_fixture(self):
        import gateway
        from n8n_policy import N8N,N8N_READ,N8N_EXECUTE,N8N_MUTATE,N8N_LEGACY_METADATA
        from manual_access import ManualPolicy,DEFAULTS,WRITE,READ,BLOCKED
        from copy import deepcopy
        calls=[]
        key="fixture-n8n-"+"x"*40
        # All upstream tool names plus unknown tool. Each mutation only affects
        # this isolated in-memory fixture; nothing connects to a real workflow.
        state={"fixture-workflow":"draft"}
        async def origin(request):
            assert str(request.url)==gateway.N8N_URL
            body=json.loads(request.content);mid=body["method"];idx=body["id"]
            if mid=="server/discover":res={"supportedVersions":[gateway.N8N_PROTOCOL]}
            elif mid=="tools/list":
                res={"tools":[{"name":name,"inputSchema":{"type":"object",
                    "properties":{"workflowId":{"type":"string"},"timeout":{"type":"number"}}}}
                    for name in sorted(N8N|{"unapproved_tool"})]}
            else:
                name=body["params"]["name"];calls.append(name)
                if name=="publish_workflow":state["fixture-workflow"]="published"
                if name=="unpublish_workflow":state["fixture-workflow"]="draft"
                if name=="archive_workflow":state["fixture-workflow"]="archived"
                res={"content":[{"type":"text","text":json.dumps({"tool":name,"status":state["fixture-workflow"]})}]}
                if name=="list_credentials":
                    res={"content":[{"type":"text","text":json.dumps({"count":1,"data":[{"id":"cred-1","name":"fixture","type":"httpHeaderAuth","data":{"secret":"never-disclose"},"accessToken":"never-disclose"}]})}]}
                if name=="get_workflow_details":
                    res={"content":[{"type":"text","text":json.dumps({"nodes":[{"credentials":{"httpHeaderAuth":{"id":"cred-1","name":"fixture"}},"parameters":{"password":"never-disclose","normal":"keep"}}]})}]}
            res.update(resultType="complete",_meta={"io.modelcontextprotocol/serverInfo":{"name":"n8n MCP Server"}})
            return httpx.Response(200,json={"jsonrpc":"2.0","id":idx,"result":res})
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"key";p.write_text(key);p.chmod(0o640)
            cfg=self.config(p);cfg["identities"]["Dot"]["routes"]["n8n"]["tools"]=sorted(N8N_LEGACY_METADATA)
            modes=deepcopy(DEFAULTS)
            real=httpx.AsyncClient
            def clients(**kw):return real(transport=httpx.MockTransport(origin),**kw)
            stamp=gateway.principal.set("Dot")
            try:
                with patch.object(gateway.httpx,"AsyncClient",side_effect=clients):
                    b=Broker(cfg,manual_policy=ManualPolicy(modes))
                    self.assertEqual(set(await b.discover("n8n")),N8N_READ)
                    for denied in sorted(N8N_EXECUTE|N8N_MUTATE):
                        self.assertTrue((await b.invoke("n8n",denied,{})).isError)
                    self.assertEqual(calls,[])
                    cred=await b.invoke("n8n","list_credentials",{})
                    self.assertFalse(cred.isError)
                    self.assertIn("cred-1",cred.model_dump_json());self.assertNotIn("never-disclose",cred.model_dump_json())
                    graph=await b.invoke("n8n","get_workflow_details",{})
                    self.assertFalse(graph.isError)
                    self.assertIn("cred-1",graph.model_dump_json());self.assertIn("keep",graph.model_dump_json())
                    self.assertNotIn("never-disclose",graph.model_dump_json())
                    modes["dot"]["n8n"]=WRITE
                    b.manual_policy=ManualPolicy(modes)
                    catalogue=await b.discover("n8n")
                    self.assertEqual(set(catalogue),N8N)
                    self.assertTrue(catalogue["search_workflows"].annotations.readOnlyHint)
                    self.assertFalse(catalogue["publish_workflow"].annotations.readOnlyHint)
                    self.assertTrue(catalogue["test_workflow"].annotations.openWorldHint)
                    for name in sorted(N8N):
                        result=await b.invoke("n8n",name,{"workflowId":"fixture-workflow"} if name!="test_workflow" else {"workflowId":"fixture-workflow","timeout":2})
                        self.assertFalse(result.isError,name)
                    self.assertEqual(len(calls),59)
                    self.assertTrue((await b.invoke("n8n","unapproved_tool",{})).isError)
                    self.assertEqual(len(calls),59)
                    modes["dot"]["n8n"]=BLOCKED;b.manual_policy=ManualPolicy(modes)
                    self.assertTrue((await b.invoke("n8n","search_workflows",{})).isError)
                    with self.assertRaises(PermissionError):await b.discover("n8n")
                    self.assertEqual(len(calls),59)
                    self.assertEqual(state["fixture-workflow"],"draft")
            finally:gateway.principal.reset(stamp)
        # A deliberately narrower grant must not widen via panel.
        narrow=self.config(Path("/private/n8n"));modes["dot"]["n8n"]=WRITE
        stamp=gateway.principal.set("Dot")
        try:self.assertEqual(set(Broker(narrow,manual_policy=ManualPolicy(modes)).route("n8n")["tools"]),{"search_workflows"})
        finally:gateway.principal.reset(stamp)

    def test_n8n_sensitive_result_redaction(self):
        from n8n_policy import sanitize_result
        fixture={"content":[{"type":"text","text":"Authorization: Bearer not-a-real-secret-token"}],
                 "structuredContent":{"password":"never-disclose","apiKey":"never-disclose",
                     "nested":[{"credentials":{"slackApi":{"id":"cred-id","name":"Slack"}}}],
                     "tokenUsage":{"total":11},"plain":"keep","reference":"={{ $credentials.password }}",
                     "headers":[{"name":"X-API-Key","value":"never-disclose"}]}}
        result=sanitize_result("get_workflow_details",fixture)
        raw=json.dumps(result)
        self.assertNotIn("never-disclose",raw);self.assertNotIn("not-a-real-secret-token",raw)
        self.assertIn("cred-id",raw);self.assertIn("tokenUsage",raw);self.assertIn("keep",raw)
        self.assertIn("$credentials.password",raw)
        with self.assertRaises(ValueError):sanitize_result("list_credentials",{"content":[{"type":"text","text":"unstructured credential data"}]})

    async def test_reject_unexpected_session_and_http_error(self):
        from gateway import n8n_rpc
        for status,headers in ((200,{"content-type":"application/json","mcp-session-id":"unexpected"}),(401,{"content-type":"application/json"})):
            async def origin(request):
                return httpx.Response(status,headers=headers,json={"jsonrpc":"2.0","id":1,"result":{}})
            async with httpx.AsyncClient(transport=httpx.MockTransport(origin),trust_env=False) as c:
                with self.assertRaises((ValueError,httpx.HTTPStatusError)):await n8n_rpc(c,"tools/list",{},1)

    async def test_modern_reject_incomplete_identity_and_wrong_id(self):
        from gateway import n8n_rpc,N8N_MAX_RESPONSE
        base={"resultType":"complete","_meta":{"io.modelcontextprotocol/serverInfo":{"name":"n8n MCP Server"}}}
        outcomes=[({**base,"resultType":"input_required"},1),({**base,"_meta":{}},1),(base,2),(base,True)]
        for result,idx in outcomes:
            async def origin(request):return httpx.Response(200,json={"jsonrpc":"2.0","id":idx,"result":result})
            async with httpx.AsyncClient(transport=httpx.MockTransport(origin),trust_env=False) as c:
                with self.assertRaises(ValueError):await n8n_rpc(c,"tools/list",{},1)
        async def sse(request):return httpx.Response(200,headers={"Content-Type":"text/event-stream"},content=b"data: {}\n\n")
        async with httpx.AsyncClient(transport=httpx.MockTransport(sse),trust_env=False) as c:
            with self.assertRaises(ValueError):await n8n_rpc(c,"tools/list",{},1)
        async def oversize(request):return httpx.Response(200,headers={"Content-Type":"application/json"},content=b"x"*(N8N_MAX_RESPONSE+1))
        async with httpx.AsyncClient(transport=httpx.MockTransport(oversize),trust_env=False) as c:
            with self.assertRaises(ValueError):await n8n_rpc(c,"tools/list",{},1)


class HomeAssistantAdministrationTests(unittest.TestCase):
    def test_scoped_log_arguments(self):
        from gateway import ha_args
        self.assertEqual(ha_args("ha_get_logs",{"slug":"local_test"}),{"source":"supervisor","slug":"local_test","limit":100})
        for bad in ({},{"slug":"../config"},{"slug":"x","source":"system"},{"slug":"x","search":"secret"},{"slug":"x","limit":251},{"slug":"x","limit":True}):
            with self.subTest(bad=bad),self.assertRaises(PermissionError):ha_args("ha_get_logs",bad)
    def test_log_projection_only_fixed_categories(self):
        from gateway import ha_project_result,types
        raw={"success":True,"log":"WARNING secret=DO_NOT_LEAK\nERROR timeout DO_NOT_LEAK\n401 invalid credentials\nTraceback no space left","url":"DO_NOT_LEAK"}
        # Serialized raw text and structured content must both be discarded.
        r=types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(raw))],structuredContent=raw)
        x=ha_project_result("ha_get_logs",r)
        self.assertTrue(x.structuredContent["success"]);self.assertNotIn("DO_NOT_LEAK",x.model_dump_json())
        self.assertEqual(x.structuredContent["categories"],{"authentication":1,"network":1,"storage":1,"dependency":0,"process":1,"warning":1})
        self.assertEqual(x.structuredContent["lines_scanned"],4);self.assertTrue(x.structuredContent["raw_log_omitted"])
        self.assertTrue(ha_project_result("ha_get_logs",types.CallToolResult(content=[types.TextContent(type="text",text="not-json")])).isError)
    def test_exact_lifecycle_grants_and_schema(self):
        from gateway import ha_args,ha_advertised_tool,validate_ha_grants,types
        route={"tools":["ha_manage_app"],"app_lifecycle":{"local_owned_app":["start"],"local_second_app":["restart"]}}
        validate_ha_grants(route)
        self.assertEqual(ha_args("ha_manage_app",{"slug":"local_owned_app","action":"start"},route),{"slug":"local_owned_app","action":"start"})
        for bad in ({"slug":"local_owned_app","action":"restart"},{"slug":"local_second_app","action":"start"},{"slug":"other","action":"start"},{"slug":"local_owned_app","action":"start","options":{}},{"slug":"local_owned_app","action":"uninstall"},{"slug":"local_owned_app","path":"/"}):
            with self.subTest(bad=bad),self.assertRaises(PermissionError):ha_args("ha_manage_app",bad,route)
        for bad_route in ({"tools":["ha_manage_app"]},{"tools":["ha_manage_app"],"app_lifecycle":{"*":["start"]}},{"tools":["ha_manage_app"],"app_lifecycle":{"local_mcp_universal":["restart"]}},{"tools":["ha_manage_app"],"app_lifecycle":{"a0d7b954_ssh":["restart"]}},{"tools":["ha_get_logs"],"app_lifecycle":{"app":["start"]}},{"tools":["ha_manage_app"],"app_lifecycle":{"app":["uninstall"]}}):
            with self.subTest(route=bad_route),self.assertRaises(ValueError):validate_ha_grants(bad_route)
        t=types.Tool(name="ha_manage_app",description="native arbitrary proxy",inputSchema={"type":"object"})
        schema=ha_advertised_tool(t,route).inputSchema
        from jsonschema import Draft202012Validator
        v=Draft202012Validator(schema)
        self.assertTrue(v.is_valid({"slug":"local_owned_app","action":"start"}))
        self.assertFalse(v.is_valid({"slug":"local_owned_app","action":"restart"}))
        self.assertFalse(v.is_valid({"slug":"local_owned_app","action":"start","options":{}}))
    def test_check_updates_derived_only_from_update_and_scoped(self):
        from gateway import ha_args,ha_advertised_tool,validate_ha_grants,types
        route={"tools":["ha_manage_app"],"app_lifecycle":{"app_one":["update"],"app_two":["start"]}}
        validate_ha_grants(route)
        target={"slug":"app_one","action":"check_updates"}
        self.assertEqual(ha_args("ha_manage_app",target,route),target)
        for bad in ({"slug":"app_two","action":"check_updates"},{"slug":"other","action":"check_updates"},
                    {"action":"check_updates"},{**target,"options":{}},{"slug":"local_mcp_universal","action":"check_updates"}):
            with self.assertRaises(PermissionError):ha_args("ha_manage_app",bad,route)
        from jsonschema import Draft202012Validator
        schema=ha_advertised_tool(types.Tool(name="ha_manage_app",inputSchema={"type":"object"}),route).inputSchema
        self.assertTrue(Draft202012Validator(schema).is_valid(target))
        self.assertFalse(Draft202012Validator(schema).is_valid({"slug":"app_two","action":"check_updates"}))

    def test_check_updates_and_no_update_use_native_contract(self):
        import asyncio
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from gateway import ha_lifecycle_call,types
        def result(data):
            return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))],structuredContent=data)
        available={"ha_manage_app":SimpleNamespace(inputSchema={"type":"object","properties":{"action":{"type":"string"},"slug":{"type":"string"}},"required":["action"],"additionalProperties":False}),
                   "ha_get_app":SimpleNamespace(inputSchema={"type":"object","properties":{"slug":{"type":"string"}},"required":["slug"],"additionalProperties":False})}
        row={"success":True,"addon":{"slug":"app_one","version":"0.1.0-dev.140","version_latest":"0.1.0-dev.141","update_available":True,"options":{"private":"DO_NOT_LEAK"}}}
        async def check():
            client=SimpleNamespace(call_tool=AsyncMock(side_effect=[result({"success":True,"data":"DO_NOT_LEAK"}),result(row)]))
            outcome=await ha_lifecycle_call(client,available,{"slug":"app_one","action":"check_updates"},"credential-value")
            self.assertEqual(outcome.structuredContent["status"],"checked")
            self.assertTrue(outcome.structuredContent["update_available"])
            self.assertNotIn("DO_NOT_LEAK",outcome.model_dump_json())
            self.assertEqual(client.call_tool.call_args_list[0].args,("ha_manage_app",{"action":"check_updates"}))
            self.assertEqual(client.call_tool.call_args_list[0].kwargs["read_timeout_seconds"].total_seconds(),330)
            self.assertEqual(client.call_tool.call_args_list[1].args,("ha_get_app",{"slug":"app_one"}))
            row["addon"].update(version_latest="0.1.0-dev.140",update_available=False)
            client.call_tool=AsyncMock(return_value=result(row))
            outcome=await ha_lifecycle_call(client,available,{"slug":"app_one","action":"update"},"credential-value")
            self.assertEqual(outcome.structuredContent["status"],"no_update_available")
            self.assertFalse(outcome.structuredContent["request_accepted"])
            client.call_tool.assert_awaited_once()
            row["addon"].update(version_latest="0.1.0-dev.141",update_available=True)
            client.call_tool=AsyncMock(side_effect=[result(row),result({"success":True})])
            outcome=await ha_lifecycle_call(client,available,{"slug":"app_one","action":"update"},"credential-value")
            self.assertTrue(outcome.structuredContent["verification_required"])
            self.assertEqual(client.call_tool.call_args_list[1].args,("ha_manage_app",{"slug":"app_one","action":"update"}))
            row["addon"]["slug"]="app_other"
            client.call_tool=AsyncMock(return_value=result(row))
            outcome=await ha_lifecycle_call(client,available,{"slug":"app_one","action":"update"},"credential-value")
            self.assertTrue(outcome.isError)
            client.call_tool.assert_awaited_once()
            row["addon"]["slug"]="app_one"
            row["success"]=False
            client.call_tool=AsyncMock(return_value=result(row))
            outcome=await ha_lifecycle_call(client,available,{"slug":"app_one","action":"update"},"credential-value")
            self.assertTrue(outcome.isError)
            client.call_tool.assert_awaited_once()
            row["success"]=True
            client.call_tool=AsyncMock(side_effect=[result(row),TimeoutError("unknown outcome")])
            outcome=await ha_lifecycle_call(client,available,{"slug":"app_one","action":"update"},"credential-value")
            self.assertTrue(outcome.isError)
            self.assertEqual(client.call_tool.await_count,2)
            self.assertEqual(client.call_tool.call_args_list[1].kwargs["read_timeout_seconds"].total_seconds(),1830)
        asyncio.run(check())

    def test_lifecycle_results_sanitize_and_do_not_claim_completion(self):
        from gateway import ha_project_result,types
        raw={"success":True,"options":{"secret":"DO_NOT_LEAK"},"message":"DO_NOT_LEAK"}
        r=ha_project_result("ha_manage_app",types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(raw))]))
        self.assertEqual(r.structuredContent,{"success":True,"request_accepted":True,"verification_required":True})
        self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())

class HomeAssistantParityTests(unittest.TestCase):
    def test_mixed_modes_fail_closed(self):
        from gateway import ha_args
        for tool,args in [
            ("ha_manage_updates",{"action":"install"}),
            ("ha_manage_backup",{"scope":"edits","action":"list"}),
            ("ha_manage_backup",{"scope":"snapshot","action":"restore"}),
            ("ha_manage_blueprints",{"action":"import","url":"https://example.invalid"}),
            ("ha_manage_energy_prefs",{"mode":"set"}),
            ("ha_manage_pipeline",{"action":"process","sentence":"turn on"}),
            ("ha_manage_theme",{"action":"set"}),
            ("ha_config_list_helpers",{"helper_type":"all"}),
            ("ha_config_list_helpers",{"helper_type":"input_text"}),
            ("ha_config_list_helpers",{"helper_type":"input_button","menu_choice":"create"}),
            ("ha_config_get_dashboard",{"list_only":False}),
            ("ha_get_integration",{"entry_id":"a"}),
            ("ha_get_integration",{"include_options":True}),
            ("ha_get_history",{"core_options":{"something":True}}),
            ("ha_get_system_health",{"include":"repairs,diagnostics"})]:
            with self.subTest(tool=tool,args=args),self.assertRaises(PermissionError):ha_args(tool,args)
        self.assertEqual(ha_args("ha_config_get_dashboard",{}),{"list_only":True})
        self.assertEqual(ha_args("ha_get_integration",{"limit":2}),{"limit":2,"include_options":False})
        self.assertEqual(ha_args("ha_get_history",{"entity_ids":"sensor.test"}),{"entity_ids":"sensor.test","minimal_response":True})
        self.assertEqual(ha_args("ha_manage_updates",{"action":"list"}),{"action":"list"})
    def test_schema_advertises_no_write_or_private_modes(self):
        from gateway import ha_advertised_tool,types
        tool=types.Tool(name="ha_manage_updates",description="native install",inputSchema={"type":"object","properties":{"action":{"type":"string","enum":["list","get","install"]},"confirm":{"type":"boolean"}},"required":["action"]})
        t=ha_advertised_tool(tool)
        self.assertEqual(t.inputSchema["properties"]["action"]["enum"],["list","get"]);self.assertNotIn("confirm",t.inputSchema["properties"]);self.assertNotIn("install",t.description);self.assertTrue(t.annotations.readOnlyHint)
    def test_no_raw_addon_or_integration_secrets(self):
        from gateway import ha_project_result,types
        for name,data in [("ha_get_app",{"success":True,"addon":{"name":"App","slug":"app","version":"1","options":{"api_key":"DO_NOT_LEAK"},"schema":[{"default":"DO_NOT_LEAK"}],"ingress_url":"DO_NOT_LEAK","ingress_entry":"DO_NOT_LEAK"}}),("ha_get_integration",{"success":True,"entries":[{"entry_id":"id","domain":"test","options":{"secret":"DO_NOT_LEAK"},"data":{"token":"DO_NOT_LEAK"}}]})]:
            for content in (types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))]),types.CallToolResult(content=[types.TextContent(type="text",text="DO_NOT_LEAK")],structuredContent=data)):
                out=ha_project_result(name,content);self.assertFalse(out.isError);self.assertNotIn("DO_NOT_LEAK",out.model_dump_json());self.assertTrue(out.structuredContent["success"])
        error=ha_project_result("ha_get_app",types.CallToolResult(content=[types.TextContent(type="text",text="DO_NOT_LEAK")],isError=True));self.assertNotIn("DO_NOT_LEAK",error.model_dump_json());self.assertTrue(error.isError)

class HomeAssistantConfigDiagnosticsTests(unittest.TestCase):
    def test_closed_schemas_and_fixed_arguments(self):
        from gateway import ha_args,ha_advertised_tool,HA_DIAG_SCHEMAS
        from jsonschema import Draft202012Validator
        cases=[
            ("ha_config_get_automation",{"entity_id":"automation.backup"},{"entity_id":"automation.backup","include_config":True}),
            ("ha_config_get_script",{"script_id":"script.cancel"},{"script_id":"../secret"}),
            ("ha_config_get_scene",{"limit":3},{"search_in_config":True}),
            ("ha_config_get_scene",{"scene_id":"scene.example"},{"scene_id":"http://example.com"}),
            ("ha_get_automation_traces",{"automation_id":"automation.backup","limit":3},{"automation_id":"automation.backup","run_id":"secret"}),
            ("ha_get_automation_traces",{"automation_id":"script.cancel"},{"automation_id":"sensor.example"}),
            ("ha_config_list_dashboard_resources",{"limit":3},{"include_content":True}),
        ]
        for name,good,bad in cases:
            with self.subTest(name=name,bad=bad):
                x=ha_advertised_tool(types.Tool(name=name,description="RAW",inputSchema={"type":"object"}))
                v=Draft202012Validator(x.inputSchema)
                self.assertTrue(v.is_valid(good))
                self.assertFalse(v.is_valid(bad))
                self.assertTrue(x.annotations.readOnlyHint)
                self.assertIsInstance(ha_args(name,good),dict)
                with self.assertRaises(PermissionError):ha_args(name,bad)
        self.assertEqual(ha_args("ha_get_automation_traces",{"automation_id":"script.cancel"}),{"entity_id":"script.cancel","detailed":False})
        # Exact newer MCP schema has entity_id, not automation_id/deduplicate.
        native={"type":"object","properties":{"entity_id":{"type":"string"},"detailed":{"type":"boolean"},"limit":{"type":"integer"},"offset":{"type":"integer"},"order":{"enum":["newest","oldest"]}},"additionalProperties":False}
        self.assertTrue(Draft202012Validator(native).is_valid(ha_args("ha_get_automation_traces",{"automation_id":"automation.backup","limit":2})))
        self.assertEqual(ha_args("ha_config_list_dashboard_resources",{}),{"include_hash":False,"include_content":False})
        self.assertEqual(ha_args("ha_config_get_scene",{}),{"search_in_config":False})
    def test_project_config_diagnostics(self):
        from gateway import ha_project_result
        raw={"success":True,"automation_id":"automation.backup","config_hash":"a"*64,"validation":None,
             "config":{"alias":"DO_NOT_LEAK","description":"DO_NOT_LEAK","mode":"single","triggers":[{"trigger":"time","at":"DO_NOT_LEAK"}],"conditions":[],
                       "actions":[{"action":"notify.example","target":{"entity_id":"light.test"},"data":{"message":"DO_NOT_LEAK","entity_id":"sensor.do_not_expose"}},{"choose":[{"sequence":[{"target":{"entity_id":"switch.test"}}]}]}]},
             "entity":{"options":{"secret":"DO_NOT_LEAK"}}}
        out=ha_project_result("ha_config_get_automation",types.CallToolResult(structuredContent=raw,content=[types.TextContent(type="text",text="DO_NOT_LEAK")]))
        self.assertFalse(out.isError);self.assertNotIn("DO_NOT_LEAK",out.model_dump_json());self.assertNotIn("sensor.do_not_expose",out.model_dump_json())
        self.assertEqual(out.structuredContent["entity_ids"],["light.test","switch.test"])
        self.assertEqual(out.structuredContent["action_count"],2);self.assertEqual(out.structuredContent["trigger_count"],1)
        fixtures=[
            ("ha_config_get_script",{"success":True,"script_id":"script.test","config":{"sequence":[{"data":{"password":"DO_NOT_LEAK"}}],"mode":"queued"}}, "action_count"),
            ("ha_config_get_scene",{"success":True,"scene_id":"scene.test","config":{"entities":{"light.test":{"state":"DO_NOT_LEAK"}}}},"entity_ids"),
            ("ha_config_get_scene",{"success":True,"scenes":[{"entity_id":"scene.test","scene_id":"test","config_available":True,"name":"DO_NOT_LEAK"}]},"scenes"),
            ("ha_get_automation_traces",{"success":True,"traces":[{"run_id":"1234","state":"stopped","last_step":"action/0","timestamp":{"start":"2026-12-24T12:00:00+00:00"},"script_execution":"finished","trigger":"DO_NOT_LEAK","variables":{"key":"DO_NOT_LEAK"}}]},"traces"),
            ("ha_config_list_dashboard_resources",{"success":True,"resources":[{"id":"abc","url":"https://DO_NOT_LEAK","_content":"DO_NOT_LEAK","type":"module"}]},"resources"),
        ]
        for name,data,key in fixtures:
            with self.subTest(name=name):
                x=ha_project_result(name,types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))]))
                self.assertFalse(x.isError);self.assertIn(key,x.structuredContent);self.assertNotIn("DO_NOT_LEAK",x.model_dump_json())
    def test_malformed_and_error_fail_closed(self):
        from gateway import ha_project_result,HA_DIAG_SCHEMAS
        for name in HA_DIAG_SCHEMAS:
            for data in ({"success":False,"error":"DO_NOT_LEAK"},{"success":True,"unexpected":"DO_NOT_LEAK"}):
                r=ha_project_result(name,types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))]))
                self.assertTrue(r.isError);self.assertNotIn("DO_NOT_LEAK",r.model_dump_json())

class CatalogIndexTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_flight_expiry_binding_and_refresh(self):
        import gateway
        from unittest.mock import AsyncMock
        now=[0.]
        index=gateway.CatalogIndex(clock=lambda:now[0])
        tool=types.Tool(name="forja_projects_list",description="catalog fixture",inputSchema={"type":"object"})
        fetch=AsyncMock(return_value={tool.name:tool})
        key=("Muse","forja")
        results=await asyncio.gather(*(index.get(key,"route-a",fetch) for _ in range(8)))
        self.assertEqual(fetch.await_count,1)
        self.assertEqual([set(x) for x in results],[{tool.name}]*8)
        # Mutable consumer copies cannot corrupt cached schema.
        results[1][tool.name].inputSchema["type"]="array"
        self.assertEqual((await index.get(key,"route-a",fetch))[tool.name].inputSchema["type"],"object")
        await index.get(key,"route-b",fetch)
        self.assertEqual(fetch.await_count,2)
        now[0]+=gateway.CATALOG_TTL+1
        await index.get(key,"route-b",fetch)
        self.assertEqual(fetch.await_count,3)
        await index.get(key,"route-b",fetch,fresh=True)
        self.assertEqual(fetch.await_count,4)
        fetch.side_effect=ValueError("unavailable")
        with self.assertRaises(ValueError):await index.get(key,"route-b",fetch,fresh=True)
        self.assertNotIn(key,index.cache)
        with self.assertRaises(ValueError):await index.get(key,"route-b",fetch)

    async def test_persist_only_allowlisted_names_and_reload_not_authority(self):
        import gateway, os, stat
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);path.chmod(0o700)
            document=types.Tool(name="publisher_info",description="sensitive-fixture-not-stored",
                                inputSchema={"type":"object","default":"private-fixture"})
            mock=AsyncMock(return_value={document.name:document})
            c=gateway.CatalogIndex(path)
            await c.get(("Dot","publisher"),"binding-fixture",mock)
            idx=path/gateway.CATALOG_FILE
            self.assertEqual(stat.S_IMODE(idx.stat().st_mode),0o600)
            payload=json.loads(idx.read_text())
            self.assertEqual(payload,{"version":1,"entries":[{"agent":"Dot","service":"publisher","names":["publisher_info"]}]})
            revived=gateway.CatalogIndex(path)
            self.assertEqual(revived.index,c.index)
            self.assertFalse(revived.cache)
            await revived.get(("Dot","publisher"),"binding-fixture",mock)
            self.assertEqual(mock.await_count,2)
            bad=types.Tool(name="publisher_unlisted",inputSchema={"type":"object"})
            mock.return_value={bad.name:bad}
            with self.assertRaises(ValueError):await revived.get(("Dot","publisher"),"binding-fixture",mock,fresh=True)
            self.assertFalse(revived.cache)

    async def test_broker_rechecks_route_before_cache_and_direct_call(self):
        import gateway
        from manual_access import ManualPolicy,DEFAULTS,BLOCKED,READ
        from copy import deepcopy
        from unittest.mock import AsyncMock
        route={"url":"http://100.64.42.1:8776/mcp","header":"Tailnet",
               "tools":["publisher_info","publisher_prepare"]}
        ident={n:{"sha256":hashlib.sha256(n.encode()).hexdigest(),"routes":{"publisher":route}}
               for n in ("Dot","Muse")}
        modes=deepcopy(DEFAULTS);modes["muse"]["publisher"]=READ
        broker=Broker({"identities":ident},manual_policy=ManualPolicy(modes))
        info=types.Tool(name="publisher_info",inputSchema={"type":"object"})
        tool=types.CallToolResult(content=[types.TextContent(type="text",text="ok")])
        stamp=gateway.principal.set("Muse")
        try:
            with patch.object(broker,"request",AsyncMock(return_value={"publisher_info":info})) as mock:
                await broker.discover("publisher")
                await broker.discover("publisher")
                self.assertEqual(mock.await_count,1)
                modes["muse"]["publisher"]=BLOCKED
                broker.manual_policy=ManualPolicy(modes)
                with self.assertRaises(PermissionError):await broker.discover("publisher")
                self.assertEqual(mock.await_count,1)
            modes["muse"]["publisher"]=READ
            broker.manual_policy=ManualPolicy(modes)
            with patch.object(broker.catalog,"get",AsyncMock(side_effect=AssertionError("direct call must not discover"))):
                with patch.object(broker,"request",AsyncMock(return_value=tool)) as mock:
                    self.assertFalse((await broker.invoke("publisher","publisher_info",{})).isError)
                    mock.assert_awaited_once_with("publisher","publisher_info",{})
        finally:gateway.principal.reset(stamp)

class PrivilegedOpsMCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_transport_authenticated_request_no_model_approval(self):
        from owner_operations import OwnerOperations
        from operation_coordinator import Coordinator
        from test_owner_operations import PROFILE,Source,Recipient,FIXTURE
        with tempfile.TemporaryDirectory() as td:
            claude_token='claude-operator-fixture-token-'+'y'*40
            cfg={'allowed_hosts':['testserver'],'identities':{'Dot':{'sha256':DIGEST,'routes':{}},'Claude':{'sha256':hashlib.sha256(claude_token.encode()).hexdigest(),'routes':{}}}}
            b=Broker(cfg);store=OwnerOperations(td);self.addCleanup(store.close);src=Source();dst=Recipient()
            b.operator_controller=Coordinator(store,[PROFILE],allowed=lambda agent,*_:agent in ('Dot','Claude'),source_adapters={PROFILE.source_peer:src},recipient_adapters={PROFILE.recipient_peer:dst})
            app=make_app(cfg,broker=b)
            async with app.app.router.lifespan_context(app.app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as c:
                    async def call(name,args,token=TOKEN):
                        r=await c.post('/mcp',headers={'Authorization':'Bearer '+token,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'},json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}})
                        self.assertEqual(r.status_code,200);data=r.json()['result'];return json.loads(data['content'][0]['text']) if not data.get('isError') else {'error':True}
                    async def op(n,a,token=TOKEN):return await call('executar_ferramenta',{'name':'painel.'+n,'arguments':a},token)
                    catalog=await call('localizar_ferramentas',{'query':'painel @names','limit':50})
                    self.assertEqual({x['name'] for x in catalog['tools']},{'painel.listar_perfis','painel.solicitar_operacao','painel.status_operacao','painel.executar_operacao'})
                    self.assertEqual((await op('listar_perfis',{}))['profiles'],[{'profile':PROFILE.name,'kind':'secret_transfer'}])
                    args={'tipo':'secret_transfer','perfil':PROFILE.name,'detalhe':'initial'}
                    self.assertTrue((await op('solicitar_operacao',{**args,'agent':'Claude'}))['error'])
                    p=await op('solicitar_operacao',args);rid=p['solicitacao_id'];self.assertEqual(p['status'],'pending')
                    self.assertEqual((await op('status_operacao',{'solicitacao_id':rid},claude_token))['status'],'unknown')
                    self.assertTrue((await op('executar_operacao',{'solicitacao_id':rid}))['error'])
                    self.assertTrue((await op('aprovar_operacao',{'solicitacao_id':rid}))['error'])
                    self.assertNotIn('seal',src.calls)
                    # Simulated owner-only action (real Ingress tests separate).
                    b.operator_controller.decide('a'*32,rid,'approve',b.operator_controller.owner_revision(rid))
                    self.assertTrue((await op('executar_operacao',{'solicitacao_id':rid},claude_token))['error'])
                    result=await op('executar_operacao',{'solicitacao_id':rid});self.assertEqual(result['status'],'verified');self.assertNotIn(FIXTURE.decode(),str(result))
                    self.assertTrue((await op('executar_operacao',{'solicitacao_id':rid}))['error'])
                    self.assertEqual(dst.options['source_token'],FIXTURE)
