import asyncio,copy,hashlib,json,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from mcp import types
from gateway import Broker,ForjaOAuth,FORJA_OWNER_GRANT,HA_BASELINE_35,HA_LOCAL_ORIGIN,ha_args,ha_advertised_tool,principal
from ha_app_policy import app_args,execute,SCHEMA
from manual_access import DEFAULTS,ManualPolicy,WRITE,READ

def result(**kw):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps({"success":True,**kw}))],structuredContent={"success":True,**kw})

class HAAppPolicyTests(unittest.IsolatedAsyncioTestCase):
    def test_no_slug_list_and_new_agent_panel(self):
        route={"url":HA_LOCAL_ORIGIN,"header":"Secret-Path","credential_file":"/secret/ha","tools":sorted(HA_BASELINE_35)}
        config={"identities":{"Muse":{"sha256":"a"*64,"routes":{}},"PS4":{"sha256":"b"*64,"routes":{}}},"shared_routes":{"ha":route}}
        options=copy.deepcopy(DEFAULTS);options["muse"]["ha"]=WRITE
        options["agent_modes"]=["PS4|ha|leitura_escrita"]
        options["owner_grants"]=["Muse|ha_app|ha_manage_app|local_mcp_universal:restart"]
        b=Broker(config,manual_policy=ManualPolicy(options))
        for who in ("Muse","PS4"):
            tok=principal.set(who)
            try:
                r=b.route("ha","ha_manage_app")
                self.assertTrue(r["app_lifecycle_dynamic"])
                self.assertEqual(ha_args("ha_manage_app",{"slug":"official_never_seen","action":"install"},r)["action"],"install")
                t=ha_advertised_tool(types.Tool(name="ha_manage_app",inputSchema={"type":"object"}),r)
                self.assertNotIn("enum",t.inputSchema["properties"]["slug"])
                if who=="Muse":
                    self.assertEqual(ha_args("ha_manage_app",{"slug":"local_mcp_universal","action":"restart","confirmed":True},r)["action"],"restart")
                else:
                    with self.assertRaises(PermissionError):ha_args("ha_manage_app",{"slug":"local_mcp_universal","action":"restart","confirmed":True},r)
            finally:principal.reset(tok)
        options["agent_modes"]=["PS4|ha|leitura"];b=Broker(config,manual_policy=ManualPolicy(options))
        tok=principal.set("PS4")
        try:
            with self.assertRaises(PermissionError):b.route("ha","ha_manage_app")
        finally:principal.reset(tok)
    async def test_install_checks_store_and_verifies_new_app(self):
        slug="store_new_app"; installed=False; seen=[]
        async def call(name,args,**kw):
            nonlocal installed
            seen.append((name,args))
            if name=="ha_get_app":
                if args["source"]=="available":return result(addons=[{"slug":slug,"available":True,"version":"1"}])
                return result(addons=[{"slug":slug,"version":"1","state":"started"}] if installed else [])
            self.assertEqual(args,{"slug":slug,"action":"install"})
            installed=True;return result()
        client=SimpleNamespace(call_tool=AsyncMock(side_effect=call))
        available={n:SimpleNamespace(inputSchema={"type":"object"}) for n in ("ha_get_app","ha_manage_app")}
        r=await execute(client,available,app_args({"slug":slug,"action":"install"},[]),"key-not-present",lambda:None)
        self.assertEqual(r.structuredContent["status"],"verified")
        self.assertEqual(seen,[("ha_get_app",{"source":"installed"}),("ha_get_app",{"source":"available"}),("ha_manage_app",{"slug":slug,"action":"install"}),("ha_get_app",{"source":"installed"})])
        r=await execute(client,available,{"slug":slug,"action":"install"},"key-not-present",lambda:None)
        self.assertEqual(r.structuredContent["status"],"already_installed")
        with self.assertRaises(PermissionError):app_args({"slug":"local_mcp_universal","action":"restart"},[])
        with self.assertRaises(PermissionError):app_args({"slug":slug,"action":"uninstall","confirmed":True},[])
        with self.assertRaises(PermissionError):app_args({"slug":slug,"action":"configure","confirmed":True,"options":{"api_token":"secret-value"}},[])
        self.assertEqual(app_args({"slug":slug,"action":"configure","confirmed":True,"boot":"auto"},[])["boot"],"auto")

    async def test_configure_pending_restart_receipt_is_accepted_without_replay_or_secret(self):
        slug="store_new_app"; sent=[]; approved={"slug":slug,"action":"configure","confirmed":True,"options":{"source_url":"https://example.invalid"}}
        available={n:SimpleNamespace(inputSchema={"type":"object"}) for n in ("ha_get_app","ha_manage_app")}
        async def call(name,args,**kw):
            if name=="ha_get_app":return result(addons=[{"slug":slug,"version":"1","state":"started","options":{"source_token":"private-should-not-output"}}])
            sent.append(args)
            data={"status":"pending_restart","message":"Configuration submitted","submitted_fields":["options"]}
            return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))],structuredContent=data)
        client=SimpleNamespace(call_tool=AsyncMock(side_effect=call))
        r=await execute(client,available,app_args(approved,[]),"key-not-present",lambda:None)
        self.assertFalse(r.isError)
        self.assertEqual(r.structuredContent["status"],"pending_restart")
        self.assertTrue(r.structuredContent["request_accepted"])
        self.assertTrue(r.structuredContent["verification_required"])
        self.assertNotIn("private-should-not-output",r.model_dump_json())
        self.assertEqual(sent,[{"slug":slug,"options":{"source_url":"https://example.invalid"}}])

    async def test_exact_nonsecret_configuration_readback_and_mismatch(self):
        slug="store_new_app";sent=[]
        approved={"slug":slug,"action":"configure","confirmed":True,"options":{"source_url":"https://example.invalid","nested":{"flag":True}}}
        available={n:SimpleNamespace(inputSchema={"type":"object"}) for n in ("ha_get_app","ha_manage_app")}
        for observed,expected in ((True,True),(False,False),(1,False),(None,None)):
            sent.clear()
            async def call(name,args,**kw):
                if name=="ha_get_app":
                    if args=={"slug":slug}:
                        if observed is None:return result(addon={"slug":slug,"version":"1"})
                        return result(addon={"slug":slug,"version":"1","options":{"source_url":"https://example.invalid","nested":{"flag":observed,"other_token":"private-should-not-output"},"source_token":"private-also-hidden"}})
                    return result(addons=[{"slug":slug,"version":"1","state":"started"}])
                sent.append(args)
                data={"status":"pending_restart","submitted_fields":["options"]}
                return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data))],structuredContent=data)
            client=SimpleNamespace(call_tool=AsyncMock(side_effect=call))
            r=await execute(client,available,app_args(approved,[]),"key-not-present",lambda:None)
            self.assertFalse(r.isError)
            self.assertEqual(r.structuredContent["status"],"pending_restart")
            # Missing detail fields do not prove a mismatch if the HA backend
            # does not expose any options; report unknown rather than false.
            self.assertIs(r.structuredContent["configuration_saved"],expected)
            self.assertTrue(r.structuredContent["verification_required"])
            self.assertNotIn("private-should-not-output",r.model_dump_json())
            self.assertNotIn("private-also-hidden",r.model_dump_json())
            self.assertEqual(sent,[{"slug":slug,"options":approved["options"]}])

    def test_reject_mask_echo_in_nested_options(self):
        for value in ("*****","[redacted]","••••","<MASKED>"):
            with self.assertRaises(PermissionError):
                app_args({"slug":"store_new_app","action":"configure","confirmed":True,"options":{"nested":{"value":value}}},[])
        self.assertEqual(app_args({"slug":"store_new_app","action":"configure","confirmed":True,"options":{"label":"Normal"}},[])["options"],{"label":"Normal"})

    def test_pending_restart_cannot_acknowledge_wrong_fields_or_other_operations(self):
        from ha_app_policy import decode
        fields={"options"}
        for body in ({"status":"pending_restart","submitted_fields":["boot"]},
                     {"status":"pending_restart","submitted_fields":["options","options"]},
                     {"status":"pending_restart","submitted_fields":["options"],"success":False}):
            raw=types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(body))],structuredContent=body)
            self.assertIsNone(decode(raw,config_fields=fields))
        body={"status":"pending_restart","submitted_fields":["options"]}
        raw=types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(body))],structuredContent=body)
        self.assertIsNone(decode(raw))
        self.assertEqual(decode(raw,config_fields=fields),{"status":"pending_restart"})
        raw.isError=True
        self.assertIsNone(decode(raw,config_fields=fields))


