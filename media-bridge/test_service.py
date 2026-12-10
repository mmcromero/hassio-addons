import hashlib
import json
import os
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from service import AuditLog, BridgeError, DecisionQueue, FileBrowserClient, LocalInventoryStore, ManifestSnapshotStore, MediaBridge, N8nManifestClient, ReviewStore, ProductReviewStore, SelectiveCleanup, LibraryCatalog, build_handler, safe_relative_path


class FakeClient:
    source = "default"

    def __init__(self):
        self.calls = []
        self.deleted = set()

    def verify_identity(self, username, expected_scope):
        self.calls.append(("verify_identity", username, expected_scope))
        return {"username": username, "scope": expected_scope, "delete": True}

    def list_items(self, path):
        self.calls.append(("list", path))
        return {"items": []}

    def search(self, path, query, limit=1000, newer_than=None, older_than=None):
        self.calls.append(("search", path, query, limit, newer_than, older_than))
        return [{"path": "/" + path + "/sample.jpg", "size": 123, "type": "image/jpeg"}]

    def metadata(self, path):
        self.calls.append(("metadata", path))
        if path in self.deleted:
            raise BridgeError("Recurso não encontrado", 404)
        return {"path": path, "type": "directory" if path in ("_QUARENTENA", "_TESTE_OPERACIONAL") else "image/jpeg"}

    def sha256(self, path):
        self.calls.append(("sha256", path))
        return "a" * 64

    def create_folder(self, path):
        self.calls.append(("mkdir", path))
        return {"created": path}

    def move(self, source, destination):
        self.calls.append(("move", source, destination))
        return {"succeeded": [{"fromPath": source, "toPath": destination}]}

    def delete_resource(self, path):
        self.calls.append(("delete", path))
        self.deleted.add(path)
        return {}


class PathPolicyTests(unittest.TestCase):
    def test_accepts_relative_paths(self):
        self.assertEqual(safe_relative_path("Fotos/2025"), "Fotos/2025")

    def test_rejects_escape_and_absolute_paths(self):
        for value in ("../secret", "Fotos/../../secret", "/MIDIAS2", "a\\b", "a//b", ".hidden"):
            with self.subTest(value=value), self.assertRaises(BridgeError):
                safe_relative_path(value)

    def test_rejects_empty_and_non_string(self):
        for value in ("", None, 42):
            with self.subTest(value=value), self.assertRaises(BridgeError):
                safe_relative_path(value)


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.tmp = tempfile.TemporaryDirectory()
        self.audit_path = os.path.join(self.tmp.name, "audit.jsonl")
        self.bridge = MediaBridge(self.client, AuditLog(self.audit_path), "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")

    def tearDown(self):
        self.tmp.cleanup()

    def test_search_is_read_only_and_scoped_to_requested_folder(self):
        result = self.bridge.search("Fotos de 2025", "type:image", limit=500,
                                    newer_than=1767225600, older_than=1798761600)
        self.assertEqual(result[0]["type"], "image/jpeg")
        self.assertEqual(self.client.calls, [(
            "search", "Fotos de 2025", "type:image", 500, 1767225600, 1798761600)])

    def test_search_rejects_invalid_path_query_and_limit(self):
        for args in (("../fora", "type:image", 100), ("Fotos", "x", 100),
                     ("Fotos", "type:image", 1001)):
            with self.subTest(args=args), self.assertRaises(BridgeError):
                self.bridge.search(args[0], args[1], limit=args[2])
        self.assertEqual(self.client.calls, [])

    def test_move_is_dry_run_by_default(self):
        result = self.bridge.move("Fotos/a.jpg", "Produtos/Pracinha/a.jpg")
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.client.calls, [])

    def test_move_requires_explicit_confirmation(self):
        with self.assertRaises(BridgeError):
            self.bridge.move("Fotos/a.jpg", "Produtos/a.jpg", apply=True)
        self.assertEqual(self.client.calls, [])

    def test_move_applies_and_audits(self):
        result = self.bridge.move("Fotos/a.jpg", "Produtos/a.jpg",
                                  apply=True, confirmation="MOVER")
        self.assertFalse(result["dry_run"])
        self.assertEqual(self.client.calls, [
            ("verify_identity", "catalogo-bridge", "/MIDIAS2/UMDOISLAB-ACERVO"),
            ("metadata", "Fotos/a.jpg"),
            ("sha256", "Fotos/a.jpg"),
            ("move", "Fotos/a.jpg", "Produtos/a.jpg"),
            ("sha256", "Produtos/a.jpg"),
        ])
        with open(self.audit_path, encoding="utf-8") as handle:
            started = json.loads(handle.readline())
            completed = json.loads(handle.readline())
        self.assertEqual(started["action"], "move")
        self.assertEqual(started["result"], "started")
        self.assertEqual(completed["result"], "success")
        self.assertEqual(completed["sha256"], "a" * 64)
        self.assertNotIn("token", started)
        self.assertNotIn("token", completed)

    def test_quarantine_dry_run_does_not_mutate(self):
        result = self.bridge.quarantine("Fora-do-catalogo/a.jpg")
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.client.calls, [])
        self.assertTrue(result["destination"].startswith("_QUARENTENA/"))

    def test_quarantine_apply_moves_only_after_confirmation(self):
        result = self.bridge.quarantine("Fora/a.jpg", apply=True, confirmation="QUARENTENA")
        self.assertFalse(result["dry_run"])
        self.assertEqual(self.client.calls, [
            ("verify_identity", "catalogo-bridge", "/MIDIAS2/UMDOISLAB-ACERVO"),
            ("metadata", "Fora/a.jpg"),
            ("sha256", "Fora/a.jpg"),
            ("metadata", "_QUARENTENA"),
            ("mkdir", "_QUARENTENA/" + result["operation_id"]),
            ("move", "Fora/a.jpg", result["destination"]),
            ("sha256", result["destination"]),
        ])

    def test_purge_quarantine_dry_run_does_not_mutate(self):
        path = "_QUARENTENA/" + "a" * 32 + "/duplicada.jpg"
        result = self.bridge.purge_quarantined_file(path)
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.client.calls, [])

    def test_purge_quarantine_requires_exact_quarantine_file_path(self):
        for path in ("Fotos/duplicada.jpg", "_QUARENTENA/arquivo.jpg",
                     "_QUARENTENA/" + "a" * 32 + "/sub/arquivo.jpg"):
            with self.subTest(path=path), self.assertRaises(BridgeError):
                self.bridge.purge_quarantined_file(path, apply=True,
                                                    confirmation="PURGAR_QUARENTENA")
        self.assertEqual(self.client.calls, [])

    def test_purge_quarantine_applies_and_verifies_absence(self):
        path = "_QUARENTENA/" + "a" * 32 + "/duplicada.jpg"
        result = self.bridge.purge_quarantined_file(
            path, apply=True, confirmation="PURGAR_QUARENTENA")
        self.assertFalse(result["dry_run"])
        self.assertEqual(self.client.calls, [
            ("verify_identity", "catalogo-bridge", "/MIDIAS2/UMDOISLAB-ACERVO"),
            ("metadata", path), ("sha256", path), ("delete", path), ("metadata", path)
        ])
        with open(self.audit_path, encoding="utf-8") as handle:
            records = [json.loads(line) for line in handle]
        self.assertEqual(records[0]["result"], "started")
        self.assertEqual(records[1]["result"], "success")
        self.assertEqual(records[1]["sha256"], "a" * 64)

    def test_purge_quarantine_rejects_directory(self):
        self.client.metadata = lambda path: {"path": path, "type": "directory"}
        path = "_QUARENTENA/" + "a" * 32 + "/duplicada.jpg"
        with self.assertRaises(BridgeError):
            self.bridge.purge_quarantined_file(
                path, apply=True, confirmation="PURGAR_QUARENTENA")
        self.assertNotIn(("delete", path), self.client.calls)

    def test_create_folder_is_dry_run_by_default(self):
        result = self.bridge.create_folder("Produtos/Pracinha")
        self.assertTrue(result["dry_run"])
        self.assertEqual(self.client.calls, [])

    def test_move_rejects_non_boolean_apply(self):
        with self.assertRaises(BridgeError):
            self.bridge.move("Fotos/a.jpg", "Produtos/a.jpg", apply="false")

    def test_move_rejects_incomplete_receipt(self):
        with self.assertRaises(BridgeError):
            self.bridge._require_complete_move({"succeeded": [], "failed": []})

    def test_move_rejects_nested_destination(self):
        with self.assertRaises(BridgeError):
            self.bridge.move("Fotos", "Fotos/2025/a.jpg")

    def test_move_rejects_directory_before_mutation(self):
        self.client.metadata = lambda path: {"path": path, "type": "directory"}
        with self.assertRaises(BridgeError):
            self.bridge.move("Fotos/2025", "Produtos/2025", apply=True, confirmation="MOVER")
        self.assertNotIn(("move", "Fotos/2025", "Produtos/2025"), self.client.calls)

    def test_move_rejects_hash_mismatch_after_mutation(self):
        hashes = iter(["a" * 64, "b" * 64])
        self.client.sha256 = lambda path: next(hashes)
        with self.assertRaises(BridgeError):
            self.bridge.move("Fotos/a.jpg", "Produtos/a.jpg", apply=True, confirmation="MOVER")
        self.assertIn(("move", "Fotos/a.jpg", "Produtos/a.jpg"), self.client.calls)
        with open(self.audit_path, encoding="utf-8") as handle:
            records = [json.loads(line) for line in handle]
        self.assertEqual(records[-1]["result"], "failed")

    def test_expected_scope_must_be_a_specific_working_subfolder(self):
        permissions = {"view": True, "download": True, "modify": True,
                       "create": True, "delete": True}
        for scope in ("/", "/MIDIAS2", "/MIDIAS2/../system", "/media/MIDIAS2/Copia"):
            with self.subTest(scope=scope):
                client = FileBrowserClient(
                    "http://db21ed7f-filebrowser-quantum:8072", "x" * 40
                )
                client.request = lambda *args, _scope=scope, **kwargs: {
                    "username": "catalogo-bridge",
                    "permissions": {"admin": False, "api": True,
                                    "share": False, "realtime": False},
                    "scopes": [{"scope": _scope, "permissions": permissions}],
                }
                with self.assertRaises(BridgeError):
                    client.verify_identity("catalogo-bridge", scope)

    def test_specific_midias2_subfolder_scope_is_accepted(self):
        permissions = {"view": True, "download": True, "modify": True,
                       "create": True, "delete": True}
        client = FileBrowserClient(
            "http://db21ed7f-filebrowser-quantum:8072", "x" * 40
        )
        client.request = lambda *args, **kwargs: {
            "username": "catalogo-bridge",
            "permissions": {"admin": False, "api": True,
                            "share": False, "realtime": False},
            "scopes": [{"scope": "/MIDIAS2/CopiaFinal",
                        "permissions": permissions}],
        }
        result = client.verify_identity("catalogo-bridge", "/MIDIAS2/CopiaFinal")
        self.assertEqual(result["scope"], "/MIDIAS2/CopiaFinal")


