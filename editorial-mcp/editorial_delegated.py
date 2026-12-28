"""Optional private MCP bridge with authenticated actor delegation to Central.
Normal CEI/OAuth/PWA server stays independent; Workspace is not exposed here.
"""
import json,re,socket
from pathlib import Path
from urllib.request import Request,build_opener,HTTPSHandler,ProxyHandler
from urllib.error import HTTPError,URLError
import server as editorial
from delegated_tls import ACTORS,BRIDGE_HOST,BRIDGE_PORT,CENTRAL_HOST,CENTRAL_PORT,PrivateServer,PrivateHandler,read_config,server_context,client_context,start

class DelegatedCentral:
    def __init__(self,context):
        self.origin=f"https://{CENTRAL_HOST}:{CENTRAL_PORT}"
        self.opener=build_opener(ProxyHandler({}),editorial.NoRedirect(),HTTPSHandler(context=context))
    def call(self,actor,action,data,*,request_id=None,index=None,mime=None,account=None):
        if actor not in ACTORS or action not in ("receipt","upload","commit","accounts","resolve","drive_stage","drive_validate"):
            raise editorial.Refused("Operação não permitida")
        upload=action=="upload"
        headers={"X-Universal-Actor":actor,"X-Editorial-Action":"import_"+action,
                 "Content-Type":mime if upload else "application/json"}
        if account is not None:
            if not isinstance(account,str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,39}",account):
                raise editorial.Refused("Destino inválido")
            headers["X-Editorial-Account"]=account
        if upload:headers.update({"X-Import-Id":request_id,"X-Media-Index":str(index)})
        try:
            with self.opener.open(Request(self.origin+"/editorial/api/"+("media" if upload else "drafts"),
                    data if upload else json.dumps(data).encode(),headers,method="POST"),timeout=27 if action in ("drive_stage","drive_validate") else 18) as res:
                if res.headers.get_content_type()!="application/json":raise editorial.Refused("Resposta da Central inválida")
                raw=res.read(65537)
            if len(raw)>65536:raise editorial.Refused("Resposta da Central inválida")
            obj=json.loads(raw)
            if type(obj) is not dict:raise editorial.Refused("Resposta da Central inválida")
            return obj
        except HTTPError as exc:
            status=exc.code;exc.close()
            raise editorial.Refused("Central recusou a operação (HTTP %d)"%status) from None
        except (URLError,OSError,ValueError):
            raise editorial.Refused("Central indisponível; consulte o mesmo recibo antes de repetir") from None

def dispatch(central,actor,request):
    if (type(request) is not dict or request.get("jsonrpc")!="2.0" or type(request.get("method")) is not str
            or actor not in ACTORS):
        return 400,{"error":"invalid_request"}
    method=request["method"];params=request.get("params",{})
    if type(params) is not dict:return 400,{"error":"invalid_params"}
    if "id" not in request:
        return (202,None) if method=="notifications/initialized" else (400,{"error":"invalid_request"})
    ident=request["id"]
    if type(ident) not in (str,int):return 400,{"error":"invalid_id"}
    result={"jsonrpc":"2.0","id":ident}
    try:
        if method in ("initialize","ping","tools/list"):
            eligible=central.call(actor,"accounts",{})
            if not eligible.get("accounts") or eligible.get("publishingAvailable") is not False:
                raise editorial.Refused("Nenhuma conta editorial provisionada para esta conexão")
        if method=="initialize":
            version=params.get("protocolVersion")
            result["result"]={"protocolVersion":version if version in editorial.PROTOCOLS else editorial.PROTOCOLS[0],
                "capabilities":{"tools":{}},"serverInfo":{"name":"central-editorial-universal","version":editorial.VERSION}}
        elif method=="ping":result["result"]={}
        elif method=="tools/list":result["result"]={"tools":editorial._multi_tools()}
        elif method=="tools/call":
            args=params.get("arguments",{});name=params.get("name")
            if type(args) is not dict or set(params)-{"name","arguments","_meta"}:
                raise editorial.Refused("Argumentos inválidos")
            # Reuse existing account resolution, manifest, content and receipt
            # validators. The second parameter is NOT a credential: only this
            # closed service transport consumes it as the authenticated actor.
            value=editorial.multi_call(central,actor,name,args)
            result["result"]={"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)}]}
        else:result["error"]={"code":-32601,"message":"Method not found"}
    except editorial.Refused as exc:
        if method=="tools/call":
            result["result"]={"content":[{"type":"text","text":str(exc)}],"isError":True}
        else:
            result["error"]={"code":-32001,"message":"Conta ou origem editorial não provisionada"}
    return 200,result

def handler_for(central):
    class DelegatedHandler(PrivateHandler):
        def do_POST(self):
            actor=self.actor()
            if actor is None or not self.transport_https():return self.respond(403,{"error":"unauthorized"})
            if self.path!="/mcp":return self.respond(404,{"error":"not_found"})
            lengths=self.headers.get_all("Content-Length",[])
            if (len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,8}",lengths[0])
                    or not 0<int(lengths[0])<=editorial.MAX_BODY
                    or self.headers.get_all("Content-Type",[])!=["application/json"]):
                return self.respond(400,{"error":"invalid_body"})
            try:
                length=int(lengths[0]);raw=self.rfile.read(length)
                if len(raw)!=length:return self.respond(400,{"error":"incomplete_body"})
                status,result=dispatch(central,actor,json.loads(raw))
            except (ValueError,TypeError,OverflowError,RecursionError,socket.timeout):
                return self.respond(400,{"error":"invalid_request"})
            self.respond(status,result)
    return DelegatedHandler

def start_optional(root):
    root=Path(root)
    if not (root/"config.json").exists():return None
    cfg=read_config(root)
    if set(cfg)!={"client_sha256","upstream_sha256"} or type(cfg["upstream_sha256"]) is not str or not re.fullmatch(r"[a-f0-9]{64}",cfg["upstream_sha256"]):
        raise ValueError("invalid bridge delegation configuration")
    central=DelegatedCentral(client_context(root,cfg["upstream_sha256"]))
    server=PrivateServer(("0.0.0.0",BRIDGE_PORT),handler_for(central),server_context(root),cfg["client_sha256"],BRIDGE_HOST+":"+str(BRIDGE_PORT))
    return start(server)

