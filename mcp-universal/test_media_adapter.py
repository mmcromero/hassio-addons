import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from gateway import Broker,principal
from manual_access import ManualPolicy,DEFAULTS,READ,WRITE
from media_adapter import URL,MEDIA,MEDIA_READ,media_args

class MediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_route_actor_mode_projection_and_write(self):
        with tempfile.TemporaryDirectory() as d:
            key=Path(d)/"media.key";key.write_text("synthetic-key-"+("x"*40));key.chmod(0o600)
            route={"url":URL,"header":"X-Bridge-Key","credential_file":str(key),"tools":sorted(MEDIA)}
            cfg={"identities":{"Dot":{"sha256":"a"*64,"routes":{"midias":route}},"Muse":{"sha256":"b"*64,"routes":{}}}}
            opts=copy.deepcopy(DEFAULTS)
            opts["dot"]["midias"]=READ
            opts["muse"]["midias"]=WRITE
            b=Broker(cfg,manual_policy=ManualPolicy(opts))
            calls=[]
            def handle(req):
                calls.append((req.method,req.url.path,dict(req.url.params),json.loads(req.content or b"null")))
                self.assertEqual(req.url.host,"45c28620-umdoislab-media-bridge")
                self.assertEqual(req.headers["X-Bridge-Key"],key.read_text())
                if req.url.path=="/v2/items":
                    return httpx.Response(200,json={"total":3,"items":[{"name":x,"type":"image/png","secret":"private","exif":{"gps":"private"}} for x in ("a","b","c")],"token":"private"})
                if req.url.path=="/v1/move":return httpx.Response(200,json={"dry_run":False,"operation_id":"a"*32,"sha256":"b"*64})
                return httpx.Response(404)
            real=httpx.AsyncClient
            t=principal.set("Dot")
            try:
                self.assertEqual(set(b.route("midias")["tools"]),MEDIA_READ)
                with self.assertRaises(PermissionError):b.route("midias","midias_mover")
                self.assertTrue((await b.invoke("midias","midias_mover",{"source":"a","destination":"b","apply":True,"confirmed":True})).isError)
                with patch("media_adapter.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
                    result=await b.invoke("midias","midias_listar_itens",{"library":"products","limit":1,"offset":1})
                    self.assertFalse(result.isError)
                    self.assertEqual(result.structuredContent["items"],[{"name":"b","type":"image/png"}])
                    self.assertEqual(result.structuredContent["next_offset"],2)
                    self.assertNotIn("private",result.model_dump_json())
                    self.assertTrue((await b.invoke("midias","midias_metadados",{"path":"../secret"})).isError)
                    opts["dot"]["midias"]=WRITE
                    b=Broker(cfg,manual_policy=ManualPolicy(opts))
                    self.assertTrue((await b.invoke("midias","midias_mover",{"source":"a","destination":"b","apply":True})).isError)
                    receipt=await b.invoke("midias","midias_mover",{"source":"a","destination":"b","apply":True,"confirmed":True})
                    self.assertFalse(receipt.isError)
                    self.assertEqual(calls[-1][3],{"source":"a","destination":"b","apply":True,"confirmation":"MOVER"})
                    self.assertEqual(len(calls),2)
            finally:principal.reset(t)
            t=principal.set("Muse")
            try:self.assertTrue((await b.invoke("midias","midias_status",{})).isError)
            finally:principal.reset(t)
            bad=copy.deepcopy(cfg);bad["identities"]["Dot"]["routes"]["midias"]["url"]="http://127.0.0.1:8090"
            with self.assertRaises(ValueError):Broker(bad,manual_policy=ManualPolicy(opts))

    async def test_preview_uses_image_content_and_rejects_wrong_mime(self):
        import base64
        from media_adapter import media_request
        from mcp import types
        png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aFa0AAAAASUVORK5CYII=")
        with tempfile.TemporaryDirectory() as d:
            key=Path(d)/"media.key";key.write_text("k"*43);key.chmod(0o600)
            route={"url":URL,"header":"X-Bridge-Key","credential_file":str(key),"tools":["midias_preview"]}
            real=httpx.AsyncClient
            mime="image/png"
            def handle(req):
                self.assertEqual(dict(req.url.params),{"path":"a.png","size":"small"})
                return httpx.Response(200,json={"mime":mime,"bytes":len(png),"base64":base64.b64encode(png).decode()})
            with patch("media_adapter.httpx.AsyncClient",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
                result=await media_request(route,"midias_preview",{"path":"a.png"},lambda:None)
                self.assertIsInstance(result.content[0],types.ImageContent)
                mime="image/jpeg"
                with self.assertRaisesRegex(ValueError,"Preview bytes invalid"):
                    await media_request(route,"midias_preview",{"path":"a.png"},lambda:None)

    def test_purge_reset_and_raw_proxy_not_available(self):
        self.assertFalse(any(x in n for n in MEDIA for x in ("purge","reset","proxy")))
        self.assertEqual(media_args("midias_quarentena",{"path":"a.jpg"}),{"path":"a.jpg"})
        with self.assertRaises(PermissionError):media_args("midias_mover",{"source":"a","destination":"a/b","apply":True,"confirmed":True})
        with self.assertRaises(PermissionError):media_args("midias_categoria",{"library":"products","action":"archive","name":"x","confirmed":True})
