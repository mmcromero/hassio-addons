import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
import urllib.request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from unittest.mock import Mock

from checkin import Checkin, CredentialSetup, GoogleWallet, NotConfirmed, Rejected, SimulatedWallet
from server import handler, trusted_ingress, request_path

A = {"name": "Feira A (sintética)", "latitude": -23.5, "longitude": -46.6}
B = {"name": "Feira B (sintética)", "latitude": -23.6, "longitude": -46.7}
CID = "12345.checkin_test"


class CheckinTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "data.json"
        self.wallet = SimulatedWallet()
        self.app = Checkin(self.path, self.wallet, "simulado")

    def act(self, action, **kw):
        return self.app.change({"action": action, **kw})

    def test_defaults(self):
        self.assertEqual(self.app.view(), {"active":None,"favorites":{},"pending":None,"mode":"simulado","notice_history":[],"notice_remaining":3,"notices_enabled":False,"individual_prepared":False,"individual_active":False})

    def test_favorite_is_private_until_checkin(self):
        saved = self.act("save", **A)
        self.assertEqual(self.wallet.remote_locations, [])
        key = next(iter(saved["favorites"]))
        self.assertEqual(self.act("favorite", id=key)["active"], A)
        self.assertEqual(len(self.wallet.remote_locations), 1)

    def test_temporary_checkin_replaces_and_ending_clears(self):
        self.act("new", remember=True, **A)
        state = self.act("new", **B)
        self.assertEqual([A], list(state["favorites"].values()))
        self.assertEqual(B, state["active"])
        self.assertEqual([{"latitude":B["latitude"],"longitude":B["longitude"]}], self.wallet.remote_locations)
        self.assertIsNone(self.act("end")["active"])
        self.assertEqual(self.wallet.remote_locations, [])

    def test_same_name_updates_favorite(self):
        s1 = self.act("save", **A)
        s2 = self.act("save", **dict(B, name=A["name"].upper()))
        self.assertEqual(list(s1["favorites"]), list(s2["favorites"]))
        self.assertEqual(next(iter(s2["favorites"].values()))["latitude"], B["latitude"])

    def test_reopen_keeps_favorites_and_active(self):
        self.act("new", remember=True, **A)
        copy = Checkin(self.path, self.wallet, "simulado")
        self.assertEqual(copy.view(), self.app.view())

    def test_bad_input_does_not_write(self):
        for field,value in [("latitude",True),("latitude",float("nan")),("latitude",91),("longitude",-181),("name"," ")]:
            with self.subTest(field=field,value=value):
                with self.assertRaises(Rejected):
                    self.act("new", **dict(A, **{field:value}))
        with self.assertRaises(Rejected):
            self.act("favorite", id="absent")
        self.assertFalse(self.path.exists())

    def test_failed_confirmation_keeps_last_confirmed_then_retries(self):
        self.act("new", **A)
        fail = Mock()
        fail.replace.side_effect = NotConfirmed("timeout")
        self.app.wallet = fail
        with self.assertRaises(NotConfirmed):
            self.act("new", **B)
        self.assertEqual(self.app.view()["active"], A)
        self.assertEqual(self.app.view()["pending"]["point"], B)
        self.app.wallet = self.wallet
        self.assertEqual(self.act("retry")["active"], B)
        self.assertIsNone(self.app.view()["pending"])

    def test_failed_end_persists_clear_intention(self):
        self.act("new", **A)
        fail = Mock()
        fail.replace.side_effect = NotConfirmed("timeout")
        self.app.wallet = fail
        with self.assertRaises(NotConfirmed): self.act("end")
        self.assertIsNone(self.app.view()["pending"]["point"])
        self.app.wallet = self.wallet
        self.assertIsNone(self.act("retry")["active"])