class FileBrowserClientTests(unittest.TestCase):
    def test_rejects_ingress_port_and_non_internal_hostname(self):
        for url in ("http://db21ed7f-filebrowser-quantum:8071",
                    "http://db21ed7f-filebrowser-quantum.local.hass.io:8072"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                FileBrowserClient(url, "x" * 40)

    def test_discovers_dynamic_supervisor_ingress_prefix(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def geturl(self):
                return "http://db21ed7f-filebrowser-quantum:8072/api/hassio_ingress/" + "a" * 32 + "/"

        class Opener:
            def open(self, request, timeout):
                self.request = request
                return Response()

        client = FileBrowserClient(
            "http://db21ed7f-filebrowser-quantum:8072", "x" * 40
        )
        opener = Opener()
        client.bootstrap_opener = opener
        base_path = client.discover_base_path()
        self.assertEqual(base_path, "/api/hassio_ingress/" + "a" * 32)
        self.assertTrue(opener.request.full_url.endswith(":8072/"))

    def test_search_uses_scoped_quantum_search_endpoint(self):
        payload = b'[{"path":"/Fotos de 2025/a.jpg","size":123,"type":"image/jpeg"}]'

        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size):
                return payload

        class Opener:
            def open(self, request, timeout):
                self.request = request
                return Response()

        client = FileBrowserClient(
            "http://db21ed7f-filebrowser-quantum:8072", "x" * 40, source="Default"
        )
        client.base_path = "/api/hassio_ingress/" + "t" * 32
        opener = Opener()
        client.opener = opener
        result = client.search("Fotos de 2025", "type:image", limit=500)
        self.assertEqual(result[0]["size"], 123)
        self.assertEqual(opener.request.get_method(), "GET")
        parsed = urlsplit(opener.request.full_url)
        self.assertEqual(parsed.path, client.base_path + "/api/tools/search")
        query = parse_qs(parsed.query)
        self.assertEqual(query["query"], ["type:image"])
        self.assertEqual(query["scope"], ["Default:/Fotos de 2025"])
        self.assertEqual(query["limit"], ["500"])

    def test_delete_resource_uses_quantum_delete_endpoint(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size):
                return b""

        class Opener:
            def open(self, request, timeout):
                self.request = request
                return Response()

        client = FileBrowserClient(
            "http://db21ed7f-filebrowser-quantum:8072", "x" * 40
        )
        client.base_path = "/api/hassio_ingress/" + "t" * 32
        opener = Opener()
        client.opener = opener
        self.assertEqual(client.delete_resource("_QUARENTENA/" + "a" * 32 + "/x.jpg"), {})
        self.assertEqual(opener.request.get_method(), "DELETE")
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer " + "x" * 40)
        parsed = urlsplit(opener.request.full_url)
        self.assertEqual(parsed.path, client.base_path + "/api/resources")
        query = parse_qs(parsed.query)
        self.assertEqual(query["source"], ["default"])
        self.assertEqual(query["path"], ["/_QUARENTENA/" + "a" * 32 + "/x.jpg"])

    def test_sha256_streams_authenticated_download_endpoint(self):
        payload = b"umdoislab-media-bridge-test-payload"

        class Response:
            def __init__(self):
                self.offset = 0
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self, size):
                chunk = payload[self.offset:self.offset + min(size, 7)]
                self.offset += len(chunk)
                return chunk

        class Opener:
            def __init__(self):
                self.request = None
            def open(self, request, timeout):
                self.request = request
                return Response()

        client = FileBrowserClient(
            "http://db21ed7f-filebrowser-quantum:8072", "x" * 40
        )
        client.base_path = "/api/hassio_ingress/" + "t" * 32
        opener = Opener()
        client.opener = opener

        digest = client.sha256("Fotos/Produto A.jpg")

        self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
        self.assertEqual(opener.request.get_method(), "GET")
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer " + "x" * 40)
        parsed = urlsplit(opener.request.full_url)
        self.assertEqual(parsed.path, client.base_path + "/api/resources/download")
        query = parse_qs(parsed.query)
        self.assertEqual(query["source"], ["default"])
        self.assertEqual(query["file"], ["/Fotos/Produto A.jpg"])


class SearchHandlerTests(unittest.TestCase):
    def test_search_route_returns_scoped_read_only_results(self):
        client = FakeClient()
        tmp = tempfile.TemporaryDirectory()
        bridge = MediaBridge(client, AuditLog(os.path.join(tmp.name, "audit.jsonl")),
                             "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")
        api_key = "k" * 40
        server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(bridge, api_key))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        try:
            request = Request(base + "/v1/search?path=Fotos%20de%202025&query=type%3Aimage&limit=50",
                              headers={"X-Bridge-Key": api_key})
            with urlopen(request, timeout=3) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(payload[0]["type"], "image/jpeg")
            self.assertEqual(client.calls, [("search", "Fotos de 2025", "type:image", 50, None, None)])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
            tmp.cleanup()


