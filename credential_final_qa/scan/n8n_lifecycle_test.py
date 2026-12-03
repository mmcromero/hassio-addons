import time
from provision import digest
from n8n_lifecycle import SecureN8n,APIError
meta={"lease_id":"1"*32,"service":"portal-kanban-mcp","token_hash":digest("a"*64),"expires_at":int(time.time()*1000)+120000}
class Mock(SecureN8n):
    def __init__(self):self.item=None;self.posts=0;self.deletes=0
    def _request(self,path,method="GET",data=None,idempotency=None):
        if path=="credentials/schema/httpHeaderAuth":return {"properties":{"name":{},"value":{}}}
        if path=="credentials" and method=="POST":
            assert idempotency==meta["lease_id"] and data["data"]=={"name":"Authorization","value":"Bearer "+"a"*64}
            self.posts+=1
            self.item={k:v for k,v in data.items() if k!="data"}|{"isManaged":False,"isGlobal":False}
            return self.item.copy()
        if method=="GET":
            if self.item is None:raise APIError(404)
            return self.item.copy()
        if method=="DELETE":
            self.deletes+=1
            result=self.item;self.item=None;return result
        raise AssertionError("unexpected request")
m=Mock();receipt=m.provision(meta,"a"*64)
assert m.posts==1 and "a"*64 not in str(receipt)
def must_deny(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("unsafe call accepted")
must_deny(lambda:m.provision(meta,"a"*64))
assert m.posts==1
must_deny(lambda:m.revoke(meta,receipt,False))
must_deny(lambda:m.revoke(meta,dict(receipt,credential_id="unrelated"),True))
m.item["name"]="other"
must_deny(lambda:m.revoke(meta,receipt,True))
assert m.deletes==0
m.item["name"]=receipt["name"]
assert m.revoke(meta,receipt,True)["state"]=="consumer_deleted_verified"
assert m.deletes==1
assert m.revoke(meta,receipt,True)["state"]=="consumer_absent"
assert m.deletes==1
must_deny(lambda:SecureN8n("http://n8n","fake"))
must_deny(lambda:SecureN8n("https://user:pass@n8n","fake"))
print("N8N_LIFECYCLE_CONTRACT=PASS (simulated API)")

# Exercise the real TLS transport with a local server and synthetic API key.
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from runtime import tls


class TLSHandler(BaseHTTPRequestHandler):
    paths = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.paths.append(self.path)
        assert self.headers.get("X-N8N-API-KEY") == "synthetic"
        if len(self.paths) > 1:
            self.send_response(302)
            self.send_header("Location", "/must-not-follow")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"properties":{"name":{},"value":{}}}')


def rejects_transport(client):
    try:
        client.preflight()
    except RuntimeError as exc:
        assert str(exc) == "N8N_TRANSPORT_UNKNOWN_RECONCILE"
        return
    raise AssertionError("invalid TLS accepted")


with tempfile.TemporaryDirectory() as temp:
    cert = Path(temp) / "tls"
    tls(cert)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert / "cert.pem", cert / "key.pem")
    with HTTPServer(("127.0.0.1", 0), TLSHandler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            port = server.server_port
            ca = cert / "cert.pem"
            trusted = SecureN8n(f"https://localhost:{port}", "synthetic", "127.0.0.1", ca)
            rejects_transport(SecureN8n(f"https://localhost:{port}", "synthetic", "127.0.0.1"))
            rejects_transport(SecureN8n(f"https://wrong.test:{port}", "synthetic", "127.0.0.1", ca))
            assert trusted.preflight()["tls_verified"]
            try:
                trusted.preflight()
            except APIError as exc:
                assert exc.status == 302
            else:
                raise AssertionError("redirect accepted")
            assert TLSHandler.paths == ["/api/v1/credentials/schema/httpHeaderAuth"] * 2
        finally:
            server.shutdown()
            worker.join()

print("N8N_TLS_TRANSPORT=PASS (local HTTPS fixture)")

# A stable ID is insufficient after a timeout. Reconciliation never retries POST.
uncertain = Mock()
must_deny(lambda: uncertain.reconcile(meta, lambda *_: True))
uncertain.provision(meta, "a" * 64)
must_deny(lambda: uncertain.reconcile(meta, lambda *_: False))
assert uncertain.reconcile(meta, lambda saved, identifier: saved == meta and identifier == "1" * 16)["credential_id"] == "1" * 16
assert uncertain.posts == 1 and uncertain.deletes == 0
print("N8N_UNCERTAIN_DELIVERY_PROOF=PASS (simulated API)")
