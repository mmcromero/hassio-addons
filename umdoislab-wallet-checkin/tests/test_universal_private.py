import http.client,json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock
from http.server import ThreadingHTTPServer
from checkin import Checkin,SimulatedWallet
from universal_private import HOST,BASE,KEY_FILE,private_handler,read_key
KEY="s"*43
class PrivateTests(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.app=Checkin(Path(tmp)/"data.json",SimulatedWallet(),"simulado")
        self.app.individual_status=Mock(return_value={"prepared":True,"active":True,"saved_objects":2,"issued_objects":3,"object_ids":["secret"],"as_of":1})
        self.app.notice=Mock(return_value={"notice_remaining":2,"notice_history":[]})
        self.httpd=ThreadingHTTPServer(("127.0.0.1",0),private_handler(self.app,KEY))
        threading.Thread(target=self.httpd.serve_forever,daemon=True).start()
        self.addCleanup(self.httpd.server_close);self.addCleanup(self.httpd.shutdown)
    def call(self,path,data=None,*,key=KEY,host=HOST):
        c=http.client.HTTPConnection("127.0.0.1",self.httpd.server_port,timeout=3)
        try:
            headers={"Host":host,"Content-Type":"application/json"}
            if key:headers["Authorization"]="Bearer "+key
            c.request("GET" if data is None else "POST",BASE+path,body=None if data is None else json.dumps(data),headers=headers)
            r=c.getresponse(); return r.status,json.loads(r.read())
        finally:c.close()
    def test_identity_fixed_routes_and_read_projection(self):
        self.assertEqual(self.call("status",key=None)[0],401)
        self.assertEqual(self.call("status",host="outside.invalid")[0],404)
        self.assertEqual(self.call("status?x=1")[0],404)
        self.assertEqual(self.call("connect",{"confirmed":True})[0],404)
        self.assertEqual(self.call("count"),(200,{"prepared":True,"active":True,"saved_objects":2,"issued_objects":3,"as_of":1}))
        self.assertEqual(self.call("status")[1]["favorites_count"],0)
    def test_change_requires_confirmation_and_preserves_original_panel(self):
        d={"name":"fixture","latitude":-23.5,"longitude":-46.6}
        self.assertEqual(self.call("new-location",d)[0],400)
        self.assertIsNone(self.app.view()["active"])
        self.assertEqual(self.call("new-location",{**d,"confirmed":True,"remember":True})[0],200)
        self.assertEqual(self.app.view()["active"]["name"],"fixture")
        self.assertEqual(self.call("locations")[1]["active"]["name"],"fixture")
        self.assertEqual(self.call("end-location",{"confirmed":True})[0],200)
        self.assertIsNone(self.app.view()["active"])
    def test_notice_explicit_only_no_external_fixture(self):
        a={"id":"a"*32,"category":"local","title":"fixture","body":"fixture","expires":123}
        self.assertEqual(self.call("send-notice",a)[0],400)
        self.app.notice.assert_not_called()
        self.assertEqual(self.call("send-notice",{**a,"confirmed":True})[0],200)
        self.app.notice.assert_called_once_with({"action":"send",**a,"confirmed":True})
    def test_key_permissions(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"secret";p.write_text(KEY+"\n");p.chmod(0o600)
            self.assertEqual(read_key(p),KEY)
            p.chmod(0o644)
            with self.assertRaisesRegex(ValueError,"identity"):read_key(p)

    def test_private_token_uses_persistent_addon_data_not_unmapped_config(self):
        self.assertEqual(KEY_FILE,Path("/data/universal-mcp-token"))
        config=Path(__file__).resolve().parent.parent.joinpath("config.yaml").read_text()
        self.assertIn("8101/tcp: null",config)
        self.assertIn("universal_enabled: false",config)

    def test_catalog_identity_host_and_inactive_defaults(self):
        self.assertEqual(HOST,"45c28620-umdoislab-wallet-checkin:8101")
        self.assertEqual(self.call("status",host="local-umdoislab-wallet-checkin:8101")[0],404)
        self.assertEqual(self.call("status",host="45c28620-umdoislab-wallet-checkin")[0],404)
        self.assertEqual(self.call("status")[0],200)
        config=Path(__file__).resolve().parent.parent.joinpath("config.yaml").read_text()
        self.assertIn("slug: umdoislab_wallet_checkin",config)
        self.assertIn('name: "Fábrica de Ideias - ',config)
        self.assertIn('panel_title: "Fábrica de Ideias - ',config)
        self.assertIn("boot: manual",config)
        self.assertIn("emissao_publica: false",config)
        self.assertNotIn("ingress_entry",config)