class SafeModeHandlerTests(unittest.TestCase):
    def test_health_only_when_bridge_is_not_configured(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(None, ""))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        try:
            with urlopen(base + "/health", timeout=3) as response:
                health = json.loads(response.read().decode("utf-8"))
            self.assertTrue(health["ok"])
            self.assertFalse(health["configured"])
            with self.assertRaises(HTTPError) as raised:
                urlopen(base + "/v1/items", timeout=3)
            self.assertEqual(raised.exception.code, 503)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


class ReviewStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ReviewStore(os.path.join(self.tmp.name, 'reviews.jsonl'))
    def tearDown(self): self.tmp.cleanup()
    def test_save_all_three_manual_decisions(self):
        for decision in ("NAO_INTERESSA", "UM_DOIS_LAB_PRODUTOS", "UM_DOIS_LAB_INSTITUCIONAL"):
            saved = self.store.save("Fotos de 2025/" + decision + ".jpg", decision)
            self.assertEqual(saved["relevance_class"], decision)
        self.assertEqual(len(self.store.list_latest()), 3)
    def test_manual_decisions_reject_legacy_and_unknown_classes(self):
        for decision in ("1-2_LAB", "REVISAR", "APAGAR"):
            with self.subTest(decision=decision), self.assertRaises(BridgeError):
                self.store.save("Fotos de 2025/foto.jpg", decision)
    def test_manual_decision_rejects_extra_group(self):
        with self.assertRaises(BridgeError):
            self.store.save("Fotos de 2025/foto.jpg", "UM_DOIS_LAB_PRODUTOS", "BRINCOS")
    def test_reset_clears_all_local_classifications(self):
        self.store.save("Fotos de 2025/foto.jpg", "UM_DOIS_LAB_PRODUTOS")
        self.store.reset()
        self.assertEqual(self.store.list_latest(), {})
        self.assertEqual(os.stat(self.store.path).st_mode & 0o777, 0o600)
    def test_path_traversal_is_rejected(self):
        with self.assertRaises(BridgeError):
            self.store.save("../foto.jpg", "NAO_INTERESSA")


class TinderInventoryTests(unittest.TestCase):
    def test_inventory_scans_only_four_year_folders_and_ignores_sidecars_and_videos(self):
        class InventoryClient(FakeClient):
            def list_items(self, path):
                self.calls.append(("list", path))
                return {
                    "files": {
                        "Fotos de 2023": ["a.jpg", "a.jpg.supplemental-metadata.json", "clip.mp4"],
                        "Fotos de 2024": ["b.png"],
                        "Fotos de 2025": ["c.jpeg"],
                        "Fotos de 2026": ["d.webp"],
                    }.get(path, []),
                    "folders": {"Fotos de 2025": ["subpasta"]}.get(path, []),
                }
        client = InventoryClient()
        bridge = MediaBridge(client, AuditLog(os.path.join(tempfile.gettempdir(), "tinder-test-audit.jsonl")),
                             "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")
        result = bridge.tinder_images()
        self.assertEqual(result["paths"], [
            "Fotos de 2023/a.jpg", "Fotos de 2024/b.png",
            "Fotos de 2025/c.jpeg", "Fotos de 2026/d.webp"
        ])
        self.assertNotIn(("list", "Produtos UmDois3D"), client.calls)
        self.assertNotIn(("list", "Umdoislab"), client.calls)
        self.assertNotIn(("list", "Umdoislab - Brincos"), client.calls)
class GalleryStaticTests(unittest.TestCase):
    def test_gallery_html_is_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            reviews = ReviewStore(os.path.join(tmp, 'reviews.jsonl'))
            server = ThreadingHTTPServer(('127.0.0.1', 0), build_handler(None, 'k' * 40, reviews))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                request = Request('http://127.0.0.1:%d/' % server.server_address[1], headers={'X-Bridge-Key': 'k' * 40})
                with urlopen(request, timeout=3) as response:
                    body = response.read().decode('utf-8')
                    self.assertEqual(response.status, 200)
                    self.assertIn('Tinder de Categorias', body)
                    self.assertIn('Bibliotecas', body)
                    self.assertIn('Galeria', body)
                    self.assertIn('id="tinderBack"', body)
                    self.assertIn('cursor--;void showPhoto()', body)
                    self.assertIn('item?.category===c.id', body)
                    self.assertIn('item.category=receipt.category;cursor++', body)
                    self.assertIn('const TINDER_LOOKAHEAD=3;', body)
                    self.assertIn('img.decode()', body)
                    self.assertIn('id="cleanupBox"', body)
                    self.assertNotIn('>Tinder manual<', body)
                    self.assertNotIn('>Tinder de Produtos<', body)
                    self.assertIn('v2/decision', body)
                    self.assertIn('id="closeViewerX"', body)
                    self.assertIn('id="viewerPrevious"', body)
                    self.assertIn('id="viewerNext"', body)
                    self.assertIn('event.key==="ArrowLeft"', body)
                    self.assertIn('event.key==="ArrowRight"', body)
                    self.assertIn('viewerItems=Array.isArray(list)&&list.length?list:items.filter(galleryFilter)', body)
                    self.assertIn('@media(min-width:900px){.stage{height:clamp(360px,66dvh,820px);min-height:360px}}', body)
                    self.assertIn('.filterbar{margin-bottom:18px}', body)
                    self.assertIn('media.onclick=()=>openViewer(i,list)', body)
                    self.assertIn('.viewer .panel{width:100%;height:100%;max-width:none;max-height:none;min-height:0;overflow:hidden;display:flex;flex-direction:column;margin:0;padding:12px}', body)
                    self.assertIn('function pauseGalleryThumbs()', body)
                    self.assertIn('if(thumbCancelActive)thumbCancelActive()', body)
                    self.assertIn('function warmViewerVideos()', body)
                    self.assertIn('function releaseViewerCurrent(nextIndex)', body)
                    self.assertIn('const candidates=[viewerItems[viewerIndex-1],viewerItems[viewerIndex+1]].filter(item=>item?.kind==="video")', body)
                    self.assertIn('v.preload="metadata";v.muted=true;v.playsInline=true', body)
                    self.assertIn('function openViewer(item,list){pauseGalleryThumbs();clearViewerVideoCache();', body)
                    self.assertIn('if(view==="gallery")observeVideos()', body)
                    self.assertIn('id="viewerAutoplay" type="checkbox"', body)
                    self.assertIn('.viewer-autoplay{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-size:14px;cursor:pointer}', body)
                    self.assertIn('viewerIndex=-1,viewerAutoplay=false;', body)
                    self.assertIn('function showViewerItem(index,autoplay=false)', body)
                    self.assertIn('const playRequest=player.play()', body)
                    self.assertIn('function moveViewer(delta){if($("viewer").hidden)return;showViewerItem(viewerIndex+delta,viewerAutoplay)}', body)
                    self.assertIn('$("viewerAutoplay").addEventListener("change",()=>{viewerAutoplay=$("viewerAutoplay").checked})', body)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=3)

