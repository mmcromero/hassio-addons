import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import AsyncExitStack
import httpx
from gateway import Broker,make_app,principal
from manual_access import ManualPolicy,DEFAULTS,READ,WRITE,ADMIN,BLOCKED
from ssh_raspberry_adapter import RPI_SSH,RPI_URL,RPI_READ,RPI_WRITE,validate_rpi_route
from ha_app_policy import protected,app_args
AGENTS=("Dot","Claude","Muse","Antigravity")
def config(path):
    return {"allowed_hosts":["testserver"],"identities":{a:{"sha256":hashlib.sha256((a[0]*43).encode()).hexdigest(),"routes":{}} for a in AGENTS},
            "shared_routes":{"ssh_raspberry":{"url":RPI_URL,"header":"Authorization","credential_file":str(path),"tools":sorted(RPI_SSH)}}}
class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_modes_and_parity(self):
        for mode in (BLOCKED,READ,WRITE,ADMIN):
            opts=copy.deepcopy(DEFAULTS)
            for agent in AGENTS:opts[agent.lower()]["ssh_raspberry"]=mode
            b=Broker(config("/protected/key"),manual_policy=ManualPolicy(opts))
            for agent in AGENTS:
                tok=principal.set(agent)
                try:
                    if mode==BLOCKED:
                        with self.assertRaises(PermissionError):await b.request("ssh_raspberry")
                    else:
                        cat=await b.request("ssh_raspberry");self.assertEqual(set(cat),RPI_SSH)
                        props=cat["ssh_execute"].inputSchema["properties"]["command"]
                        if mode==ADMIN:self.assertNotIn("enum",props)
                        else:self.assertEqual(set(props["enum"]),RPI_READ | (RPI_WRITE if mode==WRITE else set()))
                    self.assertFalse(b.manual_policy.ssh_admin(agent)) # Forja remains separate
                finally:principal.reset(tok)
    async def test_real_mcp_gateway_entrypoint(self):
        calls=[];real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"service.key";p.write_text("s"*43);p.chmod(0o640)
            cfg=config(p);opts=copy.deepcopy(DEFAULTS);opts["dot"]["ssh_raspberry"]=ADMIN;opts["claude"]["ssh_raspberry"]=WRITE;opts["muse"]["ssh_raspberry"]=READ
            app=make_app(cfg,Broker(cfg,manual_policy=ManualPolicy(opts)))
            def upstream(r):
                self.assertEqual(str(r.url),RPI_URL);self.assertEqual(r.headers["Authorization"],"Bearer "+"s"*43)
                b=json.loads(r.content);calls.append(b)
                return httpx.Response(200,json={"ok":True,"result":{"target":"raspberry-ha","mode":b["mode"]}})
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(app.app.router.lifespan_context(app.app))
                cli=await stack.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
                async def call(agent,tool,args,name="executar_ferramenta"):
                    raw={"name":"ssh_raspberry."+tool,"arguments":args} if name=="executar_ferramenta" else args
                    r=await cli.post("/mcp",headers={"Authorization":"Bearer "+agent[0]*43,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"},json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":raw}})
                    return r.json()["result"]
                with patch("ssh_raspberry_adapter.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.MockTransport(upstream),**kw)):
                    self.assertIn("ssh_raspberry.ssh_execute",str(await call("Claude","",{"query":"ssh raspberry","limit":8},"localizar_ferramentas")))
                    self.assertFalse((await call("Dot","ssh_execute",{"session_id":"fixture","command":"printf admin"})).get("isError"))
                    self.assertEqual(calls[-1]["mode"],ADMIN)
                    self.assertFalse((await call("Claude","ssh_execute",{"session_id":"fixture","command":"ha store reload"})).get("isError"));self.assertEqual(calls[-1]["mode"],WRITE)
                    self.assertFalse((await call("Muse","ssh_execute",{"session_id":"fixture","command":"hostname"})).get("isError"));self.assertEqual(calls[-1]["mode"],READ)
                    n=len(calls)
                    for agent,tool,args in (("Muse","ssh_execute",{"session_id":"fixture","command":"ha store reload"}),("Antigravity","ssh_connect",{}),("Claude","ssh_connect",{"host":"192.168.0.10"}),("Claude","lease_enable",{})):
                        self.assertTrue((await call(agent,tool,args)).get("isError"))
                    self.assertEqual(len(calls),n)
    async def test_recheck_does_not_trust_equal_route_when_selected_mode_changes(self):
        opts=copy.deepcopy(DEFAULTS);opts["dot"]["ssh_raspberry"]=ADMIN
        b=Broker(config("/key"),manual_policy=ManualPolicy(opts));t=principal.set("Dot")
        async def mock(actor,route,mode,tool,args,recheck):
            self.assertEqual(mode,ADMIN)
            updated=copy.deepcopy(opts);updated["dot"]["ssh_raspberry"]=READ
            b.manual_policy=ManualPolicy(updated)
            self.assertEqual(b.route("ssh_raspberry",tool),route)
            recheck()
        try:
            with patch("gateway.raspberry_request",mock):
                with self.assertRaises(PermissionError):await b.request("ssh_raspberry","ssh_execute",{"session_id":"fixture","command":"printf admin"})
        finally:principal.reset(t)
    def test_protected_infrastructure_and_exact_route(self):
        self.assertTrue(protected("45c28620_ssh_mcp_raspberry"))
        with self.assertRaises(PermissionError):app_args({"slug":"45c28620_ssh_mcp_raspberry","action":"configure","confirmed":True,"options":{"admin_access":True}},[])
        route=config("/key")["shared_routes"]["ssh_raspberry"]
        validate_rpi_route(route)
        for bad in ({**route,"url":"http://45c28620-ssh-mcp:8791/v1/operation"},{**route,"url":RPI_URL+"?x=1"},{**route,"host":"172.30.32.1"}):
            with self.assertRaises(ValueError):validate_rpi_route(bad)
    def test_future_agent_mode(self):
        opts=copy.deepcopy(DEFAULTS);opts["agent_modes"]=["Future|ssh_raspberry|administracao"]
        p=ManualPolicy(opts);self.assertTrue(p.ssh_admin("Future","ssh_raspberry"));self.assertFalse(p.ssh_admin("Future"));self.assertEqual(p.mode("Future","ssh_raspberry"),WRITE)
