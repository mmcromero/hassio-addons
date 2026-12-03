"""Admin-only Home Assistant Ingress, no public route. No logging of key/body."""
import html,json,os,re,secrets,subprocess,threading,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from owner_recovery import OwnerRecovery
from owner_identity import prepare
from owner_pilot_gate import OwnerPilotGate
from provision import check
from runtime import Client
ROOT=Path("/data/openbao")
def make_server(recovery,configured,peer="172.30.32.2",gate=None):
    nonces={};lock=threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def reply(self,status,data,kind="text/html; charset=utf-8",extra=None):
            self.send_response(status);self.send_header("Cache-Control","no-store");self.send_header("Referrer-Policy","no-referrer");self.send_header("X-Content-Type-Options","nosniff");self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(data)))
            for k,v in (extra or {}).items():self.send_header(k,v)
            self.end_headers();self.wfile.write(data)
        def route(self):
            check(self.client_address[0]==peer)
            base=self.headers.get("X-Ingress-Path","").rstrip("/")
            check(re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9._~=-]{1,512}",base))
            u=urlsplit(self.path);check(not u.query and not u.fragment)
            p=u.path
            if p.startswith(base+"/"):p=p[len(base):]
            check(p in ("/","/generate","/activate"));return base,p
        def csrf(self,base):
            now=time.monotonic()
            for k,v in list(nonces.items()):
                if v[1]<=now:nonces.pop(k)
            check(len(nonces)<32);v=secrets.token_urlsafe(32);nonces[v]=(base,now+600);return v
        def accept(self,base,token):
            v=nonces.pop(token,None);check(v and v[0]==base and v[1]>time.monotonic())
        def do_GET(self):
            try:
                base,p=self.route();check(p=="/")
                with lock:
                    state=recovery.state();csrf=self.csrf(base)
                b=html.escape(base,quote=True);n=secrets.token_urlsafe(24)
                if not configured:
                    ui="<p>Preparação de identidades em andamento. Nenhuma inicialização disponível.</p>"
                elif not state["prepared"] and not state["initialized"]:
                    ui='<p>Gere o arquivo de recuperação e salve-o no computador. O cofre ainda não será inicializado.</p><form method="post" action="'+b+'/generate"><input type="hidden" name="csrf" value="'+csrf+'"><button>Gerar arquivo de recuperação</button></form>'
                    csrf=self.csrf(base)
                else:ui=""
                if configured:
                    ui+='<p>Selecione o arquivo salvo no computador para desbloquear e autorizar o piloto #21. A autorização é limitada ao quadro de teste; o monitor bloqueia a operação em caso de risco de memória. Há histórico de swap, mas nenhuma credencial externa nova será armazenada nesta etapa.</p><input id="key" type="file" accept=".asc"><button id="go">Ativar piloto #21</button><p id="result"></p><script nonce="'+n+'">document.getElementById("go").onclick=async()=>{if(!window.isSecureContext){document.getElementById("result").textContent="Abra o Home Assistant por HTTPS.";return}const f=document.getElementById("key").files[0];if(!f||f.size>65536)return;document.getElementById("go").disabled=true;try{const r=await fetch('+json.dumps(base+"/activate")+',{method:"POST",headers:{"Content-Type":"application/octet-stream","X-Owner-CSRF":'+json.dumps(csrf)+'},body:f,credentials:"same-origin"});document.getElementById("result").textContent=await r.text()}catch{document.getElementById("result").textContent="Conexão interrompida; não repita sem verificar o estado."}};</script>'
                msg="Inicializado" if state["initialized"] else "Não inicializado";msg+=" / "+("Selado" if state["sealed"] else "Desbloqueado")
                data=('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>OpenBao</title><style>body{font:16px system-ui;margin:24px;max-width:700px}button,input{font:inherit;margin:8px;padding:10px}</style><h1>Ativação do cofre</h1><p>'+msg+'</p>'+ui+'</html>').encode()
                self.reply(200,data,extra={"Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-"+n+"'; connect-src 'self'; form-action 'self'; frame-ancestors 'self'"})
            except Exception:self.reply(403,b"Painel indisponivel.", "text/plain; charset=utf-8")
        def do_POST(self):
            try:
                base,p=self.route();check(configured)
                sizes=self.headers.get_all("Content-Length",[]);check(len(sizes)==1 and "Transfer-Encoding" not in self.headers)
                size=int(sizes[0]);check(0<size<=65536);raw=self.rfile.read(size);check(len(raw)==size)
                with lock:
                    if p=="/generate":
                        from urllib.parse import parse_qs
                        check(self.headers.get_content_type()=="application/x-www-form-urlencoded")
                        v=parse_qs(raw.decode("ascii"),strict_parsing=True,max_num_fields=2);check(set(v)=={"csrf"} and len(v["csrf"])==1);self.accept(base,v["csrf"][0])
                        result=recovery.generate();self.reply(200,result,"application/octet-stream",{"Content-Disposition":'attachment; filename="openbao-recuperacao.asc"'});return
                    check(p=="/activate" and self.headers.get_content_type()=="application/octet-stream")
                    self.accept(base,self.headers.get("X-Owner-CSRF",""));check(recovery.state()["prepared"]);state=recovery.activate(raw)
                    if gate is not None:gate.approve_from_owner_panel()
                    print("OWNER_RECOVERY_SETUP="+state,flush=True)
                    print("OWNER_PILOT_AUTHORIZED scope=synthetic-fixture-21",flush=True)
                    self.reply(200,"Cofre desbloqueado e piloto #21 autorizado. Guarde o arquivo no computador. A conexao do Kanban sera confirmada pelo servico.".encode(),"text/plain; charset=utf-8")
            except Exception:
                print("OWNER_RECOVERY_SETUP=RECONCILE",flush=True)
                self.reply(409,b"Operacao nao confirmada. Consulte o estado antes de repetir.","text/plain; charset=utf-8")
    return ThreadingHTTPServer(("0.0.0.0",8099),Handler)
def main():
    peers=json.loads(os.environ.get("OPENBAO_OWNER_PEERS","{}"))
    admin,owner=prepare(ROOT,peers)
    c=Client(8200,ROOT/"tls")
    recovery=OwnerRecovery(c,owner,admin)
    print("OWNER_RECOVERY_PANEL=READY",flush=True)
    make_server(recovery,bool(peers),gate=OwnerPilotGate(ROOT,admin)).serve_forever()
if __name__=="__main__":
    try:main()
    except Exception:
        print("OWNER_RECOVERY_PANEL=FAIL",flush=True);raise SystemExit(1) from None