class N8nManifestClientTests(unittest.TestCase):
    def test_get_and_post_use_private_header_and_json(self):
        seen = []
        class LocalHandler(__import__("http.server").server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(("GET", self.path, self.headers.get("X-Hass-Source"), self.headers.get("X-Bridge-Key")))
                raw = json.dumps({"items": [], "totalAssets": 0}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                seen.append(("POST", self.path, self.headers.get("X-Hass-Source"), self.headers.get("X-Bridge-Key"), body))
                raw = json.dumps({"ok": True, "updated": len(body.get("row_ids", []))}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def log_message(self, *args): pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            client = N8nManifestClient("secret", "http://127.0.0.1:%d/webhook" % server.server_address[1])
            self.assertEqual(client.suggestions("core.ingress")["totalAssets"], 0)
            result = client.save_decision({"asset_path": "/Fotos/test.jpg", "row_ids": [12], "decision": "REVISAR"}, source="core.ingress")
            self.assertTrue(result["ok"])
            self.assertEqual(seen[0], ("GET", "/webhook/umdoislab-galeria-sugestoes", None, "secret"))
            self.assertEqual(seen[1][0:4], ("POST", "/webhook/umdoislab-galeria-decisao", None, "secret"))
            self.assertEqual(seen[1][4]["row_ids"], [12])
            self.assertNotIn("secret", seen[0][1])
            self.assertNotIn("secret", seen[1][1])
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)


    def test_http_error_preserves_sanitized_n8n_response_detail(self):
        class LocalHandler(__import__("http.server").server.BaseHTTPRequestHandler):
            def do_GET(self):
                raw = b"Origem interna nao autorizada."
                self.send_response(403); self.send_header("Content-Length", str(len(raw)))
                self.end_headers(); self.wfile.write(raw)
            def log_message(self, *args): pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            client = N8nManifestClient("secret", "http://127.0.0.1:%d/webhook" % server.server_address[1])
            with self.assertRaises(BridgeError) as raised:
                client.suggestions()
            self.assertEqual(raised.exception.status, 403)
            self.assertIn("Origem interna nao autorizada", str(raised.exception))
            self.assertNotIn("secret", str(raised.exception))
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)


class ManifestSnapshotStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ManifestSnapshotStore(os.path.join(self.tmp.name, "manifest.json"))
    def tearDown(self):
        self.tmp.cleanup()
    def test_atomic_persistent_snapshot_roundtrip(self):
        payload = {"totalRows": 2, "totalAssets": 1, "items": [
            {"asset_path": "/Fotos/foto.jpg", "row_ids": [1, 2], "pending_row_ids": [1, 2]}
        ]}
        result = self.store.save(payload)
        loaded = self.store.load()
        self.assertTrue(result["ok"])
        self.assertEqual(loaded["items"][0]["asset_path"], "/Fotos/foto.jpg")
        self.assertEqual(loaded["totalRows"], 2)
        self.assertEqual(loaded["sync_status"], "SYNCED")
        self.assertEqual(os.stat(self.store.path).st_mode & 0o777, 0o600)
    def test_duplicate_asset_paths_are_rejected(self):
        payload = {"items": [{"asset_path": "/Fotos/a.jpg"}, {"asset_path": "/Fotos/a.jpg"}]}
        with self.assertRaises(BridgeError):
            self.store.save(payload)
    def test_path_traversal_in_snapshot_is_rejected(self):
        with self.assertRaises(BridgeError):
            self.store.save({"items": [{"asset_path": "/Fotos/../secret.jpg"}]})


class DecisionQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.queue = DecisionQueue(os.path.join(self.tmp.name, "decisions.jsonl"))
    def tearDown(self):
        self.tmp.cleanup()
    def test_enqueue_is_durable_idempotent_and_acknowledged(self):
        first = self.queue.enqueue("/Fotos/a.jpg", [1, 2], "1-2_LAB")
        same = self.queue.enqueue("/Fotos/a.jpg", [1, 2], "1-2_LAB")
        self.assertEqual(first["decision_id"], same["decision_id"])
        self.assertEqual(len(self.queue.pending()["items"]), 1)
        result = self.queue.acknowledge([{"decision_id": first["decision_id"], "updated": 2, "verified": True}])
        self.assertEqual(result["confirmed"], 1)
        self.assertEqual(self.queue.status(first["decision_id"])["status"], "CONFIRMED")
        self.assertEqual(len(self.queue.pending()["items"]), 0)
        self.assertEqual(os.stat(self.queue.path).st_mode & 0o777, 0o600)
    def test_wrong_update_count_cannot_be_acknowledged(self):
        item = self.queue.enqueue("/Fotos/a.jpg", [1, 2], "NAO_INTERESSA")
        with self.assertRaises(BridgeError):
            self.queue.acknowledge([{"decision_id": item["decision_id"], "updated": 1, "verified": True}])
    def test_second_conflicting_pending_decision_is_rejected(self):
        self.queue.enqueue("/Fotos/a.jpg", [1], "NAO_INTERESSA")
        with self.assertRaises(BridgeError):
            self.queue.enqueue("/Fotos/a.jpg", [1], "1-2_LAB")


class GallerySyncEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.key = "k" * 40
        self.bridge = MediaBridge(FakeClient(), AuditLog(os.path.join(self.tmp.name, "audit.jsonl")),
                                  "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")
        self.snapshot = ManifestSnapshotStore(os.path.join(self.tmp.name, "manifest.json"))
        self.queue = DecisionQueue(os.path.join(self.tmp.name, "decisions.jsonl"))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
            build_handler(self.bridge, self.key, ReviewStore(os.path.join(self.tmp.name, "reviews.jsonl")),
                          None, self.snapshot, self.queue))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3); self.tmp.cleanup()
    def test_manifest_sync_requires_key_and_serves_persisted_snapshot(self):
        payload = {"totalRows": 1, "totalAssets": 1, "items":[
            {"asset_path":"/Fotos/a.jpg","row_ids":[1],"pending_row_ids":[1]}
        ]}
        body = json.dumps(payload).encode()
        with self.assertRaises(HTTPError) as denied:
            urlopen(Request(self.base+"/v1/manifest/sync",data=body,headers={"Content-Type":"application/json"},method="POST"),timeout=3)
        self.assertEqual(denied.exception.code,403)
        request = Request(self.base+"/v1/manifest/sync",data=body,
                          headers={"Content-Type":"application/json","X-Bridge-Key":self.key},method="POST")
        with urlopen(request,timeout=3) as response:
            self.assertEqual(response.status,200)
        with urlopen(Request(self.base+"/v1/suggestions",headers={"X-Bridge-Key":self.key}),timeout=3) as response:
            saved=json.loads(response.read().decode())
        self.assertEqual(saved["totalAssets"],1)
        self.assertEqual(saved["items"][0]["asset_path"],"/Fotos/a.jpg")
    def test_decision_queue_and_ack_endpoint(self):
        body=json.dumps({"asset_path":"/Fotos/test.jpg","row_ids":[42],"decision":"NAO_INTERESSA"}).encode()
        request=Request(self.base+"/v1/decision",data=body,
                        headers={"Content-Type":"application/json","X-Bridge-Key":self.key},method="POST")
        with urlopen(request,timeout=3) as response:
            queued=json.loads(response.read().decode())
        self.assertTrue(queued["queued"])
        decision_id=queued["decision_id"]
        with urlopen(Request(self.base+"/v1/decisions/pending",headers={"X-Bridge-Key":self.key}),timeout=3) as response:
            pending=json.loads(response.read().decode())
        self.assertEqual(pending["items"][0]["decision_id"],decision_id)
        ack=json.dumps({"decisions":[{"decision_id":decision_id,"updated":1,"verified":True}]}).encode()
        request=Request(self.base+"/v1/decisions/ack",data=ack,
                        headers={"Content-Type":"application/json","X-Bridge-Key":self.key},method="POST")
        with urlopen(request,timeout=3) as response:
            self.assertEqual(json.loads(response.read().decode())["confirmed"],1)
        with urlopen(Request(self.base+"/v1/decision-status?decision_id="+decision_id,
                             headers={"X-Bridge-Key":self.key}),timeout=3) as response:
            status=json.loads(response.read().decode())
        self.assertEqual(status["status"],"CONFIRMED")


