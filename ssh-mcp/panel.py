"""Owner panel behind Home Assistant Ingress. The only place that can turn the window on.

Agents never reach it: the gateway route is another port with its own bearer, and
here only the Supervisor proxy with an administrator session is accepted.
"""
from __future__ import annotations
import hashlib,hmac,json,re,secrets
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from admin_access import AdminAccessError
from owner_window import require

PANEL_PORT=8792;SUPERVISOR_IP="172.30.32.2"
STATIC=Path(__file__).with_name("painel")
FILES={"/painel.js":("painel.js","text/javascript"),"/ds.js":("ds.js","text/javascript"),"/ds.css":("ds.css","text/css"),"/painel.css":("painel.css","text/css")}
USER=re.compile(r"[a-f0-9]{32}\Z")
HEADERS={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"same-origin","X-Frame-Options":"SAMEORIGIN",
 "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'"}
def create_panel(lease,port=None):
    secret=secrets.token_bytes(32)
    def token(user):return hmac.new(secret,user.encode(),hashlib.sha256).hexdigest()
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(10)
        def log_message(self,*args):pass
        def reply(self,status,body,kind="application/json"):
            if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status);self.send_header("Content-Type",kind+"; charset=utf-8");self.send_header("Content-Length",str(len(body)))
            for k,v in HEADERS.items():self.send_header(k,v)
            self.end_headers();self.wfile.write(body)
        def owner(self):
            # Never trust forwarded addresses: only the Supervisor itself sets these headers.
            users=self.headers.get_all("X-Remote-User-Id",[]);groups=self.headers.get_all("X-Remote-User-Groups",[])
            require(self.client_address[0]==SUPERVISOR_IP and len(users)==1 and len(groups)==1 and USER.match(users[0]) and "system-admin" in {g.strip() for g in groups[0].split(",")},"acesso_negado")
            return users[0]
        def do_GET(self):
            try:
                user=self.owner();path=self.path.split("?")[0]
                if path in ("/","//",""):
                    page=(STATIC/"index.html").read_text().replace("__TOKEN__",token(user));return self.reply(200,page.encode(),"text/html")
                if path=="/estado":return self.reply(200,lease.view())
                if path in FILES:
                    name,kind=FILES[path];return self.reply(200,(STATIC/name).read_bytes(),kind)
                self.reply(404,{"erro":"nao_encontrado"})
            except AdminAccessError as e:self.reply(403,{"erro":str(e)})
            except Exception:self.reply(500,{"erro":"internal_error"})
        def do_POST(self):
            try:
                user=self.owner()
                require(hmac.compare_digest(self.headers.get("X-Painel-Token","").encode("latin-1"),token(user).encode()),"sessao_expirada")
                n=int(self.headers.get("Content-Length","0"));require(self.path=="/acao" and 0<n<=1024 and self.headers.get_content_type()=="application/json","pedido_invalido")
                a=json.loads(self.rfile.read(n));require(type(a) is dict,"pedido_invalido")
                if a=={"acao":"desligar"}:view=lease.switch_off()
                else:
                    require(set(a)=={"acao","prazo","visto"} and a["acao"]=="ligar" and type(a["prazo"]) is str and type(a["visto"]) is int,"pedido_invalido")
                    view=lease.switch_on(a["prazo"],a["visto"])
                self.reply(200,view)
            except AdminAccessError as e:self.reply(409 if str(e)=="estado_mudou" else 403,{"erro":str(e)})
            except Exception:self.reply(500,{"erro":"internal_error"})
    class Server(ThreadingHTTPServer):
        daemon_threads=True
        def handle_error(self,*args):pass
    return Server(("0.0.0.0",PANEL_PORT if port is None else port),Handler)