class OwnerSlotTests(unittest.TestCase):
    def test_migrate_existing_grant_and_remove_dot_without_losing_owner_access(self):
        cfg={"issuer":"https://forja.invalid/oci-auth","resource":"https://forja.invalid/mcp","client_id":"fixture","redirect_uri":"https://gateway.invalid/forja-oauth/callback"}
        oldident={"Dot":{"sha256":"a"*64,"routes":{"forja":{"oauth":True}}}}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);root.chmod(0o700)
            a=ForjaOAuth(cfg,identities=oldident,state_dir=root)
            a._install("Dot",{"access_token":"a"*43,"token_type":"Bearer","expires_in":600,"refresh_token":"b"*43,"refresh_token_expires_in":1000})
            a.close()
            b=ForjaOAuth(cfg,identities=oldident,state_dir=root,central_owner=True)
            self.assertEqual(b.tokens[FORJA_OWNER_GRANT][0],"a"*43)
            self.assertNotIn("Dot",b.tokens)
            self.assertIn(FORJA_OWNER_GRANT,json.loads((root/"grants.json").read_text())["grants"])
            b.close()
            c=ForjaOAuth(cfg,identities={"Muse":{"sha256":"b"*64,"routes":{}}},state_dir=root,central_owner=True)
            self.addCleanup(c.close)
            self.assertEqual(asyncio.run(c.usable(FORJA_OWNER_GRANT)),"a"*43)
            link=c.begin(FORJA_OWNER_GRANT)
            self.assertEqual(c.begin(FORJA_OWNER_GRANT),link)
            self.assertEqual(len(c.pending),1)