class TinderTests(unittest.TestCase):
    def test_local_manual_classification_persists_without_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "reviews.jsonl")
            store = ReviewStore(path)
            store.save("Fotos de 2025/a.jpg", "UM_DOIS_LAB_PRODUTOS")
            self.assertEqual(ReviewStore(path).list_latest()["Fotos de 2025/a.jpg"]["relevance_class"], "UM_DOIS_LAB_PRODUTOS")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_tinder_scans_all_year_folders_and_resumes_after_post(self):
        with tempfile.TemporaryDirectory() as tmp:
            class Client(FakeClient):
                def list_items(self, path):
                    return {"files": {
                        "Fotos de 2023": ["a.jpg"],
                        "Fotos de 2024": ["b.jpg"],
                        "Fotos de 2025": ["c.jpg"],
                        "Fotos de 2026": ["d.jpg"],
                    }.get(path, []), "folders": []}
            bridge = MediaBridge(Client(), AuditLog(os.path.join(tmp, "audit")), "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")
            reviews = ReviewStore(os.path.join(tmp, "reviews"))
            snapshot = ManifestSnapshotStore(os.path.join(tmp, "manifest"))
            queue = DecisionQueue(os.path.join(tmp, "queue"))
            server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(bridge, "k"*40, reviews, None, snapshot, queue))
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                base = "http://127.0.0.1:%d" % server.server_address[1]
                headers = {"X-Bridge-Key": "k"*40, "Content-Type": "application/json"}
                def get():
                    with urlopen(Request(base + "/v1/tinder", headers=headers), timeout=3) as response:
                        return json.loads(response.read())
                def post(body):
                    with urlopen(Request(base + "/v1/tinder", data=json.dumps(body).encode(), headers=headers), timeout=3) as response:
                        return json.loads(response.read())
                initial = get()
                self.assertEqual(initial["total"], 4)
                self.assertEqual(initial["completed"], 0)
                self.assertEqual(initial["paths"], ["Fotos de 2023/a.jpg", "Fotos de 2024/b.jpg", "Fotos de 2025/c.jpg", "Fotos de 2026/d.jpg"])
                saved = post({"path": initial["paths"][0], "decision": "UM_DOIS_LAB_PRODUTOS"})
                self.assertEqual(saved["relevance_class"], "UM_DOIS_LAB_PRODUTOS")
                after = get()
                self.assertEqual(after["completed"], 1)
                self.assertEqual(len(after["paths"]), 3)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=3)

    def test_media_gallery_returns_all_photos_and_three_local_classifications(self):
        with tempfile.TemporaryDirectory() as tmp:
            class Client(FakeClient):
                def list_items(self, path):
                    return {"files": {"Fotos de 2023": ["a.jpg", "b.jpg", "c.jpg"],
                                      "Fotos de 2024": ["d.jpg"]}.get(path, []), "folders": []}
            bridge = MediaBridge(Client(), AuditLog(os.path.join(tmp, "audit")),
                                 "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")
            reviews = ReviewStore(os.path.join(tmp, "reviews"))
            reviews.save("Fotos de 2023/a.jpg", "NAO_INTERESSA")
            reviews.save("Fotos de 2023/b.jpg", "UM_DOIS_LAB_PRODUTOS")
            reviews.save("Fotos de 2024/d.jpg", "UM_DOIS_LAB_INSTITUCIONAL")
            server = ThreadingHTTPServer(("127.0.0.1", 0),
                build_handler(bridge, "k"*40, reviews,
                              inventory_store=LocalInventoryStore(os.path.join(tmp, "inventory"))))
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                base = "http://127.0.0.1:%d" % server.server_address[1]
                headers = {"X-Bridge-Key": "k"*40}
                with urlopen(Request(base + "/v1/media", headers=headers), timeout=3) as response:
                    gallery = json.loads(response.read())
                with urlopen(Request(base + "/v1/tinder", headers=headers), timeout=3) as response:
                    tinder = json.loads(response.read())
                self.assertEqual(gallery["total"], 4)
                self.assertEqual(len(gallery["paths"]), 4)
                self.assertEqual(gallery["pending"], 1)
                self.assertEqual(gallery["classified"], 3)
                self.assertEqual(gallery["categories"], {
                    "NAO_INTERESSA": 1,
                    "UM_DOIS_LAB_PRODUTOS": 1,
                    "UM_DOIS_LAB_INSTITUCIONAL": 1})
                self.assertEqual(tinder["paths"], ["Fotos de 2023/c.jpg"])
                self.assertEqual(tinder["total"], 4)
                self.assertEqual(tinder["completed"], 3)
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=3)

    def test_local_inventory_store_persists_four_year_roots_without_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            class Client(FakeClient):
                def list_items(self, path):
                    return {"files": {"Fotos de 2023": ["a.jpg"], "Fotos de 2024": ["b.jpg"],
                                     "Fotos de 2025": ["c.jpg"], "Fotos de 2026": ["d.jpg"]}.get(path, []),
                            "folders": []}
            bridge = MediaBridge(Client(), AuditLog(os.path.join(tmp, "audit")),
                                 "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo-bridge")
            store = LocalInventoryStore(os.path.join(tmp, "media_inventory.json"))
            saved = store.refresh(bridge)
            loaded = LocalInventoryStore(store.path).load()
            self.assertEqual(saved["total"], 4)
            self.assertEqual(loaded["source"], "filebrowser_annual_folders")
            self.assertEqual(loaded["paths"], saved["paths"])
            self.assertEqual(set(loaded["roots"]), {"Fotos de 2023", "Fotos de 2024", "Fotos de 2025", "Fotos de 2026"})
            self.assertEqual(os.stat(store.path).st_mode & 0o777, 0o600)

    def test_reset_clears_reviews_queue_and_legacy_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            reviews = ReviewStore(os.path.join(tmp, "reviews"))
            reviews.save("Fotos de 2025/a.jpg", "UM_DOIS_LAB_INSTITUCIONAL")
            queue = DecisionQueue(os.path.join(tmp, "queue"))
            queue.enqueue("/Fotos de 2025/a.jpg", [1], "NAO_INTERESSA")
            snapshot = ManifestSnapshotStore(os.path.join(tmp, "manifest"))
            snapshot.save({"items": [{"asset_path": "/Fotos de 2025/a.jpg"}]})
            server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(None, "k"*40, reviews, None, snapshot, queue))
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                base = "http://127.0.0.1:%d" % server.server_address[1]
                headers = {"X-Bridge-Key": "k"*40, "Content-Type": "application/json"}
                request = Request(base + "/v1/tinder/reset", data=json.dumps({"confirm": "ZERAR_CLASSIFICACOES"}).encode(), headers=headers)
                with urlopen(request, timeout=3) as response:
                    result = json.loads(response.read())
                self.assertTrue(result["reviews_cleared"])
                self.assertEqual(reviews.list_latest(), {})
                self.assertEqual(queue.list_latest(), [])
                self.assertEqual(snapshot.load()["items"], [])
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=3)

if __name__ == "__main__":
    unittest.main(verbosity=2)


