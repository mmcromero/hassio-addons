import base64, copy, http.client, json, os, subprocess, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import remote_guard as g
import server as s
from authorized_key import line

OPT={"mode":"universal","host":"172.30.32.1","ssh_user":"haoperator","ssh_port":22,"admin_access":False,"admin_access_duration":15,"admin_access_indefinite":False}
def packet(op,**kwargs):return {"protocol":g.PROTOCOL,"operation":op,**kwargs}
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.r=Path(self.tmp.name)
        self.clock=1000;self.wall=2000000;self.boot="boot-1"
        self.state=g.State(self.r/"guard",lambda:self.clock,lambda:self.wall,lambda:self.boot)
        self.options=copy.deepcopy(OPT);self.down=False;self.calls=[];self.stdin=[]
        def runner(argv,**kwargs):self.calls.append(argv);self.stdin.append(kwargs.get("input_bytes"));return {"exit_code":0,"output":"fixture"}
        self.runner=runner
        def remote(op,timeout=15,**kwargs):
            if self.down:raise g.Denied("transport_unknown")
            return g.dispatch(self.state,packet(op,**kwargs),runner=self.runner,owner=lambda d:self.options["admin_access"] and d==s.duration(self.options))
        self.remote=remote
        self.local=self.r/"local.json"
        def apply(before,after):
            self.assertEqual(before,self.options);self.options=dict(after)
        self.apply=apply;self.lease=self.new_lease();self.lease.tick()
        self.b=s.Broker(self.remote,self.lease)
    def tearDown(self):self.tmp.cleanup()
    def new_lease(self):return s.Lease(OPT,self.remote,self.local,lambda:dict(self.options),self.apply,lambda:self.wall)
    def pass_time(self,seconds):self.clock+=seconds;self.wall+=seconds
    def reboot(self,seconds=60):
        self.boot+="x";self.wall+=seconds;self.clock=5;self.lease=self.new_lease()
    def test_indefinite_is_explicit_and_survives_restart_and_reboot(self):
        self.assertFalse(s.validate_options({k:v for k,v in OPT.items() if k!="admin_access_indefinite"})["admin_access_indefinite"])
        v=self.lease.switch_on("indefinido",0);since=v["desde"]
        self.assertEqual((v["estado"],v["ate"],v["pronto"]),("ativo",None,True));self.assertTrue(self.options["admin_access"] and self.options["admin_access_indefinite"])
        ids=set()
        for _ in range(200):
            self.pass_time(600);self.lease.tick();self.assertEqual(self.lease.view()["desde"],since);self.assertTrue(self.lease.view()["pronto"])
            ids.add(self.lease.authorize());self.assertGreaterEqual(self.state.transact("status")["expires_at"]-self.wall,930)
        self.assertGreater(len(ids),10)
        self.lease.close();self.assertEqual(self.state.transact("status"),{"status":"inactive"})
        self.lease=self.new_lease();self.lease.tick();self.assertEqual(self.lease.view()["desde"],since);self.lease.authorize()
        self.reboot(86400);self.lease.tick();v=self.lease.view();self.assertEqual((v["desde"],v["ate"],v["pronto"]),(since,None,True));self.lease.authorize()
    def test_dated_window_keeps_original_end(self):
        v=self.lease.switch_on("30",0);end=v["ate"];self.assertEqual(end,self.wall+1800)
        self.pass_time(600);self.lease.close();self.lease=self.new_lease();self.lease.tick();self.assertEqual(self.lease.view()["ate"],end);self.lease.authorize()
        self.reboot(600);self.lease.tick();self.assertEqual(self.lease.view()["ate"],end);self.lease.authorize()
        self.pass_time(599);self.lease.tick();self.lease.authorize()
        self.pass_time(1)
        with self.assertRaises(g.Denied):self.lease.authorize()
        self.lease.tick();self.assertEqual((self.lease.view()["estado"],self.lease.view()["motivo"]),("desligado","prazo"))
        self.assertFalse(self.options["admin_access"]);self.assertEqual(self.state.transact("status"),{"status":"inactive"})
    def test_expired_while_stopped_comes_back_off(self):
        self.lease.switch_on("15",0);self.lease.close();self.reboot(1000);self.lease.tick()
        self.assertEqual(self.lease.view()["motivo"],"prazo");self.assertFalse(self.options["admin_access"])
    def test_missing_or_damaged_state_comes_back_off_and_says_so(self):
        for damage,reason in ((lambda:self.local.unlink(),"estado_ausente"),(lambda:self.local.write_text("{"),"estado_invalido"),(lambda:g.atomic(self.local,{"status":"expired"}),"estado_invalido"),(lambda:g.atomic(self.local,{**json.loads(self.local.read_text()),"until":9}),"estado_invalido"),(lambda:g.atomic(self.local,{**json.loads(self.local.read_text()),"lease":{"lease_id":"z"}}),"estado_invalido")):
            self.lease.switch_on("indefinido",0);damage()
            with self.assertRaises(g.Denied):self.lease.authorize()
            self.lease=self.new_lease();self.lease.tick()
            self.assertEqual((self.lease.view()["estado"],self.lease.view()["motivo"]),("desligado",reason));self.assertFalse(self.options["admin_access"] or self.options["admin_access_indefinite"])
            self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado")
    def test_switch_off_then_restart_stays_off(self):
        self.lease.switch_on("indefinido",0);v=self.lease.switch_off();self.assertEqual(v["estado"],"desligado")
        self.assertEqual(self.state.transact("status"),{"status":"inactive"});self.assertFalse(self.options["admin_access"] or self.options["admin_access_indefinite"])
        self.lease=self.new_lease();self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado")
        with self.assertRaises(g.Denied):self.lease.authorize()
        # Off in the native form while the app is stopped is honoured too.
        self.lease.switch_on("indefinido",0);self.options["admin_access"]=False;self.lease=self.new_lease();self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado")
    def test_unconfirmed_switch_off_never_reopens(self):
        self.lease.switch_on("30",0);real=self.lease.apply
        def refuse(before,after):raise g.Denied("supervisor_unavailable")
        self.lease.apply=refuse
        with self.assertRaises(g.Denied):self.lease.switch_off()
        with self.assertRaises(g.Denied):self.lease.authorize()
        self.lease=self.new_lease();self.lease.apply=refuse
        for _ in range(3):self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligando")
        with self.assertRaises(g.Denied):self.lease.authorize()
        self.lease.apply=real;self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado");self.assertFalse(self.options["admin_access"])
    def test_failed_change_of_term_never_extends_the_window(self):
        # Review of dev.4: the refused change used to leave "off" saved with the switch
        # still on, and the next check opened a whole new window by itself.
        v=self.lease.switch_on("60",0);end=v["ate"];self.pass_time(3000);real=self.lease.apply
        def refuse(before,after):raise g.Denied("supervisor_unavailable")
        self.lease.apply=refuse
        with self.assertRaises(g.Denied):self.lease.switch_on("15",v["desde"])
        for _ in range(2):self.lease.tick();self.assertEqual(self.lease.view()["ate"],end)
        self.lease=self.new_lease();self.lease.tick();self.assertEqual(self.lease.view()["ate"],end)
        self.pass_time(600);self.lease.tick();self.assertEqual(self.lease.view()["motivo"],"prazo")
        # A switch-off still pending is not undone by a refused switch-on either.
        self.lease.switch_on("indefinido",0);self.lease.apply=refuse
        with self.assertRaises(g.Denied):self.lease.switch_off()
        with self.assertRaises(g.Denied):self.lease.switch_on("15",0)
        self.lease.apply=real;self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado");self.assertFalse(self.options["admin_access"])
    def test_switch_off_is_kept_when_supervisor_does_not_answer(self):
        # Review of dev.4: the click was lost when the first read failed.
        self.lease.switch_on("indefinido",0);read=self.lease.read
        def broken():raise OSError("supervisor")
        self.lease.read=broken
        with self.assertRaises(OSError):self.lease.switch_off()
        self.assertEqual(self.lease.view()["estado"],"desligando");self.assertEqual(self.state.transact("status"),{"status":"inactive"})
        self.lease.read=read
        with self.assertRaises(g.Denied):self.lease.authorize()
        self.lease=self.new_lease();self.lease.tick();self.assertEqual((self.lease.view()["estado"],self.lease.view()["motivo"]),("desligado","proprietario"));self.assertFalse(self.options["admin_access"])
    def test_switch_off_works_with_a_full_disk(self):
        # Review of dev.4: with /data full nothing was revoked and the switch stayed on.
        self.lease.switch_on("indefinido",0);first=self.lease.authorize()
        with patch.object(s,"atomic",side_effect=OSError(28,"No space left on device")):
            with self.assertRaises(OSError):self.lease.switch_off()
            self.assertEqual(self.state.transact("status"),{"status":"inactive"});self.assertFalse(self.options["admin_access"])
            self.lease.tick()
            with self.assertRaises(g.Denied):self.lease.authorize()
        self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado")
    def test_switch_off_is_not_forgotten_when_disk_and_supervisor_fail_together(self):
        # /data and the Supervisor share the same disk: when it is full both refuse the write.
        self.lease.switch_on("indefinido",0);real=self.lease.apply
        def refuse(before,after):raise g.Denied("supervisor_unavailable")
        self.lease.apply=refuse
        with patch.object(s,"atomic",side_effect=OSError(28,"No space left on device")):
            with self.assertRaises((g.Denied,OSError)):self.lease.switch_off()
            for _ in range(3):
                self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligando");self.assertEqual(self.state.transact("status"),{"status":"inactive"})
                with self.assertRaises(g.Denied):self.lease.authorize()
        self.lease.apply=real;self.lease.tick();self.assertEqual((self.lease.view()["estado"],self.lease.view()["motivo"]),("desligado","proprietario"));self.assertFalse(self.options["admin_access"])
        # Afterwards the owner can switch it on again as usual.
        self.assertEqual(self.lease.switch_on("30",0)["estado"],"ativo");self.lease.authorize()
    def test_screen_never_says_on_after_the_switch_is_off_with_a_full_disk(self):
        self.lease.switch_on("indefinido",0);self.options["admin_access"]=False
        with patch.object(s,"atomic",side_effect=OSError(28,"No space left on device")):
            self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligando")
        self.lease.tick();self.assertEqual(self.lease.view()["estado"],"desligado")
    def test_failures_deny_without_flipping_the_switch(self):
        self.lease.switch_on("60",0);end=self.lease.view()["ate"];self.down=True
        for _ in range(3):self.lease.tick()
        self.assertFalse(self.lease.view()["pronto"]);self.assertTrue(self.options["admin_access"])
        with self.assertRaises(g.Denied):self.lease.authorize()
        self.down=False;self.lease.tick();self.assertTrue(self.lease.view()["pronto"]);self.assertEqual(self.lease.view()["ate"],end)
        def broken():raise OSError("supervisor")
        read=self.lease.read;self.lease.read=broken;self.lease.tick();self.assertTrue(self.options["admin_access"])
        with self.assertRaises(OSError):self.lease.authorize()
        self.lease.read=read;self.lease.tick();self.assertTrue(self.lease.view()["pronto"])
        # Clock still wrong right after a boot: wait, do not close and do not allow.
        self.wall-=7200;self.lease.tick();self.assertEqual(self.lease.view()["problema"],"clock_not_ready");self.assertTrue(self.options["admin_access"])
        with self.assertRaises(g.Denied):self.lease.authorize()
    def test_owner_changes_term_and_stale_screen_is_refused(self):
        v=self.lease.switch_on("30",0);lease=self.lease.authorize()
        with self.assertRaisesRegex(g.Denied,"estado_mudou"):self.lease.switch_on("60",0)
        with self.assertRaises(g.Denied):self.lease.switch_on("90",v["desde"])
        self.pass_time(60);v=self.lease.switch_on("indefinido",v["desde"]);self.assertIsNone(v["ate"]);self.assertEqual(self.state.transact("status")["lease_id"],lease)
        v=self.lease.switch_on("15",v["desde"]);self.assertEqual(v["ate"],self.wall+900);self.assertFalse(self.options["admin_access_indefinite"])
        self.options["admin_access_indefinite"]=True;self.lease.tick();self.assertIsNone(self.lease.view()["ate"]);self.assertTrue(self.lease.view()["pronto"])
    def test_renewal_waits_for_running_command(self):
        self.lease.switch_on("indefinido",0);first=self.state.transact("status")["lease_id"];self.pass_time(2700)
        with self.lease.command_lock:self.lease.tick();self.assertEqual(self.state.transact("status")["lease_id"],first)
        self.lease.tick();self.assertNotEqual(self.state.transact("status")["lease_id"],first)
    def test_agents_have_no_route_to_the_switch(self):
        sid=self.b.request("Claude","administracao","ssh_connect",{})["session_id"]
        for tool in ("switch_on","ligar","lease_enable","acao"):
            with self.assertRaises(g.Denied):self.b.request("Claude","administracao",tool,{})
        with self.assertRaisesRegex(g.Denied,"lease_required"):self.b.request("Claude","administracao","ssh_execute",{"session_id":sid,"command":"true"})
        self.lease.switch_on("indefinido",0)
        with self.assertRaisesRegex(g.Denied,"command_not_allowed"):self.b.request("Claude","leitura_escrita","ssh_execute",{"session_id":sid,"command":"true"})
        self.assertEqual(self.b.request("Claude","administracao","ssh_execute",{"session_id":sid,"command":"true"})["exit_code"],0)
    def test_panel_only_for_owner_through_ingress(self):
        import panel
        srv=panel.create_panel(self.lease,0);threading.Thread(target=srv.serve_forever,daemon=True).start()
        admin={"X-Remote-User-Id":"a"*32,"X-Remote-User-Groups":"system-admin"}
        def call(method,path,headers,body=None):
            c=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=3);c.request(method,path,None if body is None else json.dumps(body),headers);r=c.getresponse();out=r.read().decode();c.close();return r.status,out
        try:
            for path in ("/","/estado","/painel.js"):self.assertEqual(call("GET",path,{**admin,"X-Forwarded-For":panel.SUPERVISOR_IP})[0],403)
            with patch.object(panel,"SUPERVISOR_IP","127.0.0.1"):
                for h in ({},{**admin,"X-Remote-User-Groups":"system-users"},{"X-Remote-User-Id":"a"*32},{**admin,"X-Remote-User-Id":"x"}):self.assertEqual(call("GET","/",h)[0],403)
                code,page=call("GET","/",admin);self.assertEqual(code,200);token=page.split('name="painel-token" content="')[1][:64]
                for f in panel.FILES:self.assertEqual(call("GET",f,admin)[0],200)
                self.assertEqual(call("GET","/../server.py",admin)[0],404)
                on={"acao":"ligar","prazo":"indefinido","visto":0};js={**admin,"Content-Type":"application/json"};h={**js,"X-Painel-Token":token}
                self.assertEqual(call("POST","/acao",js,on)[0],403);self.assertEqual(call("POST","/acao",{**h,"X-Remote-User-Id":"b"*32},on)[0],403);self.assertFalse(self.options["admin_access"])
                self.assertEqual(call("POST","/acao",h,{**on,"extra":1})[0],403);self.assertEqual(call("POST","/acao",h,{**on,"prazo":"999"})[0],403)
                code,out=call("POST","/acao",h,on);self.assertEqual(code,200);self.assertIsNone(json.loads(out)["ate"])
                self.assertEqual(call("POST","/acao",h,on)[0],409)
                code,out=call("POST","/acao",h,{"acao":"desligar"});self.assertEqual((code,json.loads(out)["estado"]),(200,"desligado"));self.assertFalse(self.options["admin_access"])
        finally:srv.shutdown();srv.server_close()
    def test_fixed_read_write_and_agent_isolation(self):
        a=self.b.request("Claude","leitura","ssh_connect",{})["session_id"]
        self.assertEqual(self.b.request("Claude","leitura","ssh_execute",{"session_id":a,"command":"hostname"})["exit_code"],0)
        self.assertEqual(self.calls[-1],["hostname"])
        with self.assertRaises(g.Denied):self.b.request("Muse","leitura","ssh_execute",{"session_id":a,"command":"hostname"})
        self.assertEqual(self.b.request("Muse","leitura","ssh_list_sessions",{}),{"sessions":[]})
        with self.assertRaises(g.Denied):self.b.request("Claude","leitura","ssh_execute",{"session_id":a,"command":"ha store reload"})
        with patch.object(g,"native_supervisor",return_value={}) as native:
            self.assertEqual(self.b.request("Claude","leitura_escrita","ssh_execute",{"session_id":a,"command":"ha store reload"})["exit_code"],0)
            native.assert_called_once_with("POST",g.STORE_RELOAD)
        for cmd in ("hostname; echo injected","ha store reload && false","cat /etc/passwd","lease_enable"):
            with self.assertRaises(g.Denied):self.b.request("Claude","leitura_escrita","ssh_execute",{"session_id":a,"command":cmd})
        self.assertTrue(self.b.request("Claude","leitura","ssh_disconnect",{"session_id":a})["disconnected"])
        with self.assertRaises(g.Denied):self.b.request("Claude","leitura","ssh_execute",{"session_id":a,"command":"hostname"})
    def test_admin_needs_real_lease_and_revokes(self):
        session=self.b.request("Dot","administracao","ssh_connect",{})["session_id"]
        args={"session_id":session,"command":"printf fixture"}
        with self.assertRaises(g.Denied):self.b.request("Dot","administracao","ssh_execute",args)
        self.options["admin_access"]=True;self.lease.tick()
        first=self.state.transact("status")
        self.assertEqual(first["status"],"active")
        self.assertEqual(self.b.request("Dot","administracao","ssh_execute",args)["exit_code"],0)
        self.assertEqual(self.calls[-1],["/bin/bash","-ls"]);self.assertEqual(self.stdin[-1],b"printf fixture\n")
        self.options["admin_access"]=False
        with self.assertRaises(g.Denied):self.b.request("Dot","administracao","ssh_execute",args)
        self.lease.tick();self.assertEqual(self.state.transact("status"),{"status":"inactive"})
    def test_expiry_restart_orphan_no_extension(self):
        self.options["admin_access"]=True;self.lease.tick();first=self.state.transact("status")
        self.clock+=30;self.wall+=30;self.lease.tick();self.assertEqual(self.state.transact("status"),first)
        # Expiry is target monotonic + wall bounded and not extended by a stale on flag.
        self.clock+=900;self.wall+=900;self.lease.tick()
        self.assertEqual(self.state.transact("status"),{"status":"inactive"});self.assertFalse(self.options["admin_access"])
        self.lease.tick();self.options["admin_access"]=True;self.lease.tick()
        second=self.state.transact("status");self.assertNotEqual(first["lease_id"],second["lease_id"])
        self.local.unlink();self.lease.tick();self.assertFalse(self.options["admin_access"]);self.assertEqual(self.state.transact("status"),{"status":"inactive"})
    def test_actual_remote_process_stops_on_revocation(self):
        started=time.monotonic();active=True
        def revoke():
            nonlocal active
            time.sleep(.4);active=False
        t=threading.Thread(target=revoke);t.start()
        with self.assertRaisesRegex(g.Denied,"lease_revoked"):g.run_bounded(["/bin/sh","-c","sleep 8"],lambda:active,timeout=10)
        t.join();self.assertLess(time.monotonic()-started,3)
    def test_remote_guard_denies_admin_stolen_or_invalid(self):
        with self.assertRaises(g.Denied):g.dispatch(self.state,packet("execute",mode="administracao",command="printf fixture",lease_id="a"*32),self.runner,owner=lambda d:True)
        first=self.state.transact("enable",15)
        with self.assertRaises(g.Denied):self.state.transact("enable",15)
        with self.assertRaises(g.Denied):g.dispatch(self.state,packet("execute",mode="administracao",command="printf fixture",lease_id="b"*32),self.runner,owner=lambda d:True)
        self.boot="boot-2";self.assertEqual(self.state.transact("status"),{"status":"inactive"})
        with self.assertRaises(g.Denied):g.dispatch(self.state,packet("execute",mode="administracao",command="printf fixture",lease_id=first["lease_id"]),self.runner,owner=lambda d:True)
    def test_independent_owner_witness_blocks_key_even_if_lease_exists(self):
        with self.assertRaisesRegex(g.Denied,"owner_admin_disabled"):
            g.dispatch(self.state,packet("lease_enable",duration_minutes=15),self.runner,owner=lambda d:False)
        lease=self.state.transact("enable",15)
        with self.assertRaisesRegex(g.Denied,"lease_required"):
            g.dispatch(self.state,packet("execute",mode="administracao",command="printf fixture",lease_id=lease["lease_id"]),self.runner,owner=lambda d:False)
        self.assertEqual(s.duration({**OPT,"admin_access_duration":"15"}),15)
        self.assertEqual(s.validate_options({**OPT,"admin_access_duration":"15"})["admin_access_duration"],"15")
    def test_qualification_self_api_no_change(self):
        o={**OPT,"mode":"qualification","host":"","ssh_user":"","admin_access_duration":"15"}
        with patch.object(s,"supervisor_options",return_value=o),patch.object(s,"supervisor",return_value={}) as call,patch("builtins.print"):
            s.qualification_self_check(o)
            call.assert_called_once_with("POST","/addons/self/options",{"options":o})
        with patch.object(s,"supervisor_options",return_value={**o,"admin_access":True}),patch.object(s,"supervisor") as call:
            with self.assertRaises(g.Denied):s.qualification_self_check(o)
            call.assert_not_called()
    def test_supervisor_normalizes_select_duration_after_post(self):
        old={**OPT,"mode":"qualification","host":"","ssh_user":"","admin_access_duration":30}
        new={**old,"admin_access_duration":"30"}
        responses=[{"options":old},{"options":old},{},{"options":new}]
        with patch.object(s,"supervisor",side_effect=responses) as call,patch("builtins.print"):
            s.qualification_self_check(old)
            call.assert_any_call("POST","/addons/self/options",{"options":new})
        with patch.object(s,"supervisor",side_effect=[{"options":old},{"options":old},{},{"options":{**new,"admin_access_duration":"60"}}]),patch("builtins.print"):
            with self.assertRaisesRegex(g.Denied,"qualification_options_unconfirmed"):s.qualification_self_check(old)
        for v in (True,"030","30.0",31):
            with self.assertRaises(g.Denied):s.validate_options({**OPT,"admin_access_duration":v})
    def test_owner_witness_reads_only_fixed_supervisor_target(self):
        good={"slug":"45c28620_ssh_mcp_raspberry","options":{"admin_access":True,"mode":"universal","admin_access_duration":"15"}}
        with patch.object(g,"native_supervisor",return_value=good) as call:
            self.assertTrue(g.owner_selected(15));self.assertFalse(g.owner_selected(30))
            call.assert_called_with("GET",g.OWNER_INFO)
        for bad in ({**good,"slug":"local_ssh_mcp_raspberry"},{**good,"options":{**good["options"],"admin_access":False}},{**good,"options":{**good["options"],"mode":"qualification"}}):
            with patch.object(g,"native_supervisor",return_value=bad):
                self.assertFalse(g.owner_selected(15))
        with patch.object(g,"native_supervisor",side_effect=g.Denied("supervisor_unknown")):
            self.assertFalse(g.owner_selected(15))
    def test_native_supervisor_exact_path_and_no_untrusted_response(self):
        from unittest.mock import MagicMock
        c=MagicMock();r=c.getresponse.return_value.__enter__.return_value
        r.status=200;r.read.return_value=b'{"result":"ok","data":{"fixture":true}}'
        with patch.object(g,"native_supervisor_token",return_value="synthetic-test"),patch.object(g.http.client,"HTTPConnection",return_value=c):
            self.assertEqual(g.native_supervisor("GET",g.OWNER_INFO),{"fixture":True})
            c.request.assert_called_once_with("GET",g.OWNER_INFO,headers={"Authorization":"Bearer synthetic-test"})
            with self.assertRaisesRegex(g.Denied,"supervisor_route"):g.native_supervisor("GET","/addons/other/info")
            r.status=403
            with self.assertRaisesRegex(g.Denied,"supervisor_denied"):g.native_supervisor("GET",g.OWNER_INFO)
            r.status=200;r.read.return_value=b"x"*65537
            with self.assertRaisesRegex(g.Denied,"supervisor_response_limit"):g.native_supervisor("GET",g.OWNER_INFO)
        with patch.object(g,"native_supervisor",return_value={"secret":"not displayed"}):
            self.assertEqual(g.reload_store(),{"exit_code":0,"output":"Supervisor store reload accepted"})
        with patch.object(g,"native_supervisor",side_effect=g.Denied("supervisor_unknown")) as call:
            with self.assertRaisesRegex(g.Denied,"supervisor_unknown"):g.reload_store()
            call.assert_called_once_with("POST",g.STORE_RELOAD)

    def test_ambiguous_enable_is_not_repeated(self):
        self.options["admin_access"]=True
        calls=[]
        def remote(op,**kwargs):
            calls.append(op);r=self.remote(op,**kwargs)
            if op=="lease_enable":raise g.Denied("transport_unknown")
            return r
        self.lease.remote=remote
        # An unknown lease is never adopted: it is revoked before another is asked for,
        # and the end of the window does not move.
        self.lease.tick();self.assertEqual(calls.count("lease_enable"),1);end=self.lease.view()["ate"];self.assertFalse(self.lease.view()["pronto"])
        self.lease.remote=self.remote;self.pass_time(60);self.lease.tick();self.assertTrue(self.lease.view()["pronto"]);self.assertEqual(self.lease.view()["ate"],end)
    def test_options_and_transport_fixed(self):
        self.assertEqual(s.validate_options(OPT),{**OPT,"admin_access_duration":"15"})
        for opts in ({**OPT,"host":"8.8.8.8"},{**OPT,"ssh_user":"root"},{**OPT,"password":"x"},{**OPT,"admin_access_duration":90}):
            with self.assertRaises(g.Denied):s.validate_options(opts)
        def runner(argv,**kwargs):
            self.assertIn("StrictHostKeyChecking=yes",argv);self.assertIn("ClearAllForwardings=yes",argv);self.assertEqual(argv[-2:],["172.30.32.1","rpi-guard-v1"])
            self.assertNotIn("fixture",argv)
            if b'"probe"' in kwargs["input"]:return SimpleNamespace(returncode=0,stdout=json.dumps({"ok":True,"result":{"guard":g.PROTOCOL}}).encode())
            self.assertIn(b"fixture",kwargs["input"])
            return SimpleNamespace(returncode=0,stdout=b'{"ok":true,"result":{"exit_code":0,"output":"ok"}}')
        self.assertEqual(s.Remote(OPT,runner)("execute",command="fixture")["output"],"ok")
        with self.assertRaises(g.Denied):self.b.request("Dot","leitura","ssh_connect",{"host":"evil"})
    def test_host_is_found_after_the_router_changes_its_address(self):
        old={**OPT,"host":"192.168.0.6"};up={"172.30.32.1"};calls=[]
        def runner(argv,**kwargs):
            address=argv[-2];op=json.loads(kwargs["input"])["operation"];calls.append((address,op))
            self.assertIn("HostKeyAlias=192.168.0.6",argv);self.assertIn("StrictHostKeyChecking=yes",argv)
            if address not in up:return SimpleNamespace(returncode=255,stdout=b"")
            return SimpleNamespace(returncode=0,stdout=json.dumps({"ok":True,"result":{"guard":g.PROTOCOL,"status":"inactive"}}).encode())
        r=s.Remote(old,runner);r("lease_status");r("lease_status");self.assertEqual(calls,[("172.30.32.1","probe"),("172.30.32.1","lease_status"),("172.30.32.1","lease_status")])
        # Internal address refused: the configured one still serves.
        calls.clear();up={"192.168.0.6"};r=s.Remote(old,runner);r("lease_status");self.assertEqual([c[0] for c in calls],["172.30.32.1","192.168.0.6","192.168.0.6"])
        # A command whose outcome is unknown is sent once and only once.
        calls.clear();up=set()
        with self.assertRaisesRegex(g.Denied,"transport_unknown"):r("execute",command="x")
        self.assertEqual(calls,[("192.168.0.6","execute")]);self.assertIsNone(r.address)
        calls.clear()
        with self.assertRaisesRegex(g.Denied,"transport_unknown"):r("execute",command="x")
        self.assertEqual([c[1] for c in calls],["probe","probe"])
    def test_forced_key_line_syntax_public_key(self):
        key=self.r/"fixture-key";subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-f",str(key)],check=True)
        keyline=line(key.with_suffix(".pub").read_text())
        self.assertTrue(keyline.startswith('restrict,command="'));self.assertIn('sudo -n /usr/bin/python3 -I -B /data/ssh-mcp-raspberry-guard/remote_guard.py --forced-channel',keyline)
        p=self.r/"authorized_keys";p.write_text(keyline+"\n")
        res=subprocess.run(["ssh-keygen","-l","-f",str(p)],capture_output=True,text=True)
        self.assertEqual(res.returncode,0)
        with self.assertRaises(ValueError):line(key.with_suffix(".pub").read_text()+"\nssh-ed25519 evil")
    def test_exact_host_pin_and_bounded_transport(self):
        raw=b"\0\0\0\x0bssh-ed25519\0\0\0\x20"+b"x"*32
        key=base64.b64encode(raw).decode()
        h="172.30.32.1"
        s.validate_host_pin(h+" ssh-ed25519 "+key,h)
        for text in ("* ssh-ed25519 "+key,"@cert-authority "+h+" ssh-ed25519 "+key,h+" ssh-ed25519 "+key+"\n"+h+" ssh-ed25519 "+key):
            with self.assertRaises(g.Denied):s.validate_host_pin(text,h)
        with patch.object(s,"MAX_RESPONSE",16):
            with self.assertRaisesRegex(g.Denied,"response_limit"):s.bounded_ssh(["/bin/sh","-c","printf 12345678901234567890"],input=b"{}",timeout=2,env={"PATH":"/bin:/usr/bin"})
        out=s.bounded_ssh(["/bin/sh","-c","cat"],input=b"fixture",timeout=2,env={"PATH":"/bin:/usr/bin"})
        self.assertEqual(out.stdout,b"fixture")

    def test_http_private_real_protocol(self):
        with patch.object(s,"PORT",0):
            srv=s.create_server("t"*43,self.b)
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            def call(body,key=None):
                c=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=2)
                h={"Content-Type":"application/json"}
                if key:h["Authorization"]="Bearer "+key
                c.request("POST","/v1/operation",json.dumps(body),h);r=c.getresponse();out=json.loads(r.read());c.close();return r.status,out
            body={"actor":"Antigravity","mode":"leitura","tool":"ssh_connect","arguments":{}}
            self.assertEqual(call(body)[0],403)
            code,res=call(body,"t"*43);self.assertEqual(code,200)
            body={"actor":"Antigravity","mode":"leitura","tool":"ssh_execute","arguments":{"session_id":res["result"]["session_id"],"command":"id"}}
            self.assertEqual(call(body,"t"*43)[1]["result"]["output"],"fixture")
            self.assertEqual(call({**body,"mode":"administracao"},"t"*43)[0],403)
            self.assertEqual(call({**body,"actor":"Muse"},"t"*43)[0],403)
        finally:srv.shutdown();srv.server_close();t.join()
