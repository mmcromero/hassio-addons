"""Closed private service adapters for Kanban and credential request metadata.

No provider credentials are issued or exposed. Kanban's existing mTLS owner
catalog is reused with a distinct Universal certificate, and operation IDs
are namespaced by local identity. Credentials are metadata-only. Both routes
must be explicitly installed and owner panel permissions remain default-off.
"""
from __future__ import annotations
import asyncio, hashlib, json, os, re, ssl, stat
from pathlib import Path
import httpx
from jsonschema import Draft202012Validator
from mcp import types
from atlas_policy import atlas_clean_read, atlas_scope_values

PROTO="2025-11-25"
KANBAN_URL="https://45c28620-central-kanban:8444/internal/kanban-mcp-shared"
CREDENTIAL_URL="http://45c28620-central-de-credenciais:18101/mcp"
KANBAN=frozenset("kanban_"+x for x in ("discover","get_board","get_card","verify","ensure_board","add_issue","create_draft","edit_draft","move","reorder","configure_columns"))
KANBAN_READ=frozenset("kanban_"+x for x in ("discover","get_board","get_card","verify"))
CREDENTIALS=frozenset(("credential_prepare","credential_request_status","credential_edit","credential_delete"))
CREDENTIAL_READ=frozenset(("credential_request_status",))
MAX_REPLY=512*1024
OPID=re.compile(r"^[A-Za-z0-9_-]{8,100}$")
HEX64=re.compile(r"^[a-f0-9]{64}$")
UUID=re.compile(r"^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}$")
CREDENTIAL_STATES=frozenset(("existing","awaiting_owner","deleted","closed","stored","unconfirmed"))
CREDENTIAL_ERRORS=frozenset(("SECRET_LIKE_CONTENT","CREDENTIAL_REQUEST_CONFLICT","CREDENTIAL_REQUEST_NOT_FOUND","METADATA_WRITES_DISABLED","CREDENTIAL_CATALOG_LIMIT","INVALID_CREDENTIAL","INVALID_ISSUANCE_URL","CREDENTIAL_HAS_SECRET","REQUEST_NOT_CONFIRMED"))
LEASE=re.compile(r"^[a-f0-9]{32}$")
SERVICE_NAMES={"kanban":"central-kanban","credenciais":"central-credential-metadata"}
SECRET_FIELDS=frozenset(("vaultItemId","vaultItemName","vaultState","vaultVersion","secret","password","token","credential_value"))

def validate_route(service,route):
    if service=="kanban":
        expected={"url","header","tools","cert_file","key_file","ca_file","ca_sha256"}
        if set(route)!=expected or route.get("url")!=KANBAN_URL or route.get("header")!="mTLS" or not HEX64.fullmatch(route.get("ca_sha256","")):
            raise ValueError("Invalid Kanban private mTLS route")
        fields=("cert_file","key_file","ca_file")
    else:
        expected={"url","header","tools","credential_file"}
        if set(route)!=expected or route.get("url")!=CREDENTIAL_URL or route.get("header")!="Authorization":
            raise ValueError("Invalid metadata-only private route")
        fields=("credential_file",)
    if any(not isinstance(route.get(f),str) or not Path(route[f]).is_absolute() for f in fields):
        raise ValueError("Private material path required")

