"""Private, opt-in service interface for the owner-controlled MCP Universal.

It is not an Ingress proxy, public pass endpoint, or credential API.
"""
import hmac,json,os,re,stat,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from checkin import Rejected,NotConfirmed

KEY_FILE=Path("/data/universal-mcp-token")
BASE="/internal/universal/v1/"
HOST="45c28620-umdoislab-wallet-checkin:8101"
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")

def read_key(path=KEY_FILE):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        i=os.fstat(f.fileno())
        if not stat.S_ISREG(i.st_mode) or i.st_nlink!=1 or i.st_uid not in (0,os.geteuid()) or stat.S_IMODE(i.st_mode) not in (0o400,0o600) or not 43<=i.st_size<=44:
            raise ValueError("private_key_identity")
        key=f.read(45).decode("ascii").rstrip("\n")
    if not TOKEN.fullmatch(key):raise ValueError("private_key_format")
    return key

def status(state):
    return {k:state[k] for k in ("mode","connection_ready","remote_locations_count","individual_prepared","individual_active","notice_remaining","notices_enabled") if k in state}|{
        "location_active":state.get("active") is not None,
        "location_pending":state.get("pending") is not None,
        "favorites_count":len(state.get("favorites",{}))}
def point(value):
    if value is None:return None
    if not isinstance(value,dict):raise ValueError("point")
    return {k:value[k] for k in ("name","latitude","longitude","address") if k in value}

def locations(state):
    return {"active":point(state.get("active")),"pending":state.get("pending") is not None,
            "favorites":{i:point(p) for i,p in state.get("favorites",{}).items()}}
def notices(state):
    return {"notice_remaining":state.get("notice_remaining"),"notices_enabled":state.get("notices_enabled"),
            "history":[{k:row[k] for k in ("id","category","title","body","expires","created","status") if k in row} for row in state.get("notice_history",[])]}

def dispatch(app,path,body):
    if not isinstance(body,dict) or body.get("confirmed") is not True:raise Rejected("Confirmação específica necessária.")
    a=dict(body);a.pop("confirmed")
    if path in ("save-location","new-location"):
        required={"name","latitude","longitude"}
        allowed=required|{"address"}|({"remember"} if path=="new-location" else set())
        if not required<=set(a)<=allowed or ("remember" in a and type(a["remember"]) is not bool):raise Rejected("Dados de local inválidos.")
        response=app.change({"action":"save" if path=="save-location" else "new",**a})
        return status(response)|{"active":point(response["active"])}
    if path=="activate-favorite":
        if set(a)!={"id"} or not isinstance(a["id"],str) or not re.fullmatch(r"[a-f0-9]{32}",a["id"]):raise Rejected("Favorito inválido.")
        response=app.change({"action":"favorite","id":a["id"]});return status(response)|{"active":point(response["active"])}
    if path in ("end-location","retry-location"):
        if a:raise Rejected("Argumentos inválidos.")
        return status(app.change({"action":"end" if path=="end-location" else "retry"}))
    if path=="reconcile-notice":
        if a:raise Rejected("Argumentos inválidos.")
        return notices(app.notice({"action":"reconcile"}))
    if path=="send-notice":
        if set(a)!={"id","category","title","body","expires"}:raise Rejected("Aviso inválido.")
        return notices(app.notice({"action":"send",**a,"confirmed":True}))
    raise Rejected("Operação desconhecida.")

def private_handler(app,key,*,host=HOST):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def setup(self):
            super().setup();self.connection.settimeout(15)
        def answer(self,code,data):
            raw=json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()
            if key.encode() in raw:code=500;raw=b'{"error":"private_response_blocked"}'
            self.send_response(code);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff");self.end_headers();self.wfile.write(raw)
        def target(self):
            supplied=self.headers.get_all("Authorization",[])
            if (len(supplied)!=1 or not supplied[0].isascii() or not hmac.compare_digest(supplied[0],"Bearer "+key)):
                self.answer(401,{"error":"authorization_required"});return None
            if self.headers.get_all("Host",[])!=[host] or not self.path.startswith(BASE) or self.path.count("/")!=4 or "?" in self.path or "#" in self.path:
                self.answer(404,{"error":"route_not_found"});return None
            return self.path[len(BASE):]
        def do_GET(self):
            path=self.target()
            if path is None:return
            try:
                if path=="status":data=status(app.view())
                elif path=="locations":data=locations(app.view())
                elif path=="notices":data=notices(app.view())
                elif path=="count":
                    source=app.individual_status()
                    data={k:source[k] for k in ("prepared","active","issued_objects","saved_objects","as_of","metric") if k in source}
                else:return self.answer(404,{"error":"route_not_found"})
                self.answer(200,data)
            except (Rejected,NotConfirmed,ValueError,TypeError,KeyError):
                self.answer(503,{"error":"wallet_read_unconfirmed"})
        def do_POST(self):
            path=self.target()
            if path is None:return
            if path not in ("save-location","new-location","activate-favorite","end-location","retry-location","send-notice","reconcile-notice"):
                return self.answer(404,{"error":"route_not_found"})
            try:
                length=self.headers.get_all("Content-Length",[])
                if len(length)!=1 or not length[0].isascii() or not length[0].isdigit() or not 0<int(length[0])<=4096 or self.headers.get_content_type()!="application/json":
                    return self.answer(400,{"error":"invalid_body"})
                raw=self.rfile.read(int(length[0]))
                if len(raw)!=int(length[0]) or key.encode() in raw:return self.answer(400,{"error":"invalid_body"})
                def unique(pairs):
                    d=dict(pairs)
                    if len(d)!=len(pairs):raise ValueError("duplicate")
                    return d
                response=dispatch(app,path,json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("constant"))))
                self.answer(200,response)
            except NotConfirmed:self.answer(502,{"error":"operation_unconfirmed_do_not_retry"})
            except (Rejected,ValueError,TypeError,KeyError):self.answer(400,{"error":"operation_refused"})
    return Handler

def start(app):
    key=read_key()
    httpd=ThreadingHTTPServer(("0.0.0.0",8101),private_handler(app,key))
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    return httpd
