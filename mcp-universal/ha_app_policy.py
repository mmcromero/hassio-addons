"""Owner-mode dynamic HA app lifecycle: same capability for every agent.

Installed/store inventory, not a hardcoded list of project slugs, is the
source of truth. Access infrastructure and uninstall require owner grants.
"""
from __future__ import annotations
import json,re
from datetime import timedelta
from jsonschema import Draft202012Validator
from mcp import types
from atlas_policy import atlas_scope_values

SLUG=re.compile(r"^[a-z0-9_][a-z0-9_-]{0,127}$")
ACTIONS=frozenset(("check_updates","install","start","stop","restart","update","rebuild","uninstall","configure"))
# These names are roots of access/authentication, not a list of installed apps.
# An exact owner grant can authorize their lifecycle; the native HA backend
# itself may reject self-update. No agent has autonomous self-elevation.
ACCESS_ROOTS=frozenset(("mcp_universal","ha_mcp","ssh_mcp","ssh_mcp_raspberry","tailscale","nginx_proxy","memoria_compartilhada","central_credenciais","central_de_credenciais","openbao","ssh","ha_mcp_webhook_proxy","duckdns","obsidian_syncserver_ssl","umdoislab_atlas_tunnel","editorial_mcp_universal","kanban_chatgpt_gateway"))
CONFIG_FIELDS=frozenset(("options","boot","watchdog","auto_update"))
SAFE_FIELDS=frozenset(("slug","name","version","version_latest","version_installed","update_available","available","state","system_managed","boot","watchdog","auto_update","repository"))
SCHEMA={"type":"object","properties":{"slug":{"type":"string","pattern":SLUG.pattern},
 "action":{"type":"string","enum":sorted(ACTIONS)},"confirmed":{"type":"boolean","const":True},
 "options":{"type":"object","maxProperties":100,"description":"Only changed non-secret options. Native merge is one level deep; supply the complete deeper maps. Do not echo masked or secret fields."},"boot":{"type":"string","enum":["auto","manual"]},
 "watchdog":{"type":"boolean"},"auto_update":{"type":"boolean"}},
 "required":["slug","action"],"additionalProperties":False}

def protected(slug):return any(slug==name or slug.endswith("_"+name) for name in ACCESS_ROOTS)
def grant_valid(value):
    if not isinstance(value,str):return False
    slug,sep,action=value.rpartition(":")
    return bool(sep and SLUG.fullmatch(slug) and action in ACTIONS)
def reject_masked_options(value):
    if isinstance(value,str):
        if re.fullmatch(r"(?:\*{3,}|•{3,}|<redacted>|\[redacted\]|<masked>|\[masked\]|\[hidden\])",value.strip(),re.IGNORECASE):
            raise PermissionError("Do not submit masked option placeholders; preserve the existing credential")
    elif isinstance(value,dict):
        for item in value.values():reject_masked_options(item)
    elif isinstance(value,list):
        for item in value:reject_masked_options(item)

def option_subset_equal(expected,actual):
    # Check only caller-submitted, already sanitized values; never return
    # anything from actual options. Strict JSON types prevent e.g. 1 == True.
    if isinstance(expected,dict):
        return isinstance(actual,dict) and all(k in actual and option_subset_equal(v,actual[k]) for k,v in expected.items())
    if isinstance(expected,list):
        return isinstance(actual,list) and len(expected)==len(actual) and all(option_subset_equal(a,b) for a,b in zip(expected,actual))
    return type(expected) is type(actual) and expected==actual
def app_args(arguments,grants):
    Draft202012Validator(SCHEMA).validate(arguments)
    slug,action=arguments["slug"],arguments["action"]
    if action!="check_updates" and (protected(slug) or action=="uninstall"):
        if slug+":"+action not in grants or arguments.get("confirmed") is not True:
            raise PermissionError("Proprietário deve conceder operação exata de infraestrutura ou remoção")
    if action=="configure":
        if not set(arguments)&CONFIG_FIELDS or arguments.get("confirmed") is not True:
            raise PermissionError("Configuração exige confirmação específica do proprietário")
        a=dict(arguments)
        if "options" in a:
            # No plaintext password, token, key or secret through agent prompts.
            a["options"]=atlas_scope_values(a["options"])
            reject_masked_options(a["options"])
            if len(json.dumps(a["options"],ensure_ascii=False).encode())>65536:raise PermissionError("App options too large")
        return a
    if set(arguments)&CONFIG_FIELDS:raise PermissionError("Use configure para opções")
    return dict(arguments)
def response(**data):
    return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(data,ensure_ascii=False))],structuredContent=data)
def failure(message):
    return types.CallToolResult(content=[types.TextContent(type="text",text=message)],isError=True)
