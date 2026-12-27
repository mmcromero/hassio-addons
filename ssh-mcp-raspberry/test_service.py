import base64, copy, http.client, json, os, subprocess, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import remote_guard as g
import server as s
from authorized_key import line

OPT={"mode":"universal","host":"172.30.32.1","ssh_user":"haoperator","ssh_port":22,"admin_access":False,"admin_access_duration":15}
def packet(op,**kwargs):return {"protocol":g.PROTOCOL,"operation":op,**kwargs}
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.r=Path(self.tmp.name)
        self.clock=1000;self.wall=2000000;self.boot="boot-1"
        self.state=g.State(self.r/"guard",lambda:self.clock,lambda:self.wall,lambda:self.boot)
        self.options=copy.deepcopy(OPT);self.calls=[];self.stdin=[]
        def runner(argv,**kwargs):self.calls.append(argv);self.stdin.append(kwargs.get("input_bytes"));return {"exit_code":0,"output":"fixture"}
        self.runner=runner
        def remote(op,timeout=15,**kwargs):return g.dispatch(self.state,packet(op,**kwargs),runner=self.runner,owner=lambda d:self.options["admin_access"] and d==s.duration(self.options))
        self.remote=remote
        self.local=self.r/"local.json"
        def disable(o):
            self.assertEqual(o,self.options);self.options["admin_access"]=False
        self.lease=s.Lease(OPT,self.remote,self.local,lambda:dict(self.options),disable,lambda:self.wall)
        self.b=s.Broker(self.remote,self.lease)
    def tearDown(self):self.tmp.cleanup()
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
        self.lease.tick();self.assertEqual(calls.count("lease_enable"),1);self.assertFalse(self.options["admin_access"])
        self.lease.tick();self.assertEqual(calls.count("lease_enable"),1)
        self.assertEqual(self.state.transact("status"),{"status":"inactive"})
    def test_options_and_transport_fixed(self):
        self.assertEqual(s.validate_options(OPT),{**OPT,"admin_access_duration":"15"})
        for opts in ({**OPT,"host":"8.8.8.8"},{**OPT,"ssh_user":"root"},{**OPT,"password":"x"},{**OPT,"admin_access_duration":90}):
            with self.assertRaises(g.Denied):s.validate_options(opts)
        def runner(argv,**kwargs):
            self.assertIn("StrictHostKeyChecking=yes",argv);self.assertIn("ClearAllForwardings=yes",argv);self.assertEqual(argv[-2:],["172.30.32.1","rpi-guard-v1"])
            self.assertNotIn("fixture",argv);self.assertIn(b"fixture",kwargs["input"])
            return SimpleNamespace(returncode=0,stdout=b'{"ok":true,"result":{"exit_code":0,"output":"ok"}}')
        self.assertEqual(s.Remote(OPT,runner)("execute",command="fixture")["output"],"ok")
        with self.assertRaises(g.Denied):self.b.request("Dot","leitura","ssh_connect",{"host":"evil"})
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
