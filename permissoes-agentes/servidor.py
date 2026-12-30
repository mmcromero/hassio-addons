"""Só a tela: repassa a página e os pedidos para a Forja, onde as permissões moram.

Não guarda permissão nenhuma. Se a Forja não responder, avisa e nada muda.
A chave desta ligação nasce aqui, em /data, e a Forja conhece só o resumo dela.
"""
import hashlib, http.client, json, os, re, secrets, socket, ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORTEIRO = "172.30.32.2"  # único endereço por onde o Home Assistant entrega a tela
LIMITE = 32768
ROTAS = {("GET", "/"), ("GET", "/api/estado"), ("POST", "/api/salvar")}
REPASSA = ("Content-Type", "Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy")
FORA = ("<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Permissões dos Agentes</title><h1>A Forja não respondeu</h1><p>As permissões continuam valendo como estavam. "
        "Confira se a Forja está ligada e com internet e abra esta tela de novo.</p>")


def chave(pasta):
    caminho = os.path.join(pasta, "chave")
    try:
        fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32)); f.flush(); os.fsync(f.fileno())
    except FileExistsError:
        pass
    with open(caminho) as f:
        valor = f.read()
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", valor):
        raise SystemExit("CHAVE=INVALIDA")
    return valor


def ligacao(pasta):
    """Endereço da Forja, gravado na instalação: {"nome":…,"porta":…,"ip":…}."""
    with open(os.path.join(pasta, "ligacao.json")) as f:
        d = json.load(f)
    return str(d["nome"]), int(d["porta"]), str(d["ip"])


class Ligacao(http.client.HTTPSConnection):
    """Conecta no endereço da rede privada e confere o certificado pelo nome."""
    def __init__(self, nome, porta, ip, timeout):
        super().__init__(nome, porta, timeout=timeout, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        self.sock = self._context.wrap_socket(socket.create_connection((self.ip, self.port), 10), server_hostname=self.host)
        self.sock.settimeout(self.timeout)


class Tela(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout = "tela", "", "HTTP/1.1", 20
    chave, pasta, ligar = "", "/data", Ligacao

    def log_message(self, formato, *a):
        if self.path != "/saude":
            print("TELA " + formato % a, flush=True)

    def responde(self, codigo, corpo, cabecalhos):
        self.send_response(codigo)
        for k, v in {**cabecalhos, "Content-Length": str(len(corpo)), "Cache-Control": "no-store"}.items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(corpo)

    def erro(self, codigo, texto):
        self.close_connection = True
        if self.path.split("?")[0] == "/":
            return self.responde(codigo, texto.encode() if texto.startswith("<") else f"<!doctype html><meta charset=utf-8><p>{texto}</p>".encode(),
                                 {"Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'self'"})
        self.responde(codigo, json.dumps({"erro": texto}, ensure_ascii=False).encode(), {"Content-Type": "application/json; charset=utf-8"})

    def administrador(self):
        grupos = ",".join(self.headers.get_all("X-Remote-User-Groups") or [])
        return self.client_address[0] == PORTEIRO and "system-admin" in {g.strip() for g in grupos.split(",")}

    def atende(self, metodo):
        caminho = self.path.split("?")[0]
        if metodo == "GET" and caminho == "/saude":
            return self.responde(200, b"ok", {"Content-Type": "text/plain"})
        if not self.administrador():
            return self.erro(403, "Só o administrador do Home Assistant abre esta tela.")
        # O Home Assistant pode entregar o caminho com o prefixo da sessão.
        base = self.headers.get("X-Ingress-Path", "").rstrip("/")
        if base and caminho.startswith(base + "/"):
            caminho = caminho[len(base):]
        if (metodo, caminho) not in ROTAS:
            return self.erro(404, "Não existe.")
        corpo = None
        if metodo == "POST":
            tamanho = self.headers.get("Content-Length", "")
            if (self.headers.get("Content-Type", "").split(";")[0] != "application/json" or not re.fullmatch(r"[0-9]{1,6}", tamanho)
                    or not 0 < int(tamanho) <= LIMITE or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                return self.erro(400, "Pedido inválido.")
            corpo = self.rfile.read(int(tamanho))
        try:
            c = self.ligar(*ligacao(self.pasta), 200 if corpo else 40)
            try:
                c.request(metodo, caminho, corpo, {"X-Painel-Chave": self.chave, **({"Content-Type": "application/json"} if corpo else {})})
                r = c.getresponse(); dado = r.read(1 << 20)
            finally:
                c.close()
        except (OSError, http.client.HTTPException, ValueError, KeyError) as e:
            print("TELA FORJA=" + type(e).__name__, flush=True)
            return self.erro(502, FORA if caminho == "/" else "A Forja não respondeu. As permissões continuam como estavam.")
        if r.status == 403:
            return self.erro(502, "A Forja não reconheceu este app. Peça ao Claude para refazer a ligação.")
        self.responde(r.status, dado, {k: r.getheader(k) for k in REPASSA if r.getheader(k)})

    def do_GET(self): self.atende("GET")
    def do_POST(self): self.atende("POST")


def main():
    Tela.chave = chave("/data")
    print("LIGACAO_RESUMO=" + hashlib.sha256(Tela.chave.encode()).hexdigest(), flush=True)
    s = ThreadingHTTPServer(("0.0.0.0", 8099), Tela); s.daemon_threads = True
    if os.getuid() == 0:
        os.setgroups([]); os.setgid(65534); os.setuid(65534)
    print("TELA=PRONTA", flush=True)
    s.serve_forever()


if __name__ == "__main__":
    main()