class SharedRouteMigrationTests(unittest.TestCase):
    def test_shared_transport_removes_agent_grants_and_survives_dot_removal(self):
        import runpy
        migrate=runpy.run_path(str(Path(__file__).parent/"operator"/"migrate-shared-routes.py"))["migrate"]
        route={"url":HA_LOCAL_ORIGIN,"header":"Secret-Path","credential_file":"/private/ha","tools":sorted(HA_BASELINE_35),"app_lifecycle":{"old_app":["update"]}}
        config={"identities":{"Dot":{"sha256":"a"*64,"routes":{"ha":route}},"Muse":{"sha256":"b"*64,"routes":{}}}}
        changed=migrate(copy.deepcopy(config))
        self.assertNotIn("app_lifecycle",changed["shared_routes"]["ha"])
        self.assertIn("app_lifecycle",config["identities"]["Dot"]["routes"]["ha"])
        del changed["identities"]["Dot"]
        opts=copy.deepcopy(DEFAULTS);opts["muse"]["ha"]=WRITE
        b=Broker(changed,manual_policy=ManualPolicy(opts))
        token=principal.set("Muse")
        try:self.assertTrue(b.route("ha","ha_manage_app")["app_lifecycle_dynamic"])
        finally:principal.reset(token)
        config["identities"]["Muse"]["routes"]["ha"]={**route,"credential_file":"/private/other"}
        self.assertNotIn("ha",migrate(config)["shared_routes"])


