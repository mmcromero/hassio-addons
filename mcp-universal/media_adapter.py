"""Fixed private Media Bridge adapter. No generic HTTP proxy or media publication."""
from __future__ import annotations
import asyncio,base64,json,re
from pathlib import Path
import httpx
from mcp import types
from jsonschema import Draft202012Validator
from d6_private import protected_bytes
from atlas_policy import atlas_scope_values

URL="http://45c28620-umdoislab-media-bridge:8090"
MAX_JSON=4*1024*1024
PATH={"type":"string","minLength":1,"maxLength":1024}
ROOT_PATH={"type":"string","maxLength":1024,"default":""}
IDENT={"type":"string","pattern":"^[A-Za-z0-9_-]{1,80}$"}
NAME={"type":"string","minLength":1,"maxLength":80}
LIMIT={"type":"integer","minimum":1,"maximum":100,"default":50}
OFFSET={"type":"integer","minimum":0,"maximum":10000,"default":0}
PAGING={"limit":LIMIT,"offset":OFFSET}
CONF={"type":"boolean","const":True}
APPLY={"type":"boolean","default":False}
def schema(props=None,required=()):
    return {"type":"object","properties":props or {},"required":list(required),"additionalProperties":False}
# route, HTTP method, schema, description. No caller-controlled URL or method.
SPEC={
 "midias_status":("/health","GET",schema(),"Verifica configuração sem ler o acervo."),
 "midias_listar_bibliotecas":("/v2/libraries","GET",schema(),"Lista bibliotecas e categorias configuradas."),
 "midias_listar_pastas":("/v2/folders","GET",schema({"mount":{"type":"string","enum":["media","share"]},"path":ROOT_PATH,**PAGING},("mount",)),"Lista pastas de uma origem autorizada."),
 "midias_listar_itens":("/v2/items","GET",schema({"library":IDENT,"category":IDENT,**PAGING},("library",)),"Lista uma página de itens da biblioteca e suas categorias."),
 "midias_listar_arquivos":("/v1/items","GET",schema({"path":ROOT_PATH,**PAGING}),"Lista arquivos e subpastas da cópia de trabalho."),
 "midias_buscar":("/v1/search","GET",schema({"path":ROOT_PATH,"query":{"type":"string","minLength":3,"maxLength":256},"newerThan":{"type":"integer","minimum":0},"olderThan":{"type":"integer","minimum":0},"limit":LIMIT},("query",)),"Busca no acervo autorizado, com limite."),
 "midias_metadados":("/v1/metadata","GET",schema({"path":PATH},("path",)),"Metadados básicos de um arquivo; sem EXIF, token ou download."),
 "midias_preview":("/v1/preview","GET",schema({"path":PATH},("path",)),"Prévia pequena JPEG/PNG de arquivo específico; nenhum original."),
 "midias_criar_pasta":("/v1/folders","POST",schema({"path":PATH,"apply":APPLY,"confirmed":CONF},("path",)),"Planeja ou cria pasta; apply=false por padrão."),
 "midias_mover":("/v1/move","POST",schema({"source":PATH,"destination":PATH,"apply":APPLY,"confirmed":CONF},("source","destination")),"Planeja ou move arquivo com prova SHA; exige ordem específica."),
 "midias_quarentena":("/v1/quarantine","POST",schema({"path":PATH,"apply":APPLY,"confirmed":CONF},("path",)),"Planeja ou move à quarentena, sem excluir."),
 "midias_classificar":("/v2/decision","POST",schema({"library":IDENT,"path":PATH,"category":IDENT,"confirmed":CONF},("library","path","category","confirmed")),"Classifica item previamente listado na biblioteca."),
 "midias_criar_biblioteca":("/v2/libraries","POST",schema({"name":NAME,"mount":{"type":"string","enum":["media","share"]},"folder":PATH,"confirmed":CONF},("name","mount","folder","confirmed")),"Cria biblioteca para pasta existente."),
 "midias_categoria":("/v2/categories","POST",schema({"library":IDENT,"action":{"type":"string","enum":["add","rename","archive","restore"]},"name":NAME,"id":IDENT,"confirmed":CONF},("library","action","confirmed")),"Adiciona, renomeia, arquiva ou restaura categoria sem apagar."),
}
MEDIA=frozenset(SPEC)
MEDIA_READ=frozenset(n for n,(_,method,_,_) in SPEC.items() if method=="GET")
# Returned data is a narrow, declarative projection. Never echo arbitrary upstream fields.
FIELDS=frozenset(("ok","configured","service","id","name","kind","mount","mounts","folder","folders","library","libraries","categories","category","active","read_only","path","file","files","items","results","total","classified","truncated","size","bytes","type","mime","extension","modified","modifiedAt","mtime","created","width","height","duration","dry_run","action","source","destination","operation_id","sha256","status","count","totalCount","hasMore","result","offset","limit","next_offset"))
LIST_KEYS=frozenset(("folders","files","items","results"))
def validate_media_route(route):
    if set(route)!={"url","header","tools","credential_file"} or route["url"]!=URL or route["header"]!="X-Bridge-Key" or not isinstance(route["credential_file"],str) or not Path(route["credential_file"]).is_absolute():
        raise ValueError("Media Bridge private route required")