class PostTriageTests(unittest.TestCase):
    def test_product_categories_do_not_replace_triage(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = ReviewStore(os.path.join(tmp, "reviews.jsonl"))
            p = ProductReviewStore(os.path.join(tmp, "product_reviews.jsonl"))
            path = "Fotos de 2023/a.jpg"
            r.save(path, "UM_DOIS_LAB_PRODUTOS")
            for category in p.ALLOWED:
                p.save(path, category)
                self.assertEqual(p.list_latest()[path]["relevance_class"], category)
            self.assertEqual(r.list_latest()[path]["relevance_class"], "UM_DOIS_LAB_PRODUTOS")
            with self.assertRaises(BridgeError):
                p.save(path, "NAO_INTERESSA")

    def test_twenty_pending_exact_count_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = ReviewStore(os.path.join(tmp, "reviews.jsonl"))
            inv = LocalInventoryStore(os.path.join(tmp, "inventory.json"))
            paths = ["Fotos de 2023/%d.dng" % i for i in range(20)]
            class Client(FakeClient):
                def list_items(self, path):
                    return {"files": [p.split("/")[-1] for p in paths if p.startswith(path + "/")]}
            b = MediaBridge(Client(), AuditLog(os.path.join(tmp, "audit.jsonl")), "/MIDIAS2/copia", "catalogo")
            clean = SelectiveCleanup(b, r, inv)
            plan = clean.pending_plan()
            with self.assertRaises(BridgeError):
                clean.mark_pending({"digest": "bad", "confirmation": "MARCAR 20"})
            self.assertEqual(r.list_latest(), {})
            self.assertEqual(clean.mark_pending({"digest": plan["digest"], "confirmation": "MARCAR 20"})["marked"], 20)
            self.assertEqual(len(r.list_latest()), 20)
            with self.assertRaises(BridgeError):
                clean.mark_pending({"digest": plan["digest"], "confirmation": "MARCAR 20"})

    def test_cleanup_uses_only_latest_rejected_and_stops_if_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = ReviewStore(os.path.join(tmp, "reviews.jsonl"))
            inv = LocalInventoryStore(os.path.join(tmp, "inventory.json"))
            class Client(FakeClient):
                def list_items(self, path):
                    return {"files": ["a.jpg", "b.jpg", "c.jpg"] if path == "Fotos de 2023" else []}
                def move(self, source, destination):
                    self.deleted.add(source)
                    return super().move(source, destination)
            client = Client()
            b = MediaBridge(client, AuditLog(os.path.join(tmp, "audit.jsonl")), "/MIDIAS2/copia", "catalogo")
            clean = SelectiveCleanup(b, r, inv)
            a, bpath, c = ("Fotos de 2023/" + name for name in ("a.jpg", "b.jpg", "c.jpg"))
            r.save(a, "NAO_INTERESSA")
            r.save(bpath, "NAO_INTERESSA")
            r.save(c, "UM_DOIS_LAB_INSTITUCIONAL")
            plan = clean.prepare()
            self.assertEqual(plan["paths"], [a, bpath])
            with self.assertRaises(BridgeError):
                clean.step({"id": plan["id"], "index": 0, "confirmation": "wrong"})
            receipt = clean.step({"id": plan["id"], "index": 0, "confirmation": "EXCLUIR"})
            self.assertEqual(receipt["done"], 1)
            r.save(bpath, "UM_DOIS_LAB_PRODUTOS")
            with self.assertRaises(BridgeError):
                clean.step({"id": plan["id"], "index": 1, "confirmation": "EXCLUIR"})
            self.assertNotIn(bpath, client.deleted)
            self.assertNotIn(c, client.deleted)


class PurgeHashProtectionTests(unittest.TestCase):
    def test_purge_rejects_changed_quarantine_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeClient()
            bridge = MediaBridge(client, AuditLog(os.path.join(tmp, "audit.jsonl")), "/MIDIAS2/copia", "catalogo")
            path = "_QUARENTENA/" + "1" * 32 + "/a.jpg"
            with self.assertRaises(BridgeError):
                bridge.purge_quarantined_file(path, apply=True, confirmation="PURGAR_QUARENTENA", expected_sha256="b" * 64)
            self.assertNotIn(path, client.deleted)


class LibraryCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.media = os.path.join(self.root, "media")
        os.makedirs(os.path.join(self.media, "a"))
        os.makedirs(os.path.join(self.media, "b"))
        for folder in ("a", "b"):
            with open(os.path.join(self.media, folder, "same.jpg"), "wb") as out:
                out.write(b"image")
        self.reviews = ReviewStore(os.path.join(self.root, "reviews.jsonl"))
        self.products = ProductReviewStore(os.path.join(self.root, "product_reviews.jsonl"))
        self.inv = LocalInventoryStore(os.path.join(self.root, "inventory.json"))
        self.catalog = LibraryCatalog(os.path.join(self.root, "libraries.sqlite3"), None,
                                      self.reviews, self.products, self.inv, {"media": self.media})

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, folder):
        return self.catalog.create({"name": folder, "mount": "media", "folder": folder})["id"]

    def category(self, lid, name):
        return self.catalog.edit_category({"library": lid, "action": "add", "name": name})["categories"][-1]["id"]

    def test_same_path_in_two_libraries_is_independent_and_correction_persists(self):
        a, b = self.create("a"), self.create("b")
        first, second, other = self.category(a, "One"), self.category(a, "Two"), self.category(b, "Other")
        self.catalog.items(a)
        self.catalog.items(b)
        self.catalog.save({"library": a, "path": "same.jpg", "category": first})
        self.catalog.save({"library": a, "path": "same.jpg", "category": second})
        self.assertEqual(self.catalog.items(a)["items"][0]["category"], second)
        self.assertIsNone(self.catalog.items(b)["items"][0]["category"])
        self.catalog.save({"library": b, "path": "same.jpg", "category": other})
        self.catalog.edit_category({"library": a, "id": second, "action": "rename", "name": "Renamed"})
        self.catalog.edit_category({"library": a, "id": second, "action": "archive"})
        reloaded = LibraryCatalog(self.catalog.db_path, None, self.reviews, self.products, self.inv, {"media": self.media})
        self.assertEqual(reloaded.items(a)["items"][0]["category"], second)
        self.assertEqual(reloaded.items(b)["items"][0]["category"], other)
        self.assertEqual(reloaded.get(a)["categories"][1]["name"], "Renamed")
        self.assertFalse(reloaded.get(a)["categories"][1]["active"])
        with self.assertRaises(BridgeError):
            reloaded.save({"library": a, "path": "same.jpg", "category": second})
        with open(os.path.join(self.media, "a", "same.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"image")

    def test_rejects_symlink_traversal_and_non_media(self):
        os.symlink(os.path.join(self.media, "b"), os.path.join(self.media, "alias"))
        with self.assertRaises(BridgeError):
            self.create("alias")
        with self.assertRaises(BridgeError):
            self.create("../media")
        a = self.create("a")
        os.symlink(os.path.join(self.media, "b", "same.jpg"), os.path.join(self.media, "a", "linked.jpg"))
        self.assertEqual([i["path"] for i in self.catalog.items(a)["items"]], ["same.jpg"])
        with self.assertRaises(BridgeError):
            with self.catalog.open_mounted(self.catalog.get(a), "linked.jpg"):
                pass

    def test_existing_product_classification_is_visible_and_preserved(self):
        path = "Fotos de 2023/a.jpg"
        self.reviews.save(path, "UM_DOIS_LAB_PRODUTOS")
        self.products.save(path, "KITS")
        self.assertEqual(self.catalog.latest("products")[path], "KITS")
        self.assertEqual(self.catalog.latest("legacy")[path], "KITS")
        self.assertEqual(len(self.catalog.get("products")["categories"]), 6)
        self.catalog.edit_category({"library": "products", "id": "KITS", "action": "rename", "name": "Kits novos"})
        self.assertEqual(self.catalog.latest("products")[path], "KITS")
        self.assertEqual(self.products.list_latest()[path]["relevance_class"], "KITS")
        self.assertEqual(self.reviews.list_latest()[path]["relevance_class"], "UM_DOIS_LAB_PRODUTOS")


class LibraryHttpTests(unittest.TestCase):
    def test_v2_catalog_auth_and_range_and_persisted_correction(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = os.path.join(tmp, "media")
            os.makedirs(os.path.join(media, "photos"))
            with open(os.path.join(media, "photos", "a.jpg"), "wb") as f:
                f.write(b"0123456789")
            reviews = ReviewStore(os.path.join(tmp, "reviews.jsonl"))
            inventory = LocalInventoryStore(os.path.join(tmp, "inventory.json"))
            server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(None, "k"*40, reviews,
                              inventory_store=inventory, library_roots={"media": media}))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = "http://127.0.0.1:%d" % server.server_address[1]
            headers = {"X-Bridge-Key": "k"*40, "Content-Type": "application/json"}
            def get(path, extra=None):
                return urlopen(Request(base+path, headers={**headers, **(extra or {})}), timeout=5)
            def post(path, body):
                with urlopen(Request(base+path, headers=headers, data=json.dumps(body).encode()), timeout=5) as response:
                    return json.loads(response.read())
            try:
                with self.assertRaises(HTTPError) as exc:
                    urlopen(base+"/v2/libraries", timeout=5)
                self.assertEqual(exc.exception.code, 403)
                with get("/v2/folders?mount=media") as response:
                    self.assertEqual(json.loads(response.read())["folders"], ["photos"])
                lib = post("/v2/libraries", {"name":"Photos","mount":"media","folder":"photos"})
                lid = lib["id"]
                one = post("/v2/categories", {"library":lid,"action":"add","name":"First"})["categories"][0]["id"]
                two = post("/v2/categories", {"library":lid,"action":"add","name":"Second"})["categories"][1]["id"]
                with get("/v2/items?library="+lid) as response:
                    self.assertEqual(json.loads(response.read())["total"], 1)
                path = "/v2/asset?library="+lid+"&path=a.jpg"
                with get(path, {"Range":"bytes=2-5"}) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.read(), b"2345")
                for cat in (one,two):
                    self.assertEqual(post("/v2/decision", {"library":lid,"path":"a.jpg","category":cat})["category"], cat)
                with get("/v2/items?library="+lid) as response:
                    self.assertEqual(json.loads(response.read())["items"][0]["category"], two)
                with self.assertRaises(HTTPError):
                    get("/v2/asset?library="+lid+"&path=../a.jpg")
                self.assertEqual(reviews.list_latest(), {})
            finally:
                server.shutdown();server.server_close();thread.join(timeout=3)


class ProductOriginalTests(unittest.TestCase):
    def test_download_original_http_and_membership(self):
        import io
        import contextlib
        from urllib.parse import urlencode
        raw = b"\xff\xd8" + bytes(range(256)) * 8192 + b"\xff\xd9"
        path = "Fotos de 2023/Bender original.jpg"
        other = "Fotos de 2023/Institucional.jpg"
        outside = "outros/fora.jpg"
        class Client(FakeClient):
            def list_items(self, folder):
                return {"files": ["Bender original.jpg", "Institucional.jpg"] if folder == "Fotos de 2023" else []}
            def preview(self, path, size):
                return "image/jpeg", b"preview"
            @contextlib.contextmanager
            def original_photo_stream(self, path, mime):
                self.calls.append(("original", path, mime))
                with io.BytesIO(raw) as stream:
                    yield stream, len(raw)
        with tempfile.TemporaryDirectory() as tmp:
            client = Client()
            bridge = MediaBridge(client, AuditLog(os.path.join(tmp,"audit.jsonl")),
                                 "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo")
            reviews = ReviewStore(os.path.join(tmp,"reviews.jsonl"))
            reviews.save(path,"UM_DOIS_LAB_PRODUTOS")
            reviews.save(other,"UM_DOIS_LAB_INSTITUCIONAL")
            reviews.save(outside,"UM_DOIS_LAB_PRODUTOS")
            product = ProductReviewStore(os.path.join(tmp,"product_reviews.jsonl"))
            product.save(path,"PORTA_BECK_SLICK")
            server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(
                bridge, "k"*40, reviews, inventory_store=LocalInventoryStore(os.path.join(tmp,"inv.json"))))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = "http://127.0.0.1:%d" % server.server_address[1]
            def get(lid="products", p=path, auth=True, download=True):
                query = urlencode({"library":lid,"path":p,"size":"large","download":"1" if download else "0"})
                return urlopen(Request(base+"/v2/asset?"+query,
                    headers={"X-Bridge-Key":"k"*40} if auth else {}), timeout=5)
            try:
                # No prior catalogue listing; use current classification and metadata.
                with get() as response:
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.headers.get_content_type(),"image/jpeg")
                    self.assertEqual(response.headers["Content-Length"],str(len(raw)))
                    self.assertIn("Bender%20original.jpg",response.headers["Content-Disposition"])
                    self.assertEqual(response.headers["Cache-Control"],"private, no-store")
                    self.assertEqual(hashlib.sha256(response.read()).digest(),hashlib.sha256(raw).digest())
                for args, status in [({"auth":False},403),({"lid":"institutional","p":other},403),
                                     ({"lid":"legacy"},403),({"p":other},403),({"p":outside},409),
                                     ({"p":"../secret.jpg"},400)]:
                    with self.subTest(args=args), self.assertRaises(HTTPError) as exc:
                        get(**args)
                    self.assertEqual(exc.exception.code,status)
                self.assertEqual([c for c in client.calls if c[0]=="original"],[("original",path,"image/jpeg")])
                with urlopen(Request(base+"/v2/items?library=products&category=PORTA_BECK_SLICK",
                                    headers={"X-Bridge-Key":"k"*40}), timeout=5) as response:
                    data=json.loads(response.read())
                    self.assertEqual([(i["path"],i["category"]) for i in data["items"]],[(path,"PORTA_BECK_SLICK")])
                with get(download=False) as response:
                    self.assertEqual(response.read(),b"preview")
                reviews.save(path,"UM_DOIS_LAB_INSTITUCIONAL")
                with self.assertRaises(HTTPError) as exc:
                    get()
                self.assertEqual(exc.exception.code,403)
            finally:
                server.shutdown();server.server_close();thread.join(timeout=3)

    def test_filebrowser_original_stream_keeps_bytes_and_rejects_partial(self):
        import io
        from email.message import Message
        raw = b"\xff\xd8unchanged\xff\xd9"
        class Response(io.BytesIO):
            def __init__(self,status=200,mime="image/jpeg",encoding="identity"):
                super().__init__(raw)
                self.status=status
                self.headers=Message()
                self.headers["Content-Type"]=mime
                self.headers["Content-Length"]=str(len(raw))
                self.headers["Content-Encoding"]=encoding
        class Opener:
            def __init__(self,response):
                self.response=response
            def open(self,request,timeout):
                assert request.get_header("Authorization") == "Bearer " + "k"*40
                assert request.get_header("Accept-encoding") == "identity"
                assert request.get_header("Range") is None
                assert "/api/resources/download?" in request.full_url
                return self.response
        client=FileBrowserClient("http://db21ed7f-filebrowser-quantum:8072","k"*40)
        client.base_path = "/api/hassio_ingress/test"
        for response in (Response(),Response(mime="application/octet-stream")):
            client.opener=Opener(response)
            with client.original_photo_stream("Fotos de 2023/a.jpg","image/jpeg") as (stream,length):
                self.assertEqual(length,len(raw))
                self.assertEqual(stream.read(),raw)
        for response in (Response(status=206),Response(mime="text/html"),Response(encoding="gzip")):
            client.opener=Opener(response)
            with self.assertRaises(BridgeError):
                with client.original_photo_stream("Fotos de 2023/a.jpg","image/jpeg"):
                    pass


