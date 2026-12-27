"""Private HA Ingress owner approval panel. No MCP approval endpoint."""
import hashlib, hmac, html, json, logging, os, re, secrets, stat, threading
from pathlib import Path
from urllib.parse import parse_qs
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse
from starlette.routing import Route

BRIDGE_IP="172.30.32.1"
SUPERVISOR_IP="172.30.32.2"
PORT=8791
OWNER_ID=re.compile(r"^[a-f0-9]{32}$")
REQUEST_ID=re.compile(r"^[a-f0-9]{32}$")
MAX_REQUESTS=64
MAX_APPROVED=100
MAX_STATE_BYTES=65536
HEADERS={"Cache-Control":"no-store","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'","X-Content-Type-Options":"nosniff","X-Frame-Options":"SAMEORIGIN","Referrer-Policy":"same-origin"}

class OwnerGrants:
    """Pending payloads only in memory; approved exact rows survive restart."""
    def __init__(self,directory,validate):
        self.directory=Path(directory);self.validate=validate
        self.lock=threading.RLock();self.pending={};self.approved={}
        self._load()
    def _dir(self):
        fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        s=os.fstat(fd)
        if s.st_uid!=os.geteuid() or stat.S_IMODE(s.st_mode)!=0o700:
            os.close(fd);raise PermissionError("Protected directory required")
        return fd
    def _load(self):
        fd=self._dir()
        try:
            try:b=os.open("owner-approved.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
            except FileNotFoundError:return
            with os.fdopen(b,"rb") as f:
                s=os.fstat(f.fileno())
                if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1 or not 0<s.st_size<=MAX_STATE_BYTES:
                    raise PermissionError("Invalid owner approval state")
                data=json.loads(f.read(MAX_STATE_BYTES+1))
            if not isinstance(data,dict) or len(data)>MAX_APPROVED:raise ValueError("Invalid owner approval state")
            seen=set()
            for rid,row in data.items():
                if not REQUEST_ID.fullmatch(rid) or not isinstance(row,list) or len(row)!=4 or not all(isinstance(x,str) for x in row) or not self.validate(*row) or tuple(row) in seen:
                    raise ValueError("Invalid owner approval row")
                seen.add(tuple(row))
            self.approved={k:tuple(v) for k,v in data.items()}
        finally:os.close(fd)
    def _save(self,rows):
        raw=json.dumps(rows,sort_keys=True,separators=(",",":")).encode()
        if len(raw)>MAX_STATE_BYTES:raise ValueError("Owner approval state limit")
        fd=self._dir();name=".owner-approved-"+secrets.token_hex(16)
        try:
            file=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
            try:
                with os.fdopen(file,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
                os.replace(name,"owner-approved.json",src_dir_fd=fd,dst_dir_fd=fd);os.fsync(fd)
            finally:
                try:os.unlink(name,dir_fd=fd)
                except FileNotFoundError:pass
        finally:os.close(fd)
    def propose(self,agent,kind,tool,target,details):
        row=(agent,kind,tool,target)
        if not self.validate(*row):raise PermissionError("Invalid exact grant")
        # Details are already validated by the existing gateway policy. Never
        # retain full payloads on disk. Owner sees all supplied fields before approval.
        display=json.dumps(details,ensure_ascii=False,sort_keys=True,allow_nan=False)
        if len(display.encode())>16384:raise ValueError("Approval details exceed review limit")
        with self.lock:
            for rid,existing in self.approved.items():
                if existing==row:return rid,"already_approved"
            for rid,(existing,old) in self.pending.items():
                if existing==row:return rid,"pending"
            if len(self.pending)>=MAX_REQUESTS:raise ValueError("Owner approval queue full")
            rid=secrets.token_hex(16);self.pending[rid]=(row,display);return rid,"pending"
    def grants(self,agent):
        with self.lock:return tuple(row[1:] for row in self.approved.values() if row[0]==agent and self.validate(*row))
    def status(self,agent,rid):
        """Read-only receipt, scoped to request owner; no targets or arguments."""
        if not isinstance(rid,str) or not REQUEST_ID.fullmatch(rid):raise ValueError("Invalid request ID")
        with self.lock:
            row=self.approved.get(rid)
            if row is not None and row[0]==agent and self.validate(*row):return "approved"
            item=self.pending.get(rid)
            if item is not None and item[0][0]==agent and self.validate(*item[0]):return "pending"
            # No cross-agent existence oracle. Unknown also covers revocation,
            # decline and pending requests lost by a service restart.
            return "unknown"
    def view(self):
        with self.lock:return dict(self.pending),dict(self.approved)
    def decide(self,rid,action):
        with self.lock:
            if action in ("approve","decline"):
                row,_=self.pending[rid]
                if action=="approve":
                    if not self.validate(*row) or row in self.approved.values() or len(self.approved)>=MAX_APPROVED:raise PermissionError("Invalid or full approval state")
                    new={**self.approved,rid:row};self._save(new);self.approved=new
                self.pending.pop(rid)
            elif action=="revoke":
                if rid not in self.approved:raise KeyError(rid)
                new={k:v for k,v in self.approved.items() if k!=rid};self._save(new);self.approved=new
            else:raise ValueError("Unknown approval decision")

def admin_identity(request):
    # Do not trust forwarded IPs or user headers from a public MCP client.
    if request.client is None or request.client.host!=SUPERVISOR_IP:return None
    uid=request.headers.getlist("x-remote-user-id");groups=request.headers.getlist("x-remote-user-groups")
    if len(uid)!=1 or len(groups)!=1 or not OWNER_ID.fullmatch(uid[0]):return None
    if "system-admin" not in {x.strip() for x in groups[0].split(",")}:return None
    return uid[0]

def make_panel(store,static_rows=(),operations=None):
    secret=secrets.token_bytes(32)
    def form_token(user,rid,action):return hmac.new(secret,f"{user}:{rid}:{action}".encode(),hashlib.sha256).hexdigest()
    def btn(user,rid,action,label):
        token=form_token(user,rid,action)
        return f'<form method="post" action="./"><input type="hidden" name="id" value="{rid}"><input type="hidden" name="decision" value="{action}"><input type="hidden" name="csrf" value="{token}"><button>{html.escape(label)}</button></form>'
    def render(user,notice=""):
        pending,approved=store.view()
        def row_label(row):return " · ".join(html.escape(x) for x in row[:3])
        def card(rid,row,display=None):
            body=f'<h3>{row_label(row)}</h3><p>Alvo: <code>{html.escape(row[3])}</code></p>'
            if display is not None:
                body+=f'<details open><summary>Argumentos exatos para revisão</summary><pre>{html.escape(display)}</pre></details>'
                body+=btn(user,rid,"approve","Autorizar")+btn(user,rid,"decline","Recusar")
            else:body+=btn(user,rid,"revoke","Revogar")
            return "<article>"+body+"</article>"
        body="<!doctype html><html lang='pt-BR'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Permissões MCP Universal</title><style>body{font:16px system-ui;margin:20px;max-width:960px;color:#eee;background:#101010}article{background:#232323;border:1px solid #414141;border-radius:12px;padding:16px;margin:12px 0;overflow-wrap:anywhere}button{padding:12px 18px;font:inherit;margin:4px;background:#ffd400;color:#111;border:0;border-radius:8px;font-weight:bold}form{display:inline-block}pre,code{white-space:pre-wrap;overflow-wrap:anywhere}h1,h2{color:#ffd400}small{color:#ccc}</style><h1>Permissões específicas</h1><p>Autorize apenas a operação solicitada. Os modos por agente continuam valendo. O agente não pode aprovar a própria solicitação. Pedidos pendentes permanecem até decisão ou reinício; autorizações aprovadas permanecem até revogação.</p>"
        if operations is not None:body+='<p><a style="color:#ffd400" href="operacoes">Operações administrativas</a></p>'
        if notice:body+=f"<p role='status'>{html.escape(notice)}</p>"
        body+="<h2>Aguardando sua decisão</h2>"+("".join(card(k,row,display) for k,(row,display) in pending.items()) or "<p>Nenhuma solicitação.</p>")
        body+="<h2>Autorizações ativas neste painel</h2>"+("".join(card(k,row) for k,row in approved.items()) or "<p>Nenhuma autorização.</p>")
        if static_rows:
            body+="<h2>Autorizações antigas — configuração do app</h2><p>Estas continuam sob o controle da configuração original.</p>"+"".join(f'<article>{row_label(row)}<p><code>{html.escape(row[3])}</code></p></article>' for row in static_rows)
        return HTMLResponse(body,headers=HEADERS)
    async def index(request:Request):
        user=admin_identity(request)
        if not user:return PlainTextResponse("Acesso negado",status_code=403,headers=HEADERS)
        if request.method=="GET":return render(user)
        if request.headers.get("content-type","").split(";")[0]!="application/x-www-form-urlencoded":return PlainTextResponse("Formato inválido",status_code=400,headers=HEADERS)
        body=b""
        async for chunk in request.stream():
            body+=chunk
            if len(body)>4096:return PlainTextResponse("Solicitação inválida",status_code=400,headers=HEADERS)
        try:
            fields=parse_qs(body.decode("ascii"),strict_parsing=True,keep_blank_values=True,max_num_fields=3)
            if set(fields)!={"id","decision","csrf"} or any(len(x)!=1 for x in fields.values()):raise ValueError
            rid,action,token=(fields[k][0] for k in ("id","decision","csrf"))
            if not REQUEST_ID.fullmatch(rid) or action not in ("approve","decline","revoke") or not hmac.compare_digest(token,form_token(user,rid,action)):raise ValueError
        except (ValueError,TypeError,UnicodeError):
            return PlainTextResponse("Solicitação não autorizada",status_code=403,headers=HEADERS)
        try:store.decide(rid,action)
        except (OSError,KeyError,ValueError,PermissionError):return render(user,"Não foi possível aplicar; confira o estado.")
        return render(user,{"approve":"Autorização salva.","decline":"Solicitação recusada.","revoke":"Autorização revogada."}[action])
    routes=[Route("/",index,methods=["GET","POST"])]
    if operations is not None:
        from operation_panel import routes as operation_routes
        routes.extend(operation_routes(operations))
    return Starlette(routes=routes)

def start_panel(store,static_rows,operations=None):
    import uvicorn
    def run():
        try:
            uvicorn.run(make_panel(store,static_rows,operations),host=BRIDGE_IP,port=PORT,proxy_headers=False,access_log=False,log_level="warning")
        except (Exception,SystemExit):logging.getLogger("gateway.grants").error("OWNER_PANEL_UNAVAILABLE")
    threading.Thread(target=run,name="owner-panel",daemon=True).start()