def clean_path(value,*,root=False):
    if root and value=="":return value
    if not isinstance(value,str) or not value or len(value)>1024 or value.startswith("/") or "\\" in value or any(ord(c)<32 or ord(c)==127 for c in value) or any(x in ("",".","..") or x.startswith(".") for x in value.split("/")):
        raise PermissionError("Relative media path required")
    return value
def media_catalog(route):
    return {n:types.Tool(name=n,description=SPEC[n][3],inputSchema=SPEC[n][2],annotations=types.ToolAnnotations(readOnlyHint=n in MEDIA_READ,destructiveHint=n not in MEDIA_READ)) for n in route["tools"] if n in MEDIA}
def media_args(tool,args):
    Draft202012Validator(SPEC[tool][2]).validate(args)
    args=atlas_scope_values(args)
    for field in ("path","source","destination","folder"):
        if field in args:clean_path(args[field],root=tool in ("midias_listar_pastas","midias_listar_arquivos","midias_buscar") and field=="path")
    if tool=="midias_mover" and (args["source"]==args["destination"] or args["destination"].startswith(args["source"]+"/")):raise PermissionError("Overlapping media paths")
    if tool=="midias_categoria":
        action=args["action"]
        if ("name" in args)!=(action in ("add","rename")) or ("id" in args)!=(action!="add"):raise PermissionError("Explicit category fields required")
    if tool not in MEDIA_READ:
        if tool in ("midias_criar_pasta","midias_mover","midias_quarentena"):
            apply=args.get("apply",False)
            if apply and args.get("confirmed") is not True:raise PermissionError("Owner confirmation required")
            if not apply and "confirmed" in args:raise PermissionError("Preview is not a write")
            native={k:v for k,v in args.items() if k!="confirmed"}
            if apply:native["confirmation"]={"midias_criar_pasta":"CRIAR_PASTA","midias_mover":"MOVER","midias_quarentena":"QUARENTENA"}[tool]
            return native
        if args.get("confirmed") is not True:raise PermissionError("Owner confirmation required")
        return {k:v for k,v in args.items() if k!="confirmed"}
    return args
def project(value,depth=0,budget=None):
    if budget is None:budget=[20000]
    budget[0]-=1
    if budget[0]<0 or depth>10:raise ValueError("Media projection limit")
    if value is None or type(value) in (int,float,bool):return value
    if isinstance(value,str):return value[:1024] if not any(ord(c)<32 for c in value) else "[omitido]"
    if isinstance(value,list):return [project(x,depth+1,budget) for x in value[:100]]
    if isinstance(value,dict):return {k:project(v,depth+1,budget) for k,v in value.items() if k in FIELDS}
    raise ValueError("Media response invalid")
def paged(data,args):
    if not isinstance(data,dict):return project(data)
    data=dict(data);off=args.get("offset",0);lim=args.get("limit",50)
    for key in LIST_KEYS:
        if isinstance(data.get(key),list):
            rows=data[key];data[key]=rows[off:off+lim]
            if off+lim<len(rows):data["next_offset"]=off+lim
    data["offset"]=off;data["limit"]=lim
    return project(data)
async def media_request(route,tool,args,recheck):
    key=protected_bytes(route["credential_file"],257).decode("ascii").rstrip("\n")
    if not re.fullmatch(r"[\x21-\x7e]{32,256}",key):raise ValueError("Media Bridge key invalid")
    if tool is None:return media_catalog(route)
    if tool not in media_catalog(route):raise PermissionError("Media tool not authorized")
    a=media_args(tool,dict(args or {}));path,method,_,_=SPEC[tool]
    params={k:v for k,v in a.items() if k!="offset" and (k!="limit" or tool=="midias_buscar")} if method=="GET" else None
    if tool=="midias_preview":params["size"]="small"
    recheck()
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=httpx.Timeout(30,connect=8)) as client:
        async with asyncio.timeout(40):
            async with client.stream(method,URL+path,params=params,json=a if method=="POST" else None,headers={"X-Bridge-Key":key,"Accept":"application/json"}) as r:
                if r.status_code!=200 or r.headers.get("content-type","").split(";")[0].lower()!="application/json":raise ValueError("Media Bridge refused request")
                raw=bytearray()
                async for chunk in r.aiter_bytes():
                    if len(raw)+len(chunk)>MAX_JSON:raise ValueError("Media response too large; use a narrower path")
                    raw.extend(chunk)
    if key.encode() in raw:raise ValueError("Media response blocked")
    data=json.loads(raw)
    if tool=="midias_preview":
        if not isinstance(data,dict) or data.get("mime") not in ("image/png","image/jpeg"):raise ValueError("Preview MIME invalid")
        encoded=data.get("base64")
        if not isinstance(encoded,str) or len(encoded)>900000:raise ValueError("Preview too large")
        payload=base64.b64decode(encoded,validate=True)
        if len(payload)!=data.get("bytes") or not 0<len(payload)<=650000 or not payload.startswith(b"\x89PNG\r\n\x1a\n" if data["mime"]=="image/png" else b"\xff\xd8\xff"):raise ValueError("Preview bytes invalid")
        return types.CallToolResult(content=[types.ImageContent(type="image",mimeType=data["mime"],data=encoded)])
    safe=paged(data,a) if tool in ("midias_listar_pastas","midias_listar_itens","midias_listar_arquivos","midias_buscar") else project(data)
    if not isinstance(safe,dict):safe={"items":safe}
    return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(safe,ensure_ascii=False))],structuredContent=safe)