class SSHAdminPanelTests(unittest.TestCase):
    def test_admin_selector_independent_of_agent_and_read_mode(self):
        from gateway import ssh_arguments,SSH_URL,SSH,manual_ssh_advertised
        from manual_access import BLOCKED,ADMIN
        route={"url":SSH_URL,"header":"Authorization","credential_file":"/protected/ssh","tools":sorted(SSH),"host":"100.64.42.1","user":"ssh_mcp","port":22}
        c={"identities":{"Muse":{"sha256":"a"*64,"routes":{}},"PS4":{"sha256":"b"*64,"routes":{}}},"shared_routes":{"ssh":route}}
        o=copy.deepcopy(DEFAULTS);o["muse"]["ssh"]=ADMIN;o["agent_modes"]=["PS4|ssh|leitura_escrita"]
        o["owner_grants"]=["Muse|ssh_admin|ssh_execute|forja-01"]
        b=Broker(c,manual_policy=ManualPolicy(o))
        for who in ("Muse","PS4"):
            t=principal.set(who)
            try:
                r=b.route("ssh","ssh_execute")
                args={"session_id":"opaque","command":"systemctl status example.service"}
                if who=="Muse":
                    self.assertEqual(ssh_arguments(r,"ssh_execute",args),args)
                    self.assertNotIn("enum",manual_ssh_advertised(types.Tool(name="ssh_execute",inputSchema={"type":"object"}),r,WRITE).inputSchema["properties"]["command"])
                else:
                    with self.assertRaises(PermissionError):ssh_arguments(r,"ssh_execute",args)
                with self.assertRaises(PermissionError):ssh_arguments(r,"ssh_execute",{**args,"sudo_password":"no"})
                with self.assertRaises(PermissionError):ssh_arguments(r,"ssh_execute",{**args,"command":"ssh-mcp-admin-enable-60"})
            finally:principal.reset(t)
        o["muse"]["ssh"]=READ;b=Broker(c,manual_policy=ManualPolicy(o))
        t=principal.set("Muse")
        try:
            with self.assertRaises(PermissionError):ssh_arguments(b.route("ssh","ssh_execute"),"ssh_execute",{"session_id":"opaque","command":"systemctl status example.service"})
        finally:principal.reset(t)

    def test_selector_is_the_only_ssh_admin_authority_for_all_agents(self):
        from manual_access import ADMIN, BLOCKED, AGENTS
        from gateway import SSH_URL, SSH, ssh_arguments
        names=(*AGENTS,"PS4")
        route={"url":SSH_URL,"header":"Authorization","credential_file":"/protected/ssh","tools":sorted(SSH),"host":"100.64.42.1","user":"ssh_mcp","port":22}
        config={"identities":{n:{"sha256":format(i+1,"064x"),"routes":{}} for i,n in enumerate(names)},"shared_routes":{"ssh":route}}
        for chosen in names:
            opts=copy.deepcopy(DEFAULTS)
            for name in AGENTS:opts[name.lower()]["ssh"]=ADMIN if name==chosen else WRITE
            opts["agent_modes"]=["PS4|ssh|"+(ADMIN if chosen=="PS4" else WRITE)]
            # Legacy textual grants no longer override the visible selector.
            opts["owner_grants"]=["Todos|ssh_admin|ssh_execute|forja-01"]
            broker=Broker(config,manual_policy=ManualPolicy(opts))
            for name in names:
                t=principal.set(name)
                try:
                    r=broker.route("ssh","ssh_execute")
                    self.assertEqual(r["ssh_admin"],name==chosen)
                    self.assertEqual(broker.mode("ssh"),WRITE)
                    args={"session_id":"opaque","command":"systemctl status example.service"}
                    if name==chosen:self.assertEqual(ssh_arguments(r,"ssh_execute",args),args)
                    else:
                        with self.assertRaises(PermissionError):ssh_arguments(r,"ssh_execute",args)
                finally:principal.reset(t)
            # A restart after the owner downgrades the selector revokes this
            # gateway's elevated contract even if a legacy grant still exists.
            if chosen=="PS4":opts["agent_modes"]=["PS4|ssh|leitura_escrita"]
            else:opts[chosen.lower()]["ssh"]=WRITE
            t=principal.set(chosen)
            try:self.assertFalse(Broker(config,manual_policy=ManualPolicy(opts)).route("ssh")["ssh_admin"])
            finally:principal.reset(t)

    def test_admin_mode_only_exists_on_ssh_targets(self):
        from manual_access import ADMIN, AGENTS, SERVICES
        for name in AGENTS:
            for s in SERVICES:
                if s in ("ssh","ssh_raspberry"):continue
                opts=copy.deepcopy(DEFAULTS);opts[name.lower()][s]=ADMIN
                with self.assertRaises(ValueError):ManualPolicy(opts)
        opts=copy.deepcopy(DEFAULTS);opts["agent_modes"]=["PS4|ha|administracao"]
        self.assertTrue(ManualPolicy(opts).invalid_agent_modes)
        self.assertFalse(ManualPolicy(opts).ssh_admin("PS4"))
        config=Path(__file__).with_name("config.yaml").read_text()
        self.assertEqual(config.count("ssh: list(bloqueado|leitura|leitura_escrita|administracao)"),len(AGENTS))
        self.assertEqual(config.count("ssh_raspberry: list(bloqueado|leitura|leitura_escrita|administracao)?"),len(AGENTS))