def protected_bytes(filename,max_bytes=65536):
    fd=os.open(filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        i=os.fstat(f.fileno())
        if not stat.S_ISREG(i.st_mode) or i.st_nlink!=1 or i.st_uid not in (0,os.geteuid()) or i.st_mode&0o037 or not 1<=i.st_size<=max_bytes:
            raise ValueError("Private file identity")
        b=f.read(max_bytes+1)
        if len(b)!=i.st_size:raise ValueError("Private file changed")
        return b

def kanban_tls(route):
    # The CA is a single pinned server leaf; hostname verification stays on.
    # Config paths are read-only to the service; no trust_env or redirects.
    ca=protected_bytes(route["ca_file"])
    der=ssl.PEM_cert_to_DER_cert(ca.decode("ascii"))
    if hashlib.sha256(der).hexdigest()!=route["ca_sha256"]:
        raise ValueError("Kanban server certificate pin mismatch")
    protected_bytes(route["cert_file"]);protected_bytes(route["key_file"])
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.check_hostname=True
    ctx.verify_mode=ssl.CERT_REQUIRED
    ctx.load_verify_locations(cadata=ca.decode("ascii"))
    if hasattr(ssl,"VERIFY_X509_PARTIAL_CHAIN"):ctx.verify_flags|=ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.load_cert_chain(route["cert_file"],route["key_file"])
    return ctx

def namespaced_operation(agent,value):
    if not isinstance(value,str) or not OPID.fullmatch(value):raise PermissionError("Exact operationId required")
    return hashlib.sha256((agent+"\x00"+value).encode()).hexdigest()

async def json_post(client,url,message,headers,*,expect=200):
    async with asyncio.timeout(40):
        async with client.stream("POST",url,json=message,headers={"Accept":"application/json","Content-Type":"application/json",**headers}) as r:
            if r.status_code!=expect:
                # no upstream body/secret or URL in error, safe caller can
                # decide whether a preflight failed; never retry tool/call.
                raise httpx.HTTPStatusError("Private service refused request",request=r.request,response=r)
            if expect==202:return None,dict(r.headers)
            if r.headers.get("content-type","").split(";")[0].lower()!="application/json":raise ValueError("Private non-JSON response")
            out=bytearray()
            async for b in r.aiter_bytes():
                if len(out)+len(b)>MAX_REPLY:raise ValueError("Private service response too large")
                out.extend(b)
            return json.loads(out),dict(r.headers)

def rpc_result(obj,idx):
    if not isinstance(obj,dict) or obj.get("jsonrpc")!="2.0" or type(obj.get("id")) is not int or obj["id"]!=idx or "error" in obj or not isinstance(obj.get("result"),dict):
        raise ValueError("Private RPC failed")
    return obj["result"]

def exact_catalog(result,route,ceiling,read_names):
    rows=result.get("tools")
    if not isinstance(rows,list) or len(rows)>64:raise ValueError("Private catalog")
    out={}
    for raw in rows:
        t=types.Tool.model_validate(raw)
        if t.name not in ceiling or t.name not in route["tools"]:continue
        if t.name in out:raise ValueError("Duplicate private tool")
        desc=(t.description or t.name)+(" Pedido específico de Marco; operação real com recibo. Não repetir falhas ambíguas." if t.name not in read_names else " Consulta limitada.")
        out[t.name]=t.model_copy(update={"description":desc,"annotations":types.ToolAnnotations(readOnlyHint=t.name in read_names,destructiveHint=t.name not in read_names)})
    return out

def content_result(service,payload,operation_map=None):
    result=types.CallToolResult.model_validate({k:v for k,v in payload.items() if k in ("content","structuredContent","isError")})
    if len(result.content)!=1 or not isinstance(result.content[0],types.TextContent):raise ValueError("Unexpected private result envelope")
    data=json.loads(result.content[0].text)
    if not isinstance(data,dict):raise ValueError("Private result object required")
    if service=="credenciais":
        # Only an opaque request ID/state/error. No values, vault references,
        # paths or credential records, even if the upstream changes.
        safe={}
        if isinstance(data.get("id"),str) and UUID.fullmatch(data["id"]):safe["id"]=data["id"]
        if isinstance(data.get("state"),str) and data["state"] in CREDENTIAL_STATES:safe["state"]=data["state"]
        if isinstance(data.get("error"),str) and data["error"] in CREDENTIAL_ERRORS:safe["error"]=data["error"]
        if not (set(safe)=={"id","state"} or set(safe)=={"error"}):raise ValueError("Metadata receipt unavailable")
        data=safe
    else:
        data=atlas_clean_read(data)
        if operation_map:
            upstream,original=operation_map
            def restore(v):
                if isinstance(v,dict):return {k:restore(x) for k,x in v.items()}
                if isinstance(v,list):return [restore(x) for x in v]
                return original if v==upstream else v
            data=restore(data)
    rendered=json.dumps(data,ensure_ascii=False,separators=(",",":"))
    if len(rendered.encode())>120000:raise ValueError("Private result too large")
    return types.CallToolResult(content=[types.TextContent(type="text",text=rendered)],structuredContent=data,isError=result.isError)

class KanbanClient:
    def __init__(self):
        self.sessions={}
        self.locks={}
    async def request(self,agent,route,tool,args,recheck):
        lock=self.locks.setdefault(agent,asyncio.Lock())
        async with lock:
            async with httpx.AsyncClient(verify=kanban_tls(route),trust_env=False,follow_redirects=False,timeout=httpx.Timeout(30,connect=8)) as client:
                status,_=await json_post(client,KANBAN_URL+"/status",{}, {})
                lease=status.get("lease_id") if isinstance(status,dict) else None
                if not isinstance(lease,str) or not LEASE.fullmatch(lease):raise ValueError("Invalid Kanban lease status")
                # A changed lease or route creates a new session. Only the
                # read-only preflight may retry a clearly rejected session.
                binding=hashlib.sha256(json.dumps([route,lease],sort_keys=True).encode()).hexdigest()
                sess=self.sessions.get(agent)
                headers={"x-kanban-direct-grant":lease}
                if sess and sess[0]==binding:
                    sid=sess[1];headers.update({"Mcp-Session-Id":sid,"MCP-Protocol-Version":PROTO})
                else:sess=None
                async def initialize():
                    self.sessions.pop(agent,None)
                    headers.pop("Mcp-Session-Id",None);headers.pop("MCP-Protocol-Version",None)
                    value,h=await json_post(client,KANBAN_URL,{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":PROTO,"capabilities":{},"clientInfo":{"name":"mcp-universal","version":"1"}}},headers)
                    init=rpc_result(value,1)
                    if init.get("protocolVersion")!=PROTO or init.get("serverInfo",{}).get("name")!=SERVICE_NAMES["kanban"]:raise ValueError("Kanban server identity")
                    sid=h.get("mcp-session-id")
                    if not isinstance(sid,str) or not HEX64.fullmatch(sid):raise ValueError("Kanban session identity")
                    headers.update({"Mcp-Session-Id":sid,"MCP-Protocol-Version":PROTO})
                    await json_post(client,KANBAN_URL,{"jsonrpc":"2.0","method":"notifications/initialized"},headers,expect=202)
                    self.sessions[agent]=(binding,sid)
                async def tools_list():
                    value,_=await json_post(client,KANBAN_URL,{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}},headers)
                    return exact_catalog(rpc_result(value,2),route,KANBAN,KANBAN_READ)
                if not sess:await initialize()
                try:available=await tools_list()
                except httpx.HTTPStatusError as exc:
                    if not sess or exc.response.status_code not in (401,403):raise
                    await initialize();available=await tools_list()
                if tool is None:return available
                if tool not in available:raise PermissionError("Kanban tool not available")
                args=dict(args or {});Draft202012Validator(available[tool].inputSchema).validate(args)
                args=atlas_scope_values(args)
                if len(json.dumps(args,ensure_ascii=False).encode())>30000:raise PermissionError("Kanban arguments too large")
                operation_map=None
                if "operationId" in args:
                    original=args["operationId"]
                    args["operationId"]=namespaced_operation(agent,original)
                    operation_map=(args["operationId"],original)
                recheck()
                # No retry of any call, whether write or read, once dispatched.
                v,_=await json_post(client,KANBAN_URL,{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":tool,"arguments":args}},headers)
                return content_result("kanban",rpc_result(v,3),operation_map)

async def credential_request(agent,route,tool,args,recheck):
    token=protected_bytes(route["credential_file"],44).decode("ascii").rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):raise ValueError("Invalid metadata token")
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=httpx.Timeout(30,connect=8)) as client:
        headers={"Authorization":"Bearer "+token}
        v,_=await json_post(client,CREDENTIAL_URL,{"jsonrpc":"2.0","method":"initialize","id":1,"params":{"protocolVersion":PROTO,"capabilities":{},"clientInfo":{"name":"mcp-universal","version":"1"}}},headers)
        init=rpc_result(v,1)
        if init.get("protocolVersion")!=PROTO or init.get("serverInfo",{}).get("name")!=SERVICE_NAMES["credenciais"]:raise ValueError("Metadata service identity")
        await json_post(client,CREDENTIAL_URL,{"jsonrpc":"2.0","method":"notifications/initialized"},headers,expect=202)
        v,_=await json_post(client,CREDENTIAL_URL,{"jsonrpc":"2.0","method":"tools/list","id":2,"params":{}},headers)
        available=exact_catalog(rpc_result(v,2),route,CREDENTIALS,CREDENTIAL_READ)
        if any(token in t.model_dump_json() for t in available.values()):raise ValueError("Private catalog blocked")
        if tool is None:return available
        if tool not in available:raise PermissionError("Metadata tool not available")
        a=dict(args or {});Draft202012Validator(available[tool].inputSchema).validate(a)
        a=atlas_scope_values(a)
        if len(json.dumps(a,ensure_ascii=False).encode())>30000:raise PermissionError("Metadata limit")
        def deny_secret_fields(value):
            if isinstance(value,dict):
                if set(value)&SECRET_FIELDS:raise PermissionError("Credential value not allowed")
                for child in value.values():deny_secret_fields(child)
            elif isinstance(value,list):
                for child in value:deny_secret_fields(child)
        deny_secret_fields(a)
        recheck()
        v,_=await json_post(client,CREDENTIAL_URL,{"jsonrpc":"2.0","method":"tools/call","id":3,"params":{"name":tool,"arguments":a}},headers)
        result=content_result("credenciais",rpc_result(v,3))
        if token in result.model_dump_json():raise ValueError("Private metadata response blocked")
        return result