class WalletTests(unittest.TestCase):
    @staticmethod
    def resp(code=200, body=None):
        r = Mock(status_code=code); r.json.return_value = body
        return r

    def test_patch_only_location_then_reads_back(self):
        point = {"latitude": A["latitude"], "longitude":A["longitude"]}
        session = Mock()
        body = {"id":CID, "merchantLocations":[point], "messages":[{"id":"leave-intact"}]}
        session.request.side_effect = [self.resp(body=body),self.resp(body=body)]
        GoogleWallet(CID,session).replace(A)
        sent, received = session.request.call_args_list
        self.assertEqual(sent.args[0], "PATCH")
        self.assertEqual(sent.kwargs["json"],{"merchantLocations":[point]})
        self.assertEqual(received.args[0], "GET")

    def test_clear_sends_empty_array_and_accepts_omitted_response_field(self):
        s=Mock(); s.request.return_value=self.resp(body={"id":CID})
        GoogleWallet(CID,s).replace(None)
        self.assertEqual(s.request.call_args_list[0].kwargs["json"], {"merchantLocations":[]})

    def test_stale_read_does_not_report_success(self):
        s=Mock(); s.request.return_value=self.resp(body={"id":CID})
        with self.assertRaises(NotConfirmed): GoogleWallet(CID,s).replace(A)

    def test_errors_do_not_echo_sensitive_response_bodies(self):
        s=Mock(); s.request.return_value=self.resp(403,body={"token":"never show"})
        with self.assertRaisesRegex(NotConfirmed,"HTTP 403") as ctx:
            GoogleWallet(CID,s).replace(A)
        self.assertNotIn("never show", str(ctx.exception))
        self.assertEqual(s.request.call_count, 1)

    def test_no_redirects_and_invalid_id_refused(self):
        s=Mock(); s.request.return_value=self.resp(302,{})
        with self.assertRaises(NotConfirmed): GoogleWallet(CID,s).replace(A)
        self.assertFalse(s.request.call_args.kwargs["allow_redirects"])
        with self.assertRaises(Rejected): GoogleWallet("https://elsewhere.example/",s)


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "google-credentials.json"
        self.account = "fixture@fixture-project.iam.gserviceaccount.com"
        self.data = dict(type="service_account", client_email=self.account,
                         token_uri="https://oauth2.googleapis.com/token",
                         private_key="-----BEGIN PRIVATE KEY-----\nfixture")
        self.wallet = Mock()
        self.wallet.verify_pair.return_value = 0
        self.factory = Mock(return_value=self.wallet)
        self.setup = CredentialSetup(self.path, CID, "12345.publico", self.account, self.factory)
        self.app = Checkin(Path(self.tmp.name)/"checkin-google.json", None, "google", self.setup)

    def test_requires_connection_and_does_not_stash_local_point(self):
        self.assertFalse(self.app.view()["connection_ready"])
        with self.assertRaises(NotConfirmed): self.app.change({"action":"new", **A})
        self.assertFalse(self.app.path.exists())

    def test_bad_account_and_token_uri_refused_without_write(self):
        for change in ({"client_email":"other@example.com"}, {"token_uri":"https://other.example/token"}, {"universe_domain":"other.example"}):
            with self.assertRaises(Rejected): self.app.connect({"credential":dict(self.data, **change)})
        self.factory.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_read_verification_then_private_storage_and_reconnect(self):
        result = self.app.connect({"credential":self.data})
        self.assertTrue(result["connection_ready"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.wallet.verify_pair.assert_called_once_with("12345.publico")
        self.wallet.replace.assert_not_called()
        self.assertNotIn("private_key", json.dumps(result))
        self.app.connect({"retry":True})
        self.assertEqual(self.wallet.verify_pair.call_count, 2)

    def test_failed_verification_never_overwrites_existing_file(self):
        self.app.connect({"credential":self.data})
        old = self.path.read_bytes()
        self.wallet.verify_pair.side_effect = NotConfirmed("invalid class")
        with self.assertRaises(NotConfirmed):
            self.app.connect({"credential":dict(self.data, private_key="-----BEGIN PRIVATE KEY-----\nnewfixture")})
        self.assertEqual(self.path.read_bytes(), old)

    def test_actual_pair_validation_uses_get_only(self):
        s=Mock()
        s.request.side_effect=[WalletTests.resp(body={"id":CID,"merchantLocations":[]}),
                               WalletTests.resp(body={"id":"12345.publico","classId":CID,"state":"ACTIVE"})]
        self.assertEqual(GoogleWallet(CID,s).verify_pair("12345.publico"),0)
        self.assertEqual([c.args[0] for c in s.request.call_args_list],["GET","GET"])
        s.request.side_effect=[WalletTests.resp(body={"id":CID}),
            WalletTests.resp(body={"id":"12345.publico","classId":CID,"state":"ACTIVE","merchantLocations":[{"latitude":1,"longitude":2}]})]
        with self.assertRaises(NotConfirmed): GoogleWallet(CID,s).verify_pair("12345.publico")


    def test_google_documented_active_forms(self):
        for state in ({}, {"state":"ACTIVE"}, {"state":"active"}):
            with self.subTest(state=state):
                session=Mock()
                session.request.side_effect=[WalletTests.resp(body={"id":CID}),
                    WalletTests.resp(body={"id":"12345.publico","classId":CID,**state})]
                self.assertEqual(GoogleWallet(CID,session).verify_pair("12345.publico"),0)
                self.assertEqual([c.args[0] for c in session.request.call_args_list],["GET","GET"])

    def test_pair_fails_closed_for_wrong_identity_and_explicit_nonactive(self):
        for fields,error in [
            ({"id":"12345.outro"}, "identificador"),
            ({"classId":"12345.outra"}, "outra classe"),
            *[({"state":state},"não está ativo") for state in
              ("INACTIVE","inactive","EXPIRED","expired","COMPLETED","completed","STATE_UNSPECIFIED",None,"")],
        ]:
            with self.subTest(fields=fields):
                session=Mock()
                session.request.side_effect=[WalletTests.resp(body={"id":CID}),
                    WalletTests.resp(body={"id":"12345.publico","classId":CID,"state":"ACTIVE",**fields})]
                with self.assertRaisesRegex(NotConfirmed,error):
                    GoogleWallet(CID,session).verify_pair("12345.publico")
                self.assertEqual([c.args[0] for c in session.request.call_args_list],["GET","GET"])



class NoticeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.clock=1700000000
        self.setup=Mock(ready=True,object_id="12345.publico");self.setup.path=Path(self.tmp.name)/"key"
        self.wallet=Mock()
        self.app=Checkin(Path(self.tmp.name)/"state.json",self.wallet,"google",setup=self.setup,clock=lambda:self.clock)
    def payload(self,i=1,**kwargs):
        return {"action":"send","id":f"{i:032x}","category":"local","title":"Loja pop-up","body":"Hoje na praça","expires":self.clock+3600,"confirmed":True,**kwargs}
    def test_durable_reservation_then_single_post_and_idempotent(self):
        def persisted(object_id,row):
            self.assertEqual(self.app._read()["notices"][0]["status"],"pending")
            self.assertEqual(object_id,"12345.publico")
            self.assertEqual(row["message"]["messageType"],"TEXT_AND_NOTIFY")
        self.wallet.post_notice.side_effect=persisted
        data=self.app.notice(self.payload())
        self.assertEqual(data["notice_history"][0]["status"],"sent")
        self.assertEqual(data["notice_remaining"],2)
        self.app.notice(self.payload())
        self.wallet.post_notice.assert_called_once()
        with self.assertRaises(Rejected):self.app.notice(self.payload(title="Mudou"))
    def test_rolling_limit_is_shared_by_categories_and_survives_restart(self):
        for i,c in enumerate(("local","promocao","site")):self.app.notice(self.payload(i,category=c))
        restored=Checkin(self.app.path,self.wallet,"google",setup=self.setup,clock=lambda:self.clock)
        self.assertEqual(restored.view()["notice_remaining"],0)
        with self.assertRaisesRegex(Rejected,"Limite"):restored.notice(self.payload(99))
        self.clock+=86401
        self.assertEqual(restored.view()["notice_remaining"],3)
        restored.notice(self.payload(99))
        self.assertEqual(self.wallet.post_notice.call_count,4)
    def test_ambiguous_post_blocks_replay_and_reconcile_is_read_only(self):
        self.wallet.post_notice.side_effect=NotConfirmed("timeout")
        with self.assertRaises(NotConfirmed):self.app.notice(self.payload())
        self.assertEqual(self.app.view()["notice_history"][0]["status"],"pending")
        self.app.notice(self.payload()) # same ID cannot send twice
        with self.assertRaises(Rejected):self.app.notice(self.payload(2))
        self.wallet._posted.return_value=True
        self.assertEqual(self.app.notice({"action":"reconcile"})["notice_history"][0]["status"],"sent")
        self.wallet.post_notice.assert_called_once()
    def test_wrong_mode_unconfirmed_and_bad_values_do_not_send(self):
        for payload in [self.payload(confirmed=False),self.payload(category="wrong"),self.payload(expires=self.clock-1),self.payload(body="")]:
            with self.assertRaises(Rejected):self.app.notice(payload)
        self.setup.ready=False
        with self.assertRaises(Rejected):self.app.notice(self.payload())
        self.wallet.post_notice.assert_not_called()
    def test_object_wire_format_and_reconciliation(self):
        session=Mock();adapter=GoogleWallet(CID,session)
        row={"message":{"id":"umdoislab-1","header":"Title","body":"Body","messageType":"TEXT_AND_NOTIFY"}}
        obj={"id":"12345.publico","classId":CID,"state":"active","messages":[row["message"]]}
        session.request.side_effect=[WalletTests.resp(body={"resource":obj}),WalletTests.resp(body=obj)]
        adapter.post_notice("12345.publico",row)
        post,get=session.request.call_args_list
        self.assertTrue(post.args[1].endswith("/genericObject/12345.publico/addMessage"))
        self.assertEqual(post.kwargs["json"],{"message":row["message"]})
        self.assertEqual(get.args[0],"GET")
    def test_cleanup_only_owned_expired_preserves_foreign_messages(self):
        session=Mock();adapter=GoogleWallet(CID,session)
        owned={"id":"own","header":"Title","body":"Body"};others=[{"id":str(i)} for i in range(9)]
        base={"id":"12345.publico","classId":CID,"state":"ACTIVE"}
        session.request.side_effect=[WalletTests.resp(body={**base,"messages":[owned,*others]}),
            WalletTests.resp(body={**base,"messages":others}),WalletTests.resp(body={**base,"messages":others})]
        adapter.prepare_notice("12345.publico",[{"id":"own","status":"sent","expires":self.clock-1,"message":owned}],self.clock)
        self.assertEqual(session.request.call_args_list[1].kwargs["json"],{"messages":others})



class HttpTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app=Checkin(Path(tmp.name)/"state.json",SimulatedWallet(),"simulado")
        self.s=ThreadingHTTPServer(("127.0.0.1",0),handler(app))
        self.addCleanup(self.s.server_close)
        self.worker=threading.Thread(target=self.s.serve_forever,daemon=True); self.worker.start()
        self.addCleanup(self.s.shutdown)
        self.base="http://127.0.0.1:"+str(self.s.server_port)

    def test_ingress_requires_gateway_and_exact_operator(self):
        self.assertFalse(trusted_ingress("127.0.0.1", "marco-fixture", "marco-fixture"))
        self.assertFalse(trusted_ingress("172.30.32.2", "outro", "marco-fixture"))
        self.assertFalse(trusted_ingress("172.30.32.2", "", ""))
        self.assertTrue(trusted_ingress("172.30.32.2", "marco-fixture", "marco-fixture"))

    def test_ingress_stripped_and_full_prefix_paths(self):
        for prefix in ("/api/hassio_ingress/token", "/api/hassio_ingress/token/"):
            self.assertEqual(request_path("/api/state", prefix), ("/api/state", "/api/hassio_ingress/token/"))
            self.assertEqual(request_path("/api/hassio_ingress/token/api/state", prefix),
                             ("/api/state", "/api/hassio_ingress/token/"))
            self.assertEqual(request_path("/api/hassio_ingress/token", prefix)[0], "/")
            self.assertIsNone(request_path("/api/hassio_ingress/other/api/state", prefix))
            self.assertIsNone(request_path("/api/state", "/bad"))
            self.assertIsNone(request_path("/api//state", prefix))
    def test_real_http_entry_point_and_same_origin_write(self):
        with urllib.request.urlopen(self.base+"/") as res:
            page=res.read().decode()
            self.assertEqual(res.headers["Cache-Control"],"no-store")
        token=re.search(r'<meta name="checkin-token" content="([0-9a-f]{64})">',page).group(1)
        self.assertIn("Check-in de loja pop-up",page)
        with urllib.request.urlopen(self.base+"/app.js") as res:
            self.assertIn(b"tile.openstreetmap.org",res.read())
        for path in ("/ds/tokens.css","/ds/components.css","/ds/register.js","/ds/components/ds-app-shell.js",
                     "/ds/components/ds-dialog.js","/map/leaflet.js","/map/leaflet.css","/logo.png","/api/health"):
            with urllib.request.urlopen(self.base+path) as res:
                self.assertEqual(res.status, 200)
        self.assertIn('<ds-app-shell>',page)
        self.assertIn('alt="UmDoisLab"',page)
        self.assertNotIn('alt="Fábrica de Ideias"',page)
        self.assertIn('<ds-dialog',page)
        self.assertIn('<form id="new" hidden>',page)
        address = "Referência fictícia, 123"
        data=json.dumps({"action":"new",**A,"address":address}).encode()
        def req(token):
            return urllib.request.Request(self.base+"/api/checkin",data,headers={"Content-Type":"application/json","X-Checkin-Token":token})
        with self.assertRaises(HTTPError) as ctx:
            urllib.request.urlopen(req("wrong"))
        self.assertEqual(ctx.exception.code,403)
        with urllib.request.urlopen(req(token)) as res:
            self.assertEqual(json.load(res)["active"],{**A,"address":address})
        with urllib.request.urlopen(self.base+"/api/state") as res:
            self.assertEqual(json.load(res)["active"],{**A,"address":address})


if __name__=="__main__":
    unittest.main()
