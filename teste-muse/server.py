"""Servidor minimo do add-on de teste Teste Muse.

Somente leitura/exibicao: responde a pagina inicial e /api/health.
Compativel com o contrato de Ingress do catalogo: aceita o caminho com
o prefixo dinamico do Supervisor (/api/hassio_ingress/<token>/...) ainda
presente ou ja removido, e nunca fixa nem persiste o token.
Nenhum acesso privilegiado, nenhuma rede de host, nenhum dado de outros
add-ons.
"""
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8099"))
VERSION = "0.1.0-test.1"

PAGE = """<!DOCTYPE html>
<html lang="pt-BR">
<head><meta charset="utf-8"><title>Teste Muse</title></head>
<body>
<h1>Teste Muse</h1>
<p>Add-on de teste criado pelo Muse/Clit. Versao 0.1.0-test.1.</p>
<p><a href="api/health">Saude (/api/health)</a></p>
</body>
</html>
"""


def strip_ingress_prefix(path):
    """Remove o prefixo /api/hassio_ingress/<token> quando presente."""
    parts = path.split("/")
    # ['', 'api', 'hassio_ingress', '<token>', ...rest]
    if len(parts) >= 4 and parts[1] == "api" and parts[2] == "hassio_ingress":
        rest = "/" + "/".join(parts[4:])
        return rest if rest.startswith("/") else "/" + rest
    return path


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # log simples para o stdout do add-on
        print(fmt % args, flush=True)

    def _send(self, status, body, content_type):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = strip_ingress_prefix(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif path == "/api/health":
            self._send(
                200,
                '{"status":"ok","addon":"teste_muse","version":"'
                + VERSION
                + '"}',
                "application/json; charset=utf-8",
            )
        else:
            self._send(404, "Not found", "text/plain; charset=utf-8")


if __name__ == "__main__":
    HTTPServer((HOST, PORT), Handler).serve_forever()
