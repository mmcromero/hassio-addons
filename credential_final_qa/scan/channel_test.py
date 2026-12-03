"""Directed tests; local disposable identities and HTTPS server, no HA access."""
import base64
import hashlib
import http.client
import ssl
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from n8n_tls_probe import probe, PATH

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "credential-identity-prepare.sh"


def run(root, role):
    return subprocess.run(["sh", str(SCRIPT), str(root), role], capture_output=True, text=True)


class Handler(BaseHTTPRequestHandler):
    status = 401
    calls = 0
    def log_message(self, *args):
        pass
    def do_GET(self):
        assert self.path == PATH
        assert self.headers.get("Authorization") is None
        assert self.headers.get("X-N8N-API-KEY") is None
        type(self).calls += 1
        self.send_response(type(self).status)
        if type(self).status == 302:
            self.send_header("Location", "/forbidden")
        self.end_headers()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "private"
    root.mkdir(mode=0o700)
    first = run(root, "openbao")
    assert first.returncode == 0 and "PREPARE=PASS" in first.stdout
    assert "PRIVATE KEY" not in first.stdout + first.stderr
    for line in first.stdout.splitlines()[:2]:
        fields = dict(item.split("=", 1) for item in line.split()[1:])
        assert hashlib.sha256(base64.b64decode(fields["cert_der_base64"], validate=True)).hexdigest().upper() == fields["sha256"]
    assert run(root, "openbao").stdout == first.stdout
    assert run(root, "portal").returncode != 0
    assert run(root, "unknown").returncode != 0
    assert not (root / ".prepare-lock").exists()
    link = Path(tmp) / "link"
    link.symlink_to(root, target_is_directory=True)
    assert run(link, "openbao").returncode != 0
    identity = root / "identity-v1"
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in identity.iterdir())
    server_key = identity / "server-key.pem"
    server_key.chmod(0o644)
    assert run(root, "openbao").returncode != 0
    server_key.chmod(0o600)
    cert = identity / "server.pem"
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, server_key)
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            origin = f"https://45c28620-openbao:{server.server_port}"
            kwargs = {"connect_host": "127.0.0.1", "ca": str(cert)}
            result = probe(origin, **kwargs)
            assert result == {"tls_verified": True, "http_status": 401,
                              "auth_required_observed": True, "api_identity_verified": False}
            assert not probe(origin, connect_host="127.0.0.1")["tls_verified"]
            assert not probe(f"https://wrong.test:{server.server_port}", **kwargs)["tls_verified"]
            Handler.status = 302
            assert probe(origin, **kwargs)["auth_required_observed"] is False
            Handler.status = 200
            assert probe(origin, **kwargs)["api_identity_verified"] is False
            assert Handler.calls == 3
            for invalid in ("http://n8n", "https://user:pass@n8n", "https://n8n/other"):
                try:
                    probe(invalid)
                except ValueError:
                    pass
                else:
                    raise AssertionError("invalid origin accepted")
        finally:
            server.shutdown()
            worker.join()
    # Cross-app mTLS with locally generated, distinct, purpose-limited identities.
    portal = Path(tmp) / "portal"
    portal.mkdir(mode=0o700)
    assert run(portal, "portal").returncode == 0
    peer = portal / "identity-v1"
    tls.verify_mode = ssl.CERT_REQUIRED
    tls.load_verify_locations(cafile=str(peer / "client.pem"))
    Handler.status = 401
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        def call(client_cert=None, client_key=None):
            context = ssl.create_default_context(cafile=str(cert))
            if client_cert:
                context.load_cert_chain(client_cert, client_key)
            conn = http.client.HTTPSConnection("45c28620-openbao", server.server_port, context=context, timeout=5)
            import socket
            conn._create_connection = lambda *args: socket.create_connection(("127.0.0.1", server.server_port), 5)
            try:
                conn.request("GET", PATH)
                return conn.getresponse().status
            finally:
                conn.close()
        try:
            assert call(peer / "client.pem", peer / "client-key.pem") == 401
            for pair in ((None, None), (peer / "server.pem", peer / "server-key.pem"), (identity / "client.pem", identity / "client-key.pem")):
                try:
                    call(*pair)
                except (ssl.SSLError, ConnectionError, http.client.RemoteDisconnected):
                    pass
                else:
                    raise AssertionError("untrusted mutual TLS client accepted")
        finally:
            server.shutdown()
            worker.join()
    # Confirm a wrong private key cannot be accepted as an existing identity.
    server_key.write_bytes((identity / "client-key.pem").read_bytes())
    assert run(root, "openbao").returncode != 0
print("CREDENTIAL_IDENTITY_AND_TLS_PREFLIGHT=PASS (local disposable fixture)")
