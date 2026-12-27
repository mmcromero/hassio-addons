"""Loopback preview; private Home Assistant Ingress when explicitly enabled."""
import hmac
import json
import os
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from checkin import Checkin, CredentialSetup, NotConfirmed, Rejected, SimulatedWallet

FILES = Path(__file__).parent
STATIC = {
    "/map/leaflet.js": "application/javascript", "/map/leaflet.css": "text/css",
    "/app.js": "application/javascript", "/style.css": "text/css",
    "/ds/tokens.css": "text/css", "/ds/components.css": "text/css",
    **{f"/ds/{p}.js": "application/javascript" for p in (
        "register", "components/ds-app-shell", "components/ds-dialog",
        "utils/base-element", "utils/light-slot",
    )},
    "/logo.png": "image/png", "/icon.png": "image/png",
}


def request_path(uri, proxy_prefix):
    path = urlsplit(uri).path
    if not path.startswith("/") or "//" in path or any(
        v in (".", "..") for v in path.split("/")
    ):
        return None
    if proxy_prefix is None:
        return path, "/"
    if not re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9_-]+/?", proxy_prefix):
        return None
    prefix = proxy_prefix.rstrip("/")
    if path == prefix or path.startswith(prefix + "/"):
        path = path[len(prefix):] or "/"
    elif path.startswith("/api/hassio_ingress"):
        return None
    return path, prefix + "/"


def trusted_ingress(peer, remote_user, operator):
    return (peer == "172.30.32.2" and bool(operator) and remote_user.isascii()
            and hmac.compare_digest(remote_user, operator))


def handler(app, ingress=False, operator=""):
    nonce = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def allowed(self):
            peer = self.client_address[0]
            if not ingress:
                return peer == "127.0.0.1"
            return trusted_ingress(peer, self.headers.get("X-Remote-User-Id", ""), operator)

        def send(self, code, content, mime):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' https://tile.openstreetmap.org; style-src 'self'; script-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(content)

        def answer(self, code, value):
            self.send(code, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            if not self.allowed():
                return self.answer(403, {"error": "Acesso privado."})
            target = request_path(self.path, self.headers.get("X-Ingress-Path", "") if ingress else None)
            if target is None:
                return self.answer(404, {"error": "Abra o painel pelo Home Assistant."})
            path, base = target
            if path in ("/", "/index.html"):
                page = (FILES / "index.html").read_text().replace("__CSRF__", nonce).replace("__BASE__", base)
                return self.send(200, page.encode(), "text/html; charset=utf-8")
            if path in STATIC:
                return self.send(200, (FILES / path[1:]).read_bytes(), STATIC[path])
            if path == "/api/health":
                return self.answer(200, {"ok": True, "mode": app.mode, **({"connection_ready": app.setup.ready} if app.setup is not None else {})})
            if path == "/api/individual":
                try:return self.answer(200, app.individual_status())
                except (Rejected,NotConfirmed) as e:return self.answer(503,{"error":str(e)})
            if path == "/api/state":
                return self.answer(200, app.view())
            return self.answer(404, {"error": "Página não encontrada."})

        def do_POST(self):
            token = self.headers.get("X-Checkin-Token", "")
            if not self.allowed() or not token.isascii() or not hmac.compare_digest(token, nonce):
                return self.answer(403, {"error": "Sessão inválida. Reabra o painel."})
            target = request_path(self.path, self.headers.get("X-Ingress-Path", "") if ingress else None)
            if target is None or target[0] not in ("/api/checkin", "/api/connect", "/api/notice", "/api/individual"):
                return self.answer(404, {"error": "Página não encontrada."})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                connect = target[0] == "/api/connect"
                if connect and (not ingress or app.setup is None):
                    return self.answer(403, {"error":"Acesso privado."})
                if not 0 < size <= (16384 if connect else 4096) or self.headers.get_content_type() != "application/json":
                    raise Rejected("Dados da solicitação inválidos.")
                data = json.loads(self.rfile.read(size))
                return self.answer(200, app.connect(data) if connect else app.notice(data) if target[0] == "/api/notice" else app.individual_change(data) if target[0] == "/api/individual" else app.change(data))
            except (Rejected, ValueError) as e:
                message = str(e) if isinstance(e, Rejected) else "Dados da solicitação inválidos."
                return self.answer(400, {"error": message})
            except NotConfirmed as e:
                return self.answer(502, {"error": str(e)})
    return Handler


def main():
    ingress = os.environ.get("HA_INGRESS") == "1"
    options_path = Path("/data/options.json")
    options = json.loads(options_path.read_text()) if ingress and options_path.is_file() else {}
    mode = options.get("modo", "google" if ingress else os.environ.get("WALLET_MODE", "simulado"))
    class_id = options.get("classe_wallet") or os.environ.get("WALLET_CLASS_ID", "")
    operator = (options.get("operador_ha") or "").strip()
    if ingress and not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", operator):
        raise SystemExit("Configure o ID do único operador do Home Assistant.")
    credentials = Path("/data/google-credentials.json")
    if mode not in {"simulado", "google"}:
        raise SystemExit("WALLET_MODE inválido.")
    if mode == "google" and not ingress:
        raise SystemExit("Modo Google disponível apenas via Ingress privado.")
    setup = None
    if mode == "google":
        setup = CredentialSetup(credentials, class_id, options.get("objeto_wallet", ""), options.get("conta_wallet", ""))
        wallet = None
        if credentials.is_file():
            try:
                wallet = setup.connect()
            except (Rejected, NotConfirmed):
                pass
    else:
        wallet = SimulatedWallet()
    root = Path("/data" if ingress else os.environ.get("WALLET_STATE_DIR", ".local-state"))
    app = Checkin(root / f"checkin-{mode}.json", wallet, mode, setup=setup)
    port = int(os.environ.get("WALLET_PORT", "8099"))
    if ingress and mode=="google":
        try:
            print(f"WALLET_QR=OK {app.add_barcode()}",flush=True)
        except (Rejected,NotConfirmed):
            print("WALLET_QR=PENDENTE",flush=True)
    if ingress and mode=="google" and options.get("emissao_publica") is True:
        from public_issuance import start
        start(app,8100)
    if ingress and mode=="google" and options.get("universal_enabled") is True:
        # No public route, no change to operator Ingress, no fallback on bad key.
        try:
            from universal_private import start as start_universal
            start_universal(app)
            print("WALLET_PRIVATE_UNIVERSAL=READY",flush=True)
        except (OSError,ValueError,UnicodeError):
            print("WALLET_PRIVATE_UNIVERSAL=BLOCKED",flush=True)
    ThreadingHTTPServer(("0.0.0.0" if ingress else "127.0.0.1", port), handler(app, ingress, operator)).serve_forever()


if __name__ == "__main__":
    main()
