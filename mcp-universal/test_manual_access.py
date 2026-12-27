import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from contextlib import AsyncExitStack
from unittest.mock import patch

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from gateway import (Broker, make_app, principal, ATLAS_URL, ATLAS,
                     ATLAS_PANEL_READ, ATLAS_PANEL_WRITE, MANUAL_READ_TOOLS,
                     SERVICES, SSH_COMMANDS, SSH_READ_COMMANDS, RouteUnavailable)
from manual_access import ManualPolicy, DEFAULTS, BLOCKED, READ, WRITE


def digest(s):return hashlib.sha256(s.encode()).hexdigest()
DOT="D"*43
MUSE="M"*43
CLAUDE="C"*43
FUTURE="Q"*43


def modes(agent=None,service=None,mode=None):
    o=copy.deepcopy(DEFAULTS)
    if agent is not None:o[agent][service]=mode
    return ManualPolicy(o)


def cfg(key):
    return {"allowed_hosts":["testserver"],"identities":{
        "Dot":{"sha256":digest(DOT),"routes":{"atlas":{"url":ATLAS_URL,"header":"Authorization","credential_file":str(key),
              "tools":["awfah-pages-wp-get-page"]}}},
        "Muse":{"sha256":digest(MUSE),"routes":{}},
        "Claude":{"sha256":digest(CLAUDE),"routes":{}},
        "Future":{"sha256":digest(FUTURE),"routes":{}},
    }}