def decode(r, *, config_fields=None):
    if r is None or r.isError:return None
    data=r.structuredContent
    if not isinstance(data,dict):
        try:data=json.loads(r.content[0].text)
        except (ValueError,TypeError,AttributeError,IndexError):return None
    if not isinstance(data,dict):return None
    if data.get("success") is True:return data
    # Native HA-MCP configuration writes acknowledge a saved submission
    # with this receipt, rather than success:true. It is not proof that the
    # app has restarted or applied the options. Accept only the exact fields
    # sent, and never accept this receipt for any other lifecycle operation.
    fields=data.get("submitted_fields")
    if (config_fields and data.get("status")=="pending_restart" and
            data.get("success") is None and isinstance(fields,list) and
            all(isinstance(f,str) for f in fields) and
            len(fields)==len(config_fields) and set(fields)==config_fields):
        return {"status":"pending_restart"}
    return None
def project(row):
    return {k:v for k,v in row.items() if k in SAFE_FIELDS and (v is None or type(v) in (int,bool) or isinstance(v,str) and len(v)<=200)}
async def execute(client,available,args,key,recheck):
    slug,action=args["slug"],args["action"]
    async def invoke(name,arguments):
        if name not in available:return None
        try:
            Draft202012Validator(available[name].inputSchema).validate(arguments)
            duration=330 if arguments.get("action")=="check_updates" else 1830 if arguments.get("action") in ("install","update","rebuild") else 90
            raw=await client.call_tool(name,arguments,read_timeout_seconds=timedelta(seconds=duration))
            if key and key in raw.model_dump_json():return None
            fields=(set(arguments)&CONFIG_FIELDS if name=="ha_manage_app" and action=="configure" else None)
            return decode(raw,config_fields=fields)
        except Exception:return None
    async def inventory(source):
        raw=await invoke("ha_get_app",{"source":source})
        rows=raw.get("addons") if raw else None
        if not isinstance(rows,list) or len(rows)>5000:return None,False
        matching=[r for r in rows if isinstance(r,dict) and r.get("slug")==slug]
        if len(matching)>1:return None,False
        return matching[0] if matching else None,True
    if action=="check_updates":
        recheck()
        if await invoke("ha_manage_app",{"action":"check_updates"}) is None:return failure("Catálogo sem confirmação; não repita automaticamente.")
        entry,ok=await inventory("available")
        return response(success=True,status="checked" if ok else "refresh_accepted",request_accepted=True,addon=project(entry) if entry else None,verification_required=not ok)
    installed,ok=await inventory("installed")
    if not ok:return failure("Inventário de apps instalado indisponível; nenhuma ação foi solicitada.")
    if action=="install":
        if installed:return response(success=True,status="already_installed",addon=project(installed),request_accepted=False)
        offered,ok=await inventory("available")
        if not ok or not offered or offered.get("available") is not True:return failure("App não disponível no catálogo; atualize catálogo e confira o slug.")
        if offered.get("system_managed") is True:return failure("App gerenciado pelo sistema; instalação direta não permitida pelo Supervisor.")
    else:
        if installed is None:return failure("App não instalado; nenhuma ação foi solicitada.")
        if installed.get("system_managed") is True:return failure("App gerenciado pelo sistema; use operação nativa do Supervisor.")
        if action=="update" and installed.get("update_available") is False:
            return response(success=True,status="no_update_available",addon=project(installed),request_accepted=False)
    native={"slug":slug}
    if action=="configure":native.update({k:args[k] for k in CONFIG_FIELDS if k in args})
    else:native["action"]=action
    recheck()
    raw=await invoke("ha_manage_app",native)
    if raw is None:return failure("Ação sem confirmação; consulte inventário e logs antes de decidir, sem repetir automaticamente.")
    updated,ok=await inventory("installed")
    if action=="uninstall":verified=ok and updated is None
    elif action=="install":verified=ok and updated is not None
    elif action=="start":verified=ok and updated is not None and updated.get("state")=="started"
    elif action=="stop":verified=ok and updated is not None and updated.get("state")=="stopped"
    elif action=="update":verified=ok and updated is not None and updated.get("version")==installed.get("version_latest")
    elif action=="configure":
        # A saved option is not proof of application inside a running app.
        # Ask native HA for the exact app and compare only submitted nonsecret
        # values in process. No options (including masks) ever leave the gateway.
        recheck()
        detail=await invoke("ha_get_app",{"slug":slug})
        row=detail.get("addon") if detail else None
        requested={k:v for k,v in native.items() if k!="slug"}
        saved=(option_subset_equal(requested,row) if isinstance(row,dict) and row.get("slug")==slug
               and set(requested)<=set(row) else None)
        pending=raw.get("status")=="pending_restart" or "options" in native
        verified=saved is True and not pending
        status="pending_restart" if pending else ("verified" if verified else "request_accepted")
        return response(success=True,status=status,request_accepted=True,configuration_saved=saved,
                        verification_required=not verified,addon=project(updated) if updated else None,action=action)
    else:verified=False # restart/rebuild need native Supervisor logs
    return response(success=True,status="verified" if verified else "request_accepted",request_accepted=True,
                    verification_required=not verified,addon=project(updated) if updated else None,action=action)
