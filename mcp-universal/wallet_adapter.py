"""Fixed private check-in API, no access to Wallet credentials or commercial orders."""
from __future__ import annotations
import asyncio,hashlib,json,re
from pathlib import Path
import httpx
from jsonschema import Draft202012Validator
from mcp import types
from d6_private import protected_bytes
from atlas_policy import atlas_scope_values
URL="http://local-umdoislab-wallet-checkin:8101"
BASE="/internal/universal/v1/"
CONF={"type":"boolean","const":True}
LOCATION={"name":{"type":"string","minLength":1,"maxLength":100},"latitude":{"type":"number","minimum":-90,"maximum":90},"longitude":{"type":"number","minimum":-180,"maximum":180},"address":{"type":"string","maxLength":180}}
FIELDS=("name","latitude","longitude","confirmed")
def schema(a=None,required=()):
    return {"type":"object","properties":a or {},"required":list(required),"additionalProperties":False}
SPEC={
 "wallet_status":("status","GET",schema(),"Estado do check-in/avisos, sem dados de clientes."),
 "wallet_contagem":("count","GET",schema(),"Contagem de objetos individuais salvos no Google, não pessoas únicas."),
 "wallet_listar_locais":("locations","GET",schema(),"Lista locais favoritos e local ativo do proprietário."),
 "wallet_historico_avisos":("notices","GET",schema(),"Histórico e saldo de avisos sem dados de clientes."),
 "wallet_salvar_local":("save-location","POST",schema({**LOCATION,"confirmed":CONF},FIELDS),"Salva favorito sem ativar."),
 "wallet_ativar_novo":("new-location","POST",schema({**LOCATION,"remember":{"type":"boolean"},"confirmed":CONF},FIELDS),"Ativa novo check-in, opcionalmente guarda favorito."),
 "wallet_ativar_favorito":("activate-favorite","POST",schema({"id":{"type":"string","pattern":"^[a-f0-9]{32}$"},"confirmed":CONF},("id","confirmed")),"Ativa favorito já existente."),
 "wallet_encerrar_local":("end-location","POST",schema({"confirmed":CONF},("confirmed",)),"Encerra check-in atual."),
 "wallet_reconciliar_local":("retry-location","POST",schema({"confirmed":CONF},("confirmed",)),"Retoma alteração pendente somente quando Marco pedir; não repetir automaticamente."),
 "wallet_reconciliar_aviso":("reconcile-notice","POST",schema({"confirmed":CONF},("confirmed",)),"Consulta Google e concilia aviso pendente; não dispara novo aviso."),
 "wallet_enviar_aviso":("send-notice","POST",schema({"operationId":{"type":"string","pattern":"^[A-Za-z0-9_-]{8,100}$"},"category":{"type":"string","enum":["local","promocao","site"]},"title":{"type":"string","minLength":1,"maxLength":80},"body":{"type":"string","minLength":1,"maxLength":500},"expires":{"type":"integer","minimum":1},"confirmed":CONF},("operationId","category","title","body","expires","confirmed")),"NOTIFICA clientes reais. Só após Marco aprovar texto, categoria e validade exatos. Não repetir se resultado ambíguo."),
}
WALLET=frozenset(SPEC)
WALLET_READ=frozenset(n for n,(_,m,_,_) in SPEC.items() if m=="GET")
STATUS={"mode","connection_ready","remote_locations_count","individual_prepared","individual_active","notice_remaining","notices_enabled","location_active","location_pending","favorites_count"}
POINT={"name","latitude","longitude","address"}
NOTICE={"id","category","title","body","expires","created","status"}
def validate_wallet_route(route):
    if set(route)!={"url","header","credential_file","tools"} or route["url"]!=URL or route["header"]!="Authorization" or not isinstance(route["credential_file"],str) or not Path(route["credential_file"]).is_absolute():
        raise ValueError("Wallet private route required")
def wallet_catalog(route):
    return {n:types.Tool(name=n,description=SPEC[n][3],inputSchema=SPEC[n][2],
                        annotations=types.ToolAnnotations(readOnlyHint=n in WALLET_READ,destructiveHint=n not in WALLET_READ)) for n in route["tools"] if n in WALLET}
def select(obj,fields):
    if not isinstance(obj,dict):raise ValueError("Wallet response invalid")
    out={k:v for k,v in obj.items() if k in fields}
    if not all(v is None or type(v) in (int,float,bool) or isinstance(v,str) and len(v)<=600 for v in out.values()):raise ValueError("Wallet response fields")
    return out
def point(p):return None if p is None else select(p,POINT)
def projection(tool,data):
    if tool=="wallet_contagem":return select(data,{"prepared","active","issued_objects","saved_objects","as_of","metric"})
    if tool=="wallet_listar_locais":
        if not isinstance(data,dict) or not isinstance(data.get("favorites"),dict) or len(data["favorites"])>100:raise ValueError("Wallet favorites")
        favorites={i:point(p) for i,p in data["favorites"].items() if re.fullmatch(r"[a-f0-9]{32}",i)}
        if len(favorites)!=len(data["favorites"]):raise ValueError("Wallet favorite identifier")
        return {"active":point(data.get("active")),"pending":data.get("pending") is True,"favorites":favorites}
    if tool in ("wallet_enviar_aviso","wallet_historico_avisos","wallet_reconciliar_aviso"):
        if not isinstance(data,dict) or not isinstance(data.get("history"),list) or len(data["history"])>30:raise ValueError("Wallet notice receipt")
        return {**select(data,{"notice_remaining","notices_enabled"}),"history":[select(x,NOTICE) for x in data["history"]]}
    out=select(data,STATUS)
    if "active" in data:out["active"]=point(data["active"])
    return out
async def wallet_request(agent,route,tool,args,recheck):
    key=protected_bytes(route["credential_file"],44).decode("ascii").rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",key):raise ValueError("Wallet service key invalid")
    if tool is None:return wallet_catalog(route)
    if tool not in wallet_catalog(route):raise PermissionError("Wallet operation not authorized")
    path,method,shape,_=SPEC[tool]
    a=dict(args or {});Draft202012Validator(shape).validate(a);a=atlas_scope_values(a)
    if method=="POST" and a.get("confirmed") is not True:raise PermissionError("Explicit owner confirmation required")
    if tool=="wallet_enviar_aviso":
        a["id"]=hashlib.sha256((agent+"\x00"+a.pop("operationId")).encode()).hexdigest()[:32]
    recheck()
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=httpx.Timeout(30,connect=8)) as client:
        async with asyncio.timeout(40):
            async with client.stream(method,URL+BASE+path,json=a if method=="POST" else None,headers={"Authorization":"Bearer "+key,"Accept":"application/json"}) as r:
                if r.status_code!=200 or r.headers.get("content-type","").split(";")[0].lower()!="application/json":raise ValueError("Wallet operation not confirmed; consult state/history before retry")
                raw=bytearray()
                async for chunk in r.aiter_bytes():
                    if len(raw)+len(chunk)>256*1024:raise ValueError("Wallet response too large")
                    raw.extend(chunk)
    if key.encode() in raw:raise ValueError("Wallet private response blocked")
    safe=projection(tool,json.loads(raw))
    return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(safe,ensure_ascii=False))],structuredContent=safe)
