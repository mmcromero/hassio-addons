import copy,tempfile,json,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from gateway import Broker,principal
from manual_access import ManualPolicy,DEFAULTS,READ,WRITE
from wallet_adapter import URL,WALLET,WALLET_READ
class WalletAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_modes_exact_action_and_no_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"wallet.key"; p.write_text("k"*43);p.chmod(0o600)
            route={"url":URL,"header":"Authorization","credential_file":str(p),"tools":sorted(WALLET)}
            cfg={"identities":{"Dot":{"sha256":"a"*64,"routes":{"wallet":route}},"Muse":{"sha256":"b"*64,"routes":{}}}}
            opts=copy.deepcopy(DEFAULTS);opts["dot"]["wallet"]=READ;opts["muse"]["wallet"]=WRITE
            b=Broker(cfg,manual_policy=ManualPolicy(opts));calls=[]
            def handle(req):
                calls.append((req.url.path,json.loads(req.content or b"null")))
                self.assertEqual(req.url.host,"local-umdoislab-wallet-checkin")
                self.assertEqual(req.headers["authorization"],"Bearer "+p.read_text())
                if req.url.path.endswith("/count"):return httpx.Response(200,json={"saved_objects":2,"object_ids":["private"]})
                return httpx.Response(200,json={"notice_remaining":2,"history":[],"credential":"private"})
            real=httpx.AsyncClient
            scope=principal.set("Dot")
            try:
                self.assertEqual(set(b.route("wallet")["tools"]),WALLET_READ)
                args={"operationId":"fixture-notice","category":"local","title":"Fixture","body":"fixture","expires":123,"confirmed":True}
                with patch("wallet_adapter.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
                    r=await b.invoke("wallet","wallet_contagem",{})
                    self.assertEqual(r.structuredContent,{"saved_objects":2})
                    self.assertTrue((await b.invoke("wallet","wallet_enviar_aviso",args)).isError)
                    opts["dot"]["wallet"]=WRITE;b=Broker(cfg,manual_policy=ManualPolicy(opts))
                    bad=dict(args);bad.pop("confirmed")
                    self.assertTrue((await b.invoke("wallet","wallet_enviar_aviso",bad)).isError)
                    r=await b.invoke("wallet","wallet_enviar_aviso",args)
                    self.assertFalse(r.isError)
                    self.assertNotIn("private",r.model_dump_json())
                    self.assertEqual(len(calls),2)
                    self.assertEqual(len(calls[1][1]["id"]),32)
                    self.assertNotIn("operationId",calls[1][1])
            finally:principal.reset(scope)
            scope=principal.set("Muse")
            try:self.assertTrue((await b.invoke("wallet","wallet_status",{})).isError)
            finally:principal.reset(scope)
            self.assertNotIn("wallet_connect",WALLET)