class VideoInventoryTests(unittest.TestCase):
    def test_video_scan_is_separate_from_photo_cleanup(self):
        class Client(FakeClient):
            def list_items(self, path):
                return {"files": ["a.jpg", "b.mp4", "c.AVI", "d.mkv", "note.txt"] if path == "Fotos de 2023" else []}
        with tempfile.TemporaryDirectory() as tmp:
            b = MediaBridge(Client(), AuditLog(os.path.join(tmp,"audit.jsonl")), "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo")
            self.assertEqual(b.tinder_images()["paths"], ["Fotos de 2023/a.jpg"])
            self.assertEqual(b.tinder_images(videos_only=True)["paths"], ["Fotos de 2023/b.mp4","Fotos de 2023/c.AVI","Fotos de 2023/d.mkv"])
            r = ReviewStore(os.path.join(tmp,"reviews.jsonl"))
            p = ProductReviewStore(os.path.join(tmp,"product_reviews.jsonl"))
            inv = LocalInventoryStore(os.path.join(tmp,"inventory.json"))
            cat = LibraryCatalog(os.path.join(tmp,"catalog.sqlite3"), b, r, p, inv)
            self.assertEqual(cat.items("videos")["total"], 3)
            self.assertEqual(cat.items("legacy")["total"], 4)
            self.assertEqual(inv.refresh(b)["paths"], ["Fotos de 2023/a.jpg"])

    def test_annual_video_metadata_and_scope(self):
        class Client(FakeClient):
            def metadata(self, path):
                return {"type":"video/mp4","size":4}
        with tempfile.TemporaryDirectory() as tmp:
            b = MediaBridge(Client(), AuditLog(os.path.join(tmp,"audit.jsonl")), "/MIDIAS2/UMDOISLAB-ACERVO", "catalogo")
            cat = LibraryCatalog(os.path.join(tmp,"catalog.sqlite3"), b, ReviewStore(os.path.join(tmp,"reviews.jsonl")), ProductReviewStore(os.path.join(tmp,"products.jsonl")), LocalInventoryStore(os.path.join(tmp,"inv.json")), {"media":tmp})
            self.assertEqual(cat.annual_video_metadata("Fotos de 2023/a.mp4"), "video/mp4")
            with self.assertRaises(BridgeError):
                cat.annual_video_metadata("other/a.mp4")

    def test_upstream_video_range_and_fallback(self):
        import io
        from email.message import Message
        class Response(io.BytesIO):
            def __init__(self, status, raw, content_range=None):
                super().__init__(raw)
                self.status = status
                self.headers = Message()
                self.headers["Content-Type"] = "video/mp4"
                self.headers["Content-Length"] = str(len(raw))
                if content_range:
                    self.headers["Content-Range"] = content_range
        client = FileBrowserClient("http://db21ed7f-filebrowser-quantum:8072", "k"*40, "Default")
        client.base_path = "/api/hassio_ingress/test"
        class Opener:
            def __init__(self, response):
                self.response = response
            def open(self, request, timeout):
                assert request.get_header("Range") == "bytes=2-4"
                return self.response
        client.opener = Opener(Response(206,b"234","bytes 2-4/6"))
        with client.video_stream("Fotos de 2023/a.mp4",2,4,6) as f:
            self.assertEqual(f.read(3),b"234")
        client.opener = Opener(Response(200,b"012345"))
        with client.video_stream("Fotos de 2023/a.mp4",2,4,6) as f:
            self.assertEqual(f.read(3),b"234")
        client.opener = Opener(Response(206,b"234","bytes 1-3/6"))
        with self.assertRaises(BridgeError):
            with client.video_stream("Fotos de 2023/a.mp4",2,4,6):
                pass
        client.opener = Opener(Response(200,b"01234"))
        with self.assertRaises(BridgeError):
            with client.video_stream("Fotos de 2023/a.mp4",2,4,6):
                pass


    def test_video_length_uses_representation_not_indexed_size(self):
        import io
        from email.message import Message
        class Response(io.BytesIO):
            def __init__(self, status, raw, content_range=None, content_length=None):
                super().__init__(raw)
                self.status = status
                self.headers = Message()
                self.headers["Content-Type"] = "video/mp4"
                self.headers["Content-Length"] = str(len(raw) if content_length is None else content_length)
                if content_range is not None:
                    self.headers["Content-Range"] = content_range
        class Opener:
            def __init__(self, response):
                self.response = response
            def open(self, request, timeout):
                assert request.get_header("Range") == "bytes=0-0"
                return self.response
        client = FileBrowserClient("http://db21ed7f-filebrowser-quantum:8072", "k"*40, "Default")
        client.base_path = "/api/hassio_ingress/test"
        path = "Fotos de 2023/a.mp4"
        client.opener = Opener(Response(206,b"0","bytes 0-0/2445001"))
        self.assertEqual(client.video_length(path),2445001)
        client.opener = Opener(Response(200,b"012345",content_length=6))
        self.assertEqual(client.video_length(path),6)
        for response in (Response(206,b"0","bytes 0-0/*"),
                         Response(206,b"0","bytes 1-1/6"),
                         Response(206,b"0","bytes 0-0/0"),
                         Response(206,b"","bytes 0-0/6",1),
                         Response(206,b"01","bytes 0-1/6"),
                         Response(200,b"0","bytes 0-0/6")):
            client.opener = Opener(response)
            with self.assertRaises(BridgeError):
                client.video_length(path)


