"""Opt-in, public-certificate-only mTLS pairing probe for installed OpenBao.
No credential data, provisioning, bootstrap or arbitrary operations.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import ssl
import stat
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 18446
PATH = "/v1/credential-qa-channel"


def private_path(path, directory=False):
    info = path.lstat()
    good = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if not good or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600):
        raise ValueError("QA_PRIVATE_PATH")
    return path


def peer_certificate(encoded, fingerprint):
    if not (isinstance(encoded, str) and 100 <= len(encoded) <= 8192 and
            isinstance(fingerprint, str) and re.fullmatch(r"[A-Fa-f0-9]{64}", fingerprint)):
        raise ValueError("QA_PEER_INVALID")
    der = base64.b64decode(encoded, validate=True)
    if base64.b64encode(der).decode("ascii") != encoded:
        raise ValueError("QA_PEER_INVALID")
    if not hmac.compare_digest(hashlib.sha256(der).hexdigest(), fingerprint.lower()):
        raise ValueError("QA_PEER_INVALID")
    return ssl.DER_cert_to_PEM_cert(der)


class ProbeServer(HTTPServer):
    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(5)
        try:
            return self.context.wrap_socket(sock, server_side=True), address
        except BaseException:
            sock.close()
            raise


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.close_connection = True
        try:
            cert = self.connection.getpeercert(binary_form=True)
            if not cert or not hmac.compare_digest(hashlib.sha256(cert).hexdigest(), self.server.peer_sha):
                self.send_error(403)
                return
            if (self.path != PATH or self.headers.get("Transfer-Encoding") is not None or
                    self.headers.get("Origin") is not None or self.headers.get("Content-Type") != "application/json"):
                self.send_error(400)
                return
            length = self.headers.get_all("Content-Length", [])
            if len(length) != 1 or not length[0].isdigit() or not 1 <= int(length[0]) <= 128:
                self.send_error(400)
                return
            payload = json.loads(self.rfile.read(int(length[0])))
            if not isinstance(payload, dict) or set(payload) != {"nonce"} or not isinstance(payload["nonce"], str) or not re.fullmatch(r"[a-f0-9]{32}", payload["nonce"]):
                self.send_error(400)
                return
            body = json.dumps({"nonce": payload["nonce"], "scope": "synthetic-channel-probe-only"}).encode("ascii")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, TypeError):
            pass


def serve(root, encoded, fingerprint, *, bind="0.0.0.0", port=PORT):
    private_path(root, True)
    identity = private_path(root / "identity-v1", True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_cert_chain(private_path(identity / "server.pem"), private_path(identity / "server-key.pem"))
    context.load_verify_locations(cadata=peer_certificate(encoded, fingerprint))
    with ProbeServer((bind, port), Handler) as server:
        server.context = context
        server.peer_sha = fingerprint.lower()
        print("CREDENTIAL_QA_CHANNEL=LISTENING port=" + str(server.server_port), flush=True)
        server.serve_forever()


def prepare(root, enabled, encoded, fingerprint):
    if not enabled:
        return None
    try:
        root.mkdir(mode=0o700, exist_ok=True)
        private_path(root, True)
        subprocess.run(["sh", str(Path(__file__).with_name("credential-identity-prepare.sh")), str(root), "openbao"], check=True, timeout=30, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
        if not encoded and not fingerprint:
            print("CREDENTIAL_QA_CHANNEL=WAIT_PEER", flush=True)
            return None
        peer_certificate(encoded, fingerprint)
        return subprocess.Popen([sys.executable, __file__, str(root)], env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "CREDENTIAL_QA_PEER_CERT": encoded, "CREDENTIAL_QA_PEER_SHA": fingerprint})
    except (OSError, ValueError, subprocess.SubprocessError):
        print("CREDENTIAL_QA_CHANNEL=PREPARE_FAILED", flush=True)
        return None


if __name__ == "__main__":
    try:
        serve(Path(sys.argv[1]), os.environ["CREDENTIAL_QA_PEER_CERT"], os.environ["CREDENTIAL_QA_PEER_SHA"])
    except Exception:
        print("CREDENTIAL_QA_CHANNEL=START_FAILED", flush=True)
        raise SystemExit(1) from None
