"""Typed Cloudflare publisher adapter. All transport and approval decisions are local."""
import ipaddress,json,re
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
import httpx
from jsonschema import Draft202012Validator
from mcp import types
from d6_private import protected_bytes
CF_READ=frozenset(("cloudflare_targets","cloudflare_plan","cloudflare_status","cloudflare_reconcile"))
CF_WRITE=frozenset(("cloudflare_execute","cloudflare_rollback"))
CLOUDFLARE=CF_READ|CF_WRITE
PIN={"type":"string","pattern":"^[a-f0-9]{64}$"}
def schema(props):return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}
SPEC={
"cloudflare_targets":(schema({}),"Destinos Cloudflare provisionados."),
"cloudflare_plan":(schema({"target":{"type":"string","pattern":"^[a-z0-9][a-z0-9_-]{0,63}$"},"job_id":{"type":"string","pattern":"^[a-f0-9]{32}$"},"artifact_id":{"const":"build"},"commit":{"type":"string","pattern":"^[a-f0-9]{40}$"},"sha256":PIN}),"Planeja publicação code-only de artefato atestado pela Forja. Não publica."),
"cloudflare_status":(schema({"plan_id":PIN}),"Recibo persistente do plano/publicação. Sem credenciais."),
"cloudflare_reconcile":(schema({"plan_id":PIN}),"Consulta versão ativa real e health sem repetir uma escrita incerta."),
"cloudflare_execute":(schema({"plan_id":PIN,"confirmed":{"const":True}}),"Publica o plano exato aprovado no painel por Marco. Não repetir uma escrita incerta; consulte recibo."),
"cloudflare_rollback":(schema({"plan_id":PIN,"confirmed":{"const":True}}),"Rollback do plano exato aprovado por Marco; somente se a versão dele ainda estiver ativa. Não reverte dados.")
}
TAILNET_IPV4=ipaddress.ip_network("100.64.0.0/10")
def validate_cloudflare_route(route):
    u=urlsplit(route["url"])
    if set(route) not in ({"url","header","credential_file","tools"},{"url","header","credential_file","tools","address"}) or u.scheme!="https" or not u.hostname or not u.hostname.endswith(".ts.net") or u.username or u.password or u.query or u.fragment or u.path!="/v1/operation" or route["header"]!="Authorization" or not Path(route["credential_file"]).is_absolute():
        raise ValueError("Invalid Cloudflare publisher private route")
    if "address" in route:
        raw=route["address"]
        try:
            if not isinstance(raw,str):raise ValueError
            ip=ipaddress.IPv4Address(raw)
            if str(ip)!=raw or ip not in TAILNET_IPV4:raise ValueError
        except (ValueError,TypeError):
            raise ValueError("Invalid Cloudflare Tailnet address") from None
        if not u.port:raise ValueError("Pinned Cloudflare route requires an explicit TLS port")

def private_endpoint(route):
    # Connect only to the configured Tailnet IP while TLS verifies the original
    # certificate hostname and the HTTP Host remains canonical. Never change
    # global DNS or follow a proxy/redirect; no address from MCP tool input.
    validate_cloudflare_route(route)
    if "address" not in route:return route["url"],{},{}
    u=urlsplit(route["url"])
    return urlunsplit((u.scheme,route["address"]+":"+str(u.port),u.path,"","")),{"Host":u.netloc},{"sni_hostname":u.hostname}
def catalog(route):
    return {n:types.Tool(name=n,description=SPEC[n][1],inputSchema=SPEC[n][0],annotations=types.ToolAnnotations(readOnlyHint=n in CF_READ,destructiveHint=n in CF_WRITE)) for n in route["tools"] if n in CLOUDFLARE}
def output(data,err=False):
    return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data,ensure_ascii=False))],structuredContent=data,isError=err)
async def cloudflare_request(agent,route,tool,args,recheck,approve):
    if tool is None:return catalog(route)
    if tool not in catalog(route):raise PermissionError("Cloudflare tool denied")
    a=dict(args or {});Draft202012Validator(SPEC[tool][0]).validate(a)
    if tool in CF_WRITE and not approve(tool,a["plan_id"]):raise PermissionError("Cloudflare exact owner grant required")
    secret=protected_bytes(route["credential_file"],200).decode("ascii").rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",secret):raise ValueError("Invalid private credential")
    recheck()
    if tool in CF_WRITE and not approve(tool,a["plan_id"]):raise PermissionError("Cloudflare grant changed")
    try:
        async with httpx.AsyncClient(headers={"Authorization":"Bearer "+secret},trust_env=False,follow_redirects=False,timeout=httpx.Timeout(900 if tool in CF_WRITE else 120,connect=8)) as client:
            endpoint,host,extensions=private_endpoint(route)
            async with client.stream("POST",endpoint,headers=host,extensions=extensions,json={"actor":agent,"tool":tool,"arguments":a}) as r:
                blob=bytearray()
                async for chunk in r.aiter_bytes():
                    blob.extend(chunk)
                    if len(blob)>65536:raise ValueError("Response limit")
                if secret.encode() in blob:raise ValueError("Blocked private response")
                j=json.loads(blob)
                if r.status_code==200 and j.get("ok") is True and isinstance(j.get("result"),dict):return output(j["result"])
                error=j.get("error")
                return output({"error":error if isinstance(error,str) and re.fullmatch(r"[a-z0-9_]{1,80}",error) else "origin_rejected"},True)
    except (httpx.HTTPError,TimeoutError):
        return output({"error":"resultado_incerto" if tool in CF_WRITE else "origem_indisponivel"},True)