class ManualAccessTests(unittest.IsolatedAsyncioTestCase):
    def test_defaults_and_validation_fail_closed(self):
        policy=modes()
        self.assertEqual(policy.mode("Dot","atlas"),READ)
        self.assertEqual(policy.mode("Muse","atlas"),BLOCKED)
        self.assertEqual(policy.mode("Future","memoria"),BLOCKED)
        self.assertEqual(policy.mode("Muse","unknown"),BLOCKED)
        for bad in ({}, {"muse":{}}, None,
                    dict(DEFAULTS,unknown={}), dict(DEFAULTS,dot=dict(DEFAULTS["dot"],n8n="unknown")),
                    dict(DEFAULTS,muse=dict(DEFAULTS["muse"],atlas=True)),
                    dict(DEFAULTS,muse=dict(DEFAULTS["muse"],ssh="unrestricted"))):
            with self.assertRaises(ValueError):ManualPolicy(bad)

    def test_complete_panel_independent_of_route_availability(self):
        config=json.loads(Path(__file__).with_name("config.example.json").read_text())
        config["identities"]["Muse"]={"sha256":digest(MUSE),"routes":{}}
        config["identities"]["Antigravity"]={"sha256":digest("A"*43),"routes":{}}
        for who in ("Claude","Muse","Antigravity"):
            for service in ("editorial","publisher","ssh","n8n"):
                opt=copy.deepcopy(DEFAULTS)
                opt[who.lower()][service]=READ
                b=Broker(config,manual_policy=ManualPolicy(opt))
                t=principal.set(who)
                try:
                    if service in ("publisher","n8n","ssh"):
                        expected=MANUAL_READ_TOOLS[service] if service=="n8n" else set(config["identities"]["Dot"]["routes"][service]["tools"]) & MANUAL_READ_TOOLS[service]
                        self.assertEqual(set(b.route(service)["tools"]),expected)
                    elif service not in config["identities"][who]["routes"]:
                        with self.assertRaises(RouteUnavailable):b.route(service)
                    else:self.assertTrue(b.route(service)["tools"])
                finally:principal.reset(t)
                opt[who.lower()][service]=WRITE
                ManualPolicy(opt)
            t=principal.set(who)
            try:
                b=Broker(config,manual_policy=modes())
                for service in ("publisher","ssh","n8n"):
                    with self.assertRaises(PermissionError):b.route(service)
            finally:principal.reset(t)

    def test_explicit_read_classification(self):
        self.assertEqual(set(MANUAL_READ_TOOLS),set(SERVICES))
        for service,tools in MANUAL_READ_TOOLS.items():
            self.assertTrue(set(tools)<=SERVICES[service])
        self.assertNotIn("criar_nota",MANUAL_READ_TOOLS["memoria"])
        self.assertNotIn("ha_manage_app",MANUAL_READ_TOOLS["ha"])
        self.assertNotIn("forja_job_start",MANUAL_READ_TOOLS["forja"])
        self.assertNotIn("enviar_para_revisao",MANUAL_READ_TOOLS["editorial"])
        self.assertNotIn("publisher_ingest",MANUAL_READ_TOOLS["publisher"])
        self.assertEqual(len(MANUAL_READ_TOOLS["n8n"]),30)
        self.assertEqual(len(SERVICES["n8n"]),57)
        self.assertNotIn("test_workflow",MANUAL_READ_TOOLS["n8n"])
        self.assertNotIn("publish_workflow",MANUAL_READ_TOOLS["n8n"])
        self.assertNotIn("verify_agent_mcp_server",MANUAL_READ_TOOLS["n8n"])
        self.assertEqual(SSH_COMMANDS-SSH_READ_COMMANDS,{"publisher-upgrade"})
        self.assertFalse(ATLAS_PANEL_READ & ATLAS_PANEL_WRITE)
        for name in ("awfah-snippets-save-snippet","awfah-options-update-option",
                     "awfah-users-set-user-role","awfah-rest-api-run-api-function",
                     "awfah-store-wc-create-refund","awfah-pages-wp-delete-page"):
            self.assertNotIn(name,ATLAS_PANEL_WRITE)

    def test_manual_mode_preserves_baseline_and_does_not_change_route_binding(self):
        c=cfg(Path("/private/key"));before=json.dumps(c,sort_keys=True)
        b=Broker(c,manual_policy=modes())
        t=principal.set("Dot")
        try:
            self.assertIn("awfah-pages-wp-get-page",b.route("atlas")["tools"])
            self.assertTrue(set(b.route("atlas")["tools"]) <= MANUAL_READ_TOOLS["atlas"])
            with self.assertRaises(PermissionError):b.route("atlas","awfah-pages-wp-add-page")
        finally:principal.reset(t)
        for agent in ("Muse","Claude","Future"):
            t=principal.set(agent)
            try:
                with self.assertRaises(PermissionError):b.route("atlas")
            finally:principal.reset(t)
        b=Broker(c,manual_policy=modes("muse","atlas",WRITE))
        t=principal.set("Muse")
        try:
            self.assertIn("awfah-pages-wp-update-page",b.route("atlas")["tools"])
            self.assertEqual(b.route("atlas")["credential_file"],"/private/key")
        finally:principal.reset(t)
        self.assertEqual(json.dumps(c,sort_keys=True),before)
        t=principal.set("Dot")
        try:
            self.assertNotIn("awfah-pages-wp-update-page",b.route("atlas")["tools"])
        finally:principal.reset(t)

    def test_supervisor_owner_grants_are_exact_and_do_not_change_other_identity(self):
        from atlas_policy import atlas_write_grant_digest
        from gateway import HA_BASELINE_35
        c=json.loads(Path(__file__).with_name("config.example.json").read_text())
        routes=c["identities"]["Dot"]["routes"]
        routes["atlas"]["tools"]=sorted(ATLAS)
        routes["ha"]["tools"]=sorted(HA_BASELINE_35)
        routes["ha"]["app_lifecycle"]={"45c28620_portal_governanca":["restart"]}
        c["identities"]["Muse"]={"sha256":digest(MUSE),"routes":{"ha":copy.deepcopy(routes["ha"])}}
        opts=copy.deepcopy(DEFAULTS)
        opts["dot"]["atlas"]=WRITE
        opts["muse"]["atlas"]=WRITE
        name="awfah-pages-wp-delete-page"
        h=atlas_write_grant_digest({"id":1})
        opts["owner_grants"]=["atlas|"+name+"|"+h,"ha_event|ha_call_event|fixture_manual_event"]
        policy=ManualPolicy(opts)
        self.assertFalse(policy.invalid_grants)
        b=Broker(c,manual_policy=policy)
        t=principal.set("Dot")
        try:
            self.assertIn(name,b.route("atlas")["tools"])
            self.assertEqual(b.route("atlas")["atlas_grants"][name],[h])
            self.assertIn("ha_call_event",b.route("ha")["tools"])
            self.assertEqual(b.route("ha")["event_types"],["fixture_manual_event"])
            opts["dot"]["ha"]=READ
            self.assertNotIn("ha_call_event",Broker(c,manual_policy=ManualPolicy(opts)).route("ha")["tools"])
            opts["dot"]["ha"]=WRITE
            opts["owner_grants"].append("ha_event|ha_call_event|state_changed")
            denied=Broker(c,manual_policy=ManualPolicy(opts))
            self.assertTrue(denied._panel_grants_invalid)
            self.assertNotIn(name,denied.route("atlas")["tools"])
            self.assertNotIn("ha_call_event",denied.route("ha")["tools"])
        finally:principal.reset(t)
        t=principal.set("Muse")
        try:
            self.assertNotIn(name,b.route("atlas")["tools"])
            self.assertNotIn("ha_call_event",b.route("ha")["tools"])
        finally:principal.reset(t)

    def test_atlas_extended_canonical_dot_only_and_grants(self):
        from atlas_policy import ATLAS_READ_CANDIDATE, ATLAS_READ_GRANT_REQUIRED, ATLAS_WRITE_ROUTINE, ATLAS_ROUTINE_GRANT_REQUIRED, ATLAS_ROUTINE_DEFAULT, atlas_write_grant_digest
        c=json.loads(Path(__file__).with_name("config.example.json").read_text())
        canonical=c["identities"]["Dot"]["routes"]["atlas"]
        canonical["tools"]=sorted(ATLAS)
        c["identities"]["Muse"]={"sha256":digest(MUSE),"routes":{}}
        for mode in (READ,WRITE):
            b=Broker(c,manual_policy=modes("dot","atlas",mode))
            t=principal.set("Dot")
            try:
                route=b.route("atlas")
                self.assertTrue(route["atlas_extended"])
                self.assertTrue(ATLAS_READ_CANDIDATE-ATLAS_READ_GRANT_REQUIRED <= set(route["tools"]))
                self.assertFalse(ATLAS_READ_GRANT_REQUIRED & set(route["tools"]))
                if mode==READ:self.assertFalse(ATLAS_WRITE_ROUTINE & set(route["tools"]))
                else:
                    self.assertTrue(ATLAS_ROUTINE_DEFAULT <= set(route["tools"]))
                    self.assertFalse(ATLAS_ROUTINE_GRANT_REQUIRED & set(route["tools"]))
            finally:principal.reset(t)
        canonical["atlas_grants"]={"awfah-pages-wp-delete-page":[atlas_write_grant_digest({"id":1})]}
        b=Broker(c,manual_policy=modes("dot","atlas",WRITE))
        t=principal.set("Dot")
        try:self.assertIn("awfah-pages-wp-delete-page",b.route("atlas")["tools"])
        finally:principal.reset(t)
        b=Broker(c,manual_policy=modes("muse","atlas",READ))
        t=principal.set("Muse")
        try:
            route=b.route("atlas")
            self.assertTrue(route["atlas_extended"])
            self.assertTrue(ATLAS_READ_CANDIDATE-ATLAS_READ_GRANT_REQUIRED <= set(route["tools"]))
            self.assertNotIn("atlas_grants",route)
            self.assertFalse(ATLAS_WRITE_ROUTINE & set(route["tools"]))
        finally:principal.reset(t)

    def test_each_configured_service_read_mode_blocks_write(self):
        config=json.loads(Path(__file__).with_name("config.example.json").read_text())
        ha=config["identities"]["Dot"]["routes"]["ha"]
        ha["tools"].append("ha_manage_app");ha["app_lifecycle"]={"local_fixture_test":["restart"]}
        to_check={"editorial":"enviar_para_revisao","forja":"forja_job_start","ha":"ha_manage_app",
                  "publisher":"publisher_publish"}
        t=principal.set("Dot")
        try:
            b=Broker(config,manual_policy=modes())
            for service,tool in to_check.items():
                self.assertIn(tool,b.route(service)["tools"])
                read=Broker(config,manual_policy=modes("dot",service,READ))
                self.assertNotIn(tool,read.route(service)["tools"])
                with self.assertRaises(PermissionError):read.route(service,tool)
                blocked=Broker(config,manual_policy=modes("dot",service,BLOCKED))
                with self.assertRaises(PermissionError):blocked.route(service)
            self.assertEqual(b.mode("n8n"),READ)
        finally:principal.reset(t)

    async def test_ssh_mixed_tool_denies_upgrade_before_upstream_in_read_mode(self):
        config=json.loads(Path(__file__).with_name("config.example.json").read_text())
        b=Broker(config,manual_policy=modes("dot","ssh",READ))
        t=principal.set("Dot")
        try:
            with patch("gateway.atlas_credential",return_value="x"*43),patch("gateway.httpx.AsyncClient") as upstream:
                result=await b.invoke("ssh","ssh_execute",{"session_id":"fixture","command":"publisher-upgrade"})
                self.assertTrue(result.isError)
                upstream.assert_not_called()
        finally:principal.reset(t)

    async def test_ssh_logical_sessions_isolated_real_mcp_fixture(self):
        from gateway import SSH_URL
        calls=[]; raw="ssh_mcp@100.64.42.1:22"
        fixture=FastMCP("SSH",stateless_http=True,json_response=True,
            streamable_http_path="/mcp",transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                allowed_hosts=["45c28620-ssh-mcp:8791"],allowed_origins=[]))
        @fixture.tool()
        def ssh_connect(host:str,user:str,port:int)->str:
            calls.append(("connect",host,user,port));return "Connected, session_id: "+raw+" (Linux x86_64, /bin/bash, pkg=apt, sudo-n)"
        @fixture.tool()
        def ssh_execute(session_id:str,command:str)->str:
            calls.append(("execute",session_id,command));return "forja-01"
        @fixture.tool()
        def ssh_disconnect(session_id:str)->str:
            calls.append(("disconnect",session_id));return "Disconnected session "+raw
        @fixture.tool()
        def ssh_list_sessions()->str:return "raw sessions must not be exposed"
        up=fixture.streamable_http_app();real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"ssh.key";p.write_text("s"*43);p.chmod(0o640)
            config={"allowed_hosts":["testserver"],"identities":{
                "Dot":{"sha256":digest(DOT),"routes":{"ssh":{"url":SSH_URL,"header":"Authorization",
                    "credential_file":str(p),"host":"100.64.42.1","user":"ssh_mcp","port":22,"tools":list(SERVICES["ssh"])}}},
                "Muse":{"sha256":digest(MUSE),"routes":{}},"Claude":{"sha256":digest(CLAUDE),"routes":{}}}}
            options=copy.deepcopy(DEFAULTS);options["muse"]["ssh"]=READ
            app=make_app(config,Broker(config,manual_policy=ManualPolicy(options)))
            async with AsyncExitStack() as st:
                await st.enter_async_context(up.router.lifespan_context(up));await st.enter_async_context(app.app.router.lifespan_context(app.app))
                cli=await st.enter_async_context(real(transport=httpx.ASGITransport(app=app),base_url="http://testserver"))
                async def call(token,name,args):
                    r=await cli.post("/mcp",headers={"Authorization":"Bearer "+token,"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"},json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"executar_ferramenta","arguments":{"name":"ssh."+name,"arguments":args}}})
                    return r.json()["result"]
                with patch("gateway.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.ASGITransport(app=up),**kw)),patch("gateway.SSH_INTERVAL",0):
                    a=await call(DOT,"ssh_connect",{});self.assertFalse(a.get("isError"),a);d=a["content"][0]["text"].split(": ")[-1]
                    a=await call(MUSE,"ssh_connect",{});self.assertFalse(a.get("isError"),a);m=a["content"][0]["text"].split(": ")[-1]
                    self.assertNotEqual(d,m);self.assertNotIn(raw,(d,m))
                    self.assertTrue((await call(CLAUDE,"ssh_connect",{}))["isError"])
                    for spoof in (d,raw):
                        self.assertTrue((await call(MUSE,"ssh_execute",{"session_id":spoof,"command":"hostname"}))["isError"])
                        self.assertTrue((await call(MUSE,"ssh_disconnect",{"session_id":spoof}))["isError"])
                    self.assertTrue((await call(MUSE,"ssh_execute",{"session_id":m,"command":"publisher-upgrade"}))["isError"])
                    l=await call(MUSE,"ssh_list_sessions",{});self.assertIn(m,str(l));self.assertNotIn(d,str(l));self.assertNotIn(raw,str(l))
                    self.assertIn("forja-01",str(await call(MUSE,"ssh_execute",{"session_id":m,"command":"hostname"})))
                    self.assertFalse((await call(MUSE,"ssh_disconnect",{"session_id":m})).get("isError"))
                    self.assertTrue((await call(MUSE,"ssh_execute",{"session_id":m,"command":"hostname"}))["isError"])
                    self.assertIn("forja-01",str(await call(DOT,"ssh_execute",{"session_id":d,"command":"hostname"})))
                    self.assertFalse((await call(DOT,"ssh_disconnect",{"session_id":d})).get("isError"))
                    self.assertEqual(calls, [("connect","100.64.42.1","ssh_mcp",22),("execute",raw,"hostname"),("execute",raw,"hostname"),("disconnect",raw)])

    async def test_atlas_read_write_blocked_real_mcp_fixture(self):
        calls=[]
        upstream=FastMCP("Atlas",stateless_http=True,json_response=True,
            streamable_http_path="/wp-json/awfah_mcp/mcp",
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                allowed_hosts=["umdoislab.com.br"],allowed_origins=[]))
        @upstream.tool(name="awfah-pages-wp-get-page")
        def get_page(id:int):calls.append(("read",id));return {"id":id,"title":"fixture"}
        @upstream.tool(name="awfah-pages-wp-update-page")
        def update_page(id:int,title:str):calls.append(("write",id,title));return {"id":id,"title":title}
        @upstream.tool(name="awfah-snippets-save-snippet")
        def forbidden():calls.append(("forbidden",));return {"ok":True}
        up=upstream.streamable_http_app()
        real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"service.key";p.write_text("k"*64);p.chmod(0o640)
            config=cfg(p)
            async with up.router.lifespan_context(up):
                for mode in (BLOCKED,READ,WRITE,BLOCKED):
                    app=make_app(config,broker=Broker(config,manual_policy=modes("muse","atlas",mode)))
                    async with app.app.router.lifespan_context(app.app):
                        async with real(transport=httpx.ASGITransport(app=app),base_url="http://testserver") as client:
                            async def call(token,name,args):
                                r=await client.post("/mcp",headers={"Authorization":"Bearer "+token,
                                    "Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"},
                                    json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
                                return r.json()["result"]
                            with patch("gateway.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.ASGITransport(app=up),**kw)):
                                discovery=await call(MUSE,"localizar_ferramentas",{"query":"atlas page","limit":8})
                                write=await call(MUSE,"executar_ferramenta",{"name":"atlas.awfah-pages-wp-update-page","arguments":{"id":1,"title":"fixture"}})
                                read=await call(MUSE,"executar_ferramenta",{"name":"atlas.awfah-pages-wp-get-page","arguments":{"id":1}})
                                attempt=await call(MUSE,"executar_ferramenta",{"name":"atlas.awfah-snippets-save-snippet","arguments":{}})
                                self.assertEqual("awfah-pages-wp-update-page" in str(discovery),mode==WRITE)
                                self.assertEqual(not write.get("isError",False),mode==WRITE)
                                self.assertEqual(not read.get("isError",False),mode!=BLOCKED)
                                self.assertTrue(attempt["isError"])
                                # Other identities do not inherit Muse's manual grant.
                                for token in (DOT,CLAUDE):
                                    other=await call(token,"executar_ferramenta",{"name":"atlas.awfah-pages-wp-update-page","arguments":{"id":1,"title":"no"}})
                                    self.assertTrue(other["isError"])
            self.assertEqual(calls,[("read",1),("write",1,"fixture"),("read",1)])

    async def test_atlas_dot_write_approval_roundtrip_fixture(self):
        calls=[]
        native="native-fixture-confirmation-123456"
        upstream=FastMCP("Atlas",stateless_http=True,json_response=True,
            streamable_http_path="/wp-json/awfah_mcp/mcp",
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                allowed_hosts=["umdoislab.com.br"],allowed_origins=[]))
        @upstream.tool(name="awfah-pages-wp-update-page")
        def update_page(id:int,title:str,confirm_token:str|None=None):
            calls.append((id,title,confirm_token))
            return {"id":id,"status":"updated"} if confirm_token==native else {"id":id,"confirm_token":native}
        up=upstream.streamable_http_app()
        real=httpx.AsyncClient
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"service.key";p.write_text("k"*64);p.chmod(0o640)
            config=cfg(p);config["identities"]["Dot"]["routes"]["atlas"]["tools"]=sorted(ATLAS)
            b=Broker(config,manual_policy=modes("dot","atlas",WRITE))
            async with up.router.lifespan_context(up):
                t=principal.set("Dot")
                try:
                    with patch("gateway.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.ASGITransport(app=up),**kw)):
                        name="awfah-pages-wp-update-page"
                        args={"id":1,"title":"fixture"}
                        one=await b.invoke("atlas",name,args)
                        self.assertFalse(one.isError,one.model_dump_json())
                        handle=one.structuredContent["confirm_token"]
                        self.assertNotIn(native,one.model_dump_json())
                        self.assertTrue((await b.invoke("atlas",name,{**args,"id":2,"confirm_token":handle})).isError)
                        self.assertTrue((await b.invoke("atlas",name,{**args,"confirm_token":native})).isError)
                        two=await b.invoke("atlas",name,{**args,"confirm_token":handle})
                        self.assertFalse(two.isError,two.model_dump_json())
                        self.assertEqual(two.structuredContent["status"],"updated")
                        self.assertTrue((await b.invoke("atlas",name,{**args,"confirm_token":handle})).isError)
                        self.assertEqual(calls,[(1,"fixture",None),(1,"fixture",native)])
                finally:principal.reset(t)

    async def test_memory_reads_and_writes_respect_switch(self):
        config={"allowed_hosts":["testserver"],"identities":{"Dot":{"sha256":digest(DOT),
            "routes":{"memoria":{"url":"https://vault.invalid/mcp","header":"Authorization",
                       "credential_file":"/private/unused","tools":["ler_nota","criar_nota"]}}}}}
        b=Broker(config,manual_policy=modes("dot","memoria",READ))
        t=principal.set("Dot")
        try:
            self.assertEqual(b.route("memoria")["tools"],["ler_nota"])
            with self.assertRaises(PermissionError):b.route("memoria","criar_nota")
            outcome=await b.invoke("memoria","criar_nota",{"filename":"x.md","markdown":"no"})
            self.assertTrue(outcome.isError)
            self.assertEqual(Broker(config,manual_policy=modes("dot","memoria",WRITE)).route("memoria")["tools"],["ler_nota","criar_nota"])
        finally:principal.reset(t)

if __name__=="__main__":unittest.main()

class SSHConnectReceiptTests(unittest.TestCase):
    def test_real_admin_metadata_does_not_change_fixed_identity(self):
        from gateway import ssh_connected_response
        from mcp import types
        expected="ssh_mcp@100.64.42.1:22"
        prefix="Connected, session_id: "+expected
        def result(text):
            return types.CallToolResult(content=[types.TextContent(type="text",text=text)])
        self.assertTrue(ssh_connected_response(result(prefix),expected))
        self.assertTrue(ssh_connected_response(result(prefix+" (Linux x86_64, /bin/bash, pkg=apt, sudo-n)"),expected))
        for bad in (prefix+"8",prefix+" (Linux) more",prefix+"\nConnected, session_id: other",prefix.replace(":22",":23"),prefix+" ("+"x"*161+")",prefix+" (x\ny)"):
            self.assertFalse(ssh_connected_response(result(bad),expected))
        self.assertFalse(ssh_connected_response(types.CallToolResult(content=[types.TextContent(type="text",text=prefix)],isError=True),expected))
