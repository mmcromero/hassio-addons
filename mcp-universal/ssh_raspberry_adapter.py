"""Typed Raspberry SSH route, distinct from Forja. No agent-supplied target or secrets."""
import json,re
from pathlib import Path
import httpx
from jsonschema import Draft202012Validator
from mcp import types
from d6_private import protected_bytes
RPI_URL="http://45c28620-ssh-mcp-raspberry.local.hass.io:8791/v1/operation"
RPI_SSH=frozenset(("ssh_connect","ssh_execute","ssh_disconnect","ssh_list_sessions"))
RPI_READ=frozenset(("hostname","id","uname -m"))
RPI_WRITE=frozenset(("ha store reload",))
READ,WRITE,ADMIN="leitura","leitura_escrita","administracao"
def schema(props):return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}
def validate_rpi_route(route):
    if set(route)!={"url","header","credential_file","tools"} or route["url"]!=RPI_URL or route["header"]!="Authorization" or not isinstance(route["credential_file"],str) or not Path(route["credential_file"]).is_absolute() or not set(route["tools"])<=RPI_SSH:
        raise ValueError("Invalid Raspberry private route")
def catalog(route,mode):
    if mode not in (READ,WRITE,ADMIN):raise PermissionError("Raspberry mode denied")
    cmd={"type":"string","minLength":1,"maxLength":48000}
    if mode!=ADMIN:cmd["enum"]=sorted(RPI_READ | (RPI_WRITE if mode==WRITE else set()))
    sid={"type":"string","minLength":1,"maxLength":128}
    spec={
      "ssh_connect":(schema({}),"Conecta ao Raspberry/Home Assistant fixo, sem destino ou credenciais fornecidos pelo agente."),
      "ssh_execute":(schema({"session_id":sid,"command":cmd}),"Executa no Raspberry/Home Assistant. Administração exige modo e lease independente habilitada pelo proprietário, com pedido específico. Não exibir credenciais; não repetir resultado incerto."),
      "ssh_disconnect":(schema({"session_id":sid}),"Fecha somente sua própria sessão lógica Raspberry."),
      "ssh_list_sessions":(schema({}),"Lista somente a própria sessão lógica Raspberry.")
    }
    return {n:types.Tool(name=n,description=spec[n][1],inputSchema=spec[n][0],
        annotations=types.ToolAnnotations(readOnlyHint=n in ("ssh_list_sessions",) or n=="ssh_execute" and mode==READ,destructiveHint=n=="ssh_execute" and mode!=READ)) for n in route["tools"]}
def output(data,err=False):
    return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data,ensure_ascii=False))],structuredContent=data,isError=err)
async def raspberry_request(actor,route,mode,tool,args,recheck):
    tools=catalog(route,mode)
    if tool is None:return tools
    if tool not in tools:raise PermissionError("Raspberry tool denied")
    a=dict(args or {});Draft202012Validator(tools[tool].inputSchema).validate(a)
    if tool=="ssh_execute" and (len(a["command"].encode())>48000 or "\x00" in a["command"]):raise PermissionError("Invalid Raspberry command")
    secret=protected_bytes(route["credential_file"],200).decode("ascii").rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",secret):raise ValueError("Invalid Raspberry credential")
    recheck()
    try:
        async with httpx.AsyncClient(headers={"Authorization":"Bearer "+secret},trust_env=False,follow_redirects=False,timeout=httpx.Timeout(950 if mode==ADMIN and tool=="ssh_execute" else 100,connect=8)) as client:
            async with client.stream("POST",route["url"],json={"actor":actor,"mode":mode,"tool":tool,"arguments":a}) as r:
                blob=bytearray()
                async for chunk in r.aiter_bytes():
                    blob.extend(chunk)
                    if len(blob)>2*1024*1024:raise ValueError("Raspberry response limit")
                if secret.encode() in blob:raise ValueError("Blocked private response")
                j=json.loads(blob)
                if r.status_code==200 and j.get("ok") is True and isinstance(j.get("result"),dict):return output(j["result"])
                error=j.get("error")
                return output({"error":error if isinstance(error,str) and re.fullmatch("[a-z0-9_]{1,60}",error) else "origin_rejected"},True)
    except (httpx.HTTPError,TimeoutError,ValueError):
        return output({"error":"resultado_incerto" if tool=="ssh_execute" else "origem_indisponivel"},True)