class PortalEmbeddedTests(unittest.TestCase):
    def test_allowlist_and_independent_cleanup_context(self):
        from service import embedded_route, independent_cleanup_referrer
        for path in ("/v2/libraries","/v2/folders","/v2/items","/v2/asset","/health","/"):
            self.assertEqual(embedded_route("/embedded"+path,"GET"),path)
        for path in ("/v2/libraries","/v2/categories","/v2/decision"):
            self.assertEqual(embedded_route("/embedded"+path,"POST"),path)
        for path in ("/v1/cleanup/step","/v1/tinder/reset","/v1/move","/v1/purge-quarantine","/v1/manifest/sync","/v2/asset","/../v1/cleanup/step","/%2e%2e/v1/cleanup/step"):
            self.assertIsNone(embedded_route("/embedded"+path,"POST"))
        self.assertIsNone(embedded_route("/embedded/v1/media","GET"))
        origin="https://ha.example"
        base="/api/hassio_ingress/test"
        self.assertTrue(independent_cleanup_referrer(origin+base+"/",origin,base))
        for r in (origin+base+"/embedded/",origin+base+"/embedded/v2/items",origin+"/", "https://evil.example"+base+"/", "", origin+base+"/?x=1"):
            self.assertFalse(independent_cleanup_referrer(r,origin,base))

    def test_shared_catalog_via_embedded_http_and_denied_legacy(self):
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError
        from http.server import ThreadingHTTPServer
        import json, threading
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp,"photos"))
            with open(os.path.join(tmp,"photos","a.jpg"),"wb") as f:
                f.write(b"0123456789")
            reviews=ReviewStore(os.path.join(tmp,"reviews.jsonl"))
            handler=build_handler(None,"k"*40,reviews=reviews,inventory_store=LocalInventoryStore(os.path.join(tmp,"inventory.json")),library_roots={"media":tmp})
            server=ThreadingHTTPServer(("127.0.0.1",0),handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base="http://127.0.0.1:%d"%server.server_address[1]
            def req(p,body=None,auth=True,extra=None):
                headers={"Content-Type":"application/json"}
                if auth: headers["X-Bridge-Key"]="k"*40
                headers.update(extra or {})
                return urlopen(Request(base+p,headers=headers,data=None if body is None else json.dumps(body).encode()),timeout=5)
            try:
                with self.assertRaises(HTTPError) as e:
                    req("/embedded/health",auth=False)
                self.assertEqual(e.exception.code,403)
                with req("/embedded/health") as r:
                    self.assertEqual(json.load(r)["contract"],"1.0")
                with req("/embedded/") as r:
                    self.assertIn(b'data-portal-embedded="1"',r.read())
                with req("/") as r:
                    self.assertNotIn(b'<body data-portal-embedded="1">',r.read())
                with req("/embedded/v2/libraries",{"name":"Fixture","mount":"media","folder":"photos"}) as r:
                    lid=json.load(r)["id"]
                with req("/embedded/v2/categories",{"library":lid,"action":"add","name":"One"}) as r:
                    cat=json.load(r)["categories"][0]["id"]
                with req("/v2/categories",{"library":lid,"action":"add","name":"Two"}) as r:
                    two=json.load(r)["categories"][1]["id"]
                with req("/embedded/v2/items?library="+lid) as r:
                    self.assertEqual(json.load(r)["total"],1)
                with req("/embedded/v2/decision",{"library":lid,"path":"a.jpg","category":cat}) as r:
                    self.assertEqual(json.load(r)["category"],cat)
                with req("/v2/items?library="+lid) as r:
                    self.assertEqual(json.load(r)["items"][0]["category"],cat)
                with req("/v2/decision",{"library":lid,"path":"a.jpg","category":two}) as r:
                    self.assertEqual(json.load(r)["category"],two)
                with req("/embedded/v2/items?library="+lid) as r:
                    self.assertEqual(json.load(r)["items"][0]["category"],two)
                with req("/embedded/v2/asset?library="+lid+"&path=a.jpg",extra={"Range":"bytes=2-5"}) as r:
                    self.assertEqual(r.status,206);self.assertEqual(r.read(),b"2345")
                for path in ("/embedded/v1/cleanup/step","/embedded/v1/tinder/reset","/embedded/v1/move","/embedded/v1/purge-quarantine"):
                    with self.assertRaises(HTTPError) as e:
                        req(path,{})
                    self.assertEqual(e.exception.code,403)
                self.assertTrue(os.path.isfile(os.path.join(tmp,"photos","a.jpg")))
            finally:
                server.shutdown();server.server_close();thread.join(timeout=3)
