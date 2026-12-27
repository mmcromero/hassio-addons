"""Explicit n8n V2 capability classification (no credentials or remote execution here)."""
N8N_LEGACY_METADATA = frozenset((
    "search_workflows",
    "search_projects",
    "list_workflow_tags",
    "search_workflow_executions",
    "search_agents",
    "search_data_tables",
    "search_n8n_skills",
    "search_nodes",
    "get_node_types",
    "get_workflow_best_practices",
    "get_workflow_sdk_reference",
    "get_agent_builder_reference",
    "list_n8n_gateway_services",
))
N8N_EXTRA_READ = frozenset((
    "discover_agent_assets",
    "get_agent",
    "get_agent_session",
    "get_data_table_rows",
    "get_skill",
    "get_workflow_details",
    "get_workflow_execution",
    "get_workflow_history",
    "get_workflow_version",
    "get_workflow_versions_diff",
    "list_agent_sessions",
    "list_agent_versions",
    "list_credentials",
    "prepare_workflow_pin_data",
    "validate_agent",
    "validate_node_config",
    "validate_workflow",
))
N8N_READ = N8N_LEGACY_METADATA | N8N_EXTRA_READ
N8N_EXECUTE = frozenset((
    "call_agent",
    "execute_workflow",
    "explore_node_resources",
    "test_workflow",
    "verify_agent_mcp_server",
))
N8N_MUTATE = frozenset((
    "add_data_table_column",
    "add_data_table_rows",
    "archive_workflow",
    "create_agent",
    "create_data_table",
    "create_skill",
    "create_workflow_from_code",
    "delete_agent",
    "delete_data_table_column",
    "delete_skill",
    "mutate_agent",
    "publish_agent",
    "publish_workflow",
    "rename_data_table",
    "rename_data_table_column",
    "restore_workflow_version",
    "revert_agent",
    "unpublish_agent",
    "unpublish_workflow",
    "update_agent_integration",
    "update_skill",
    "update_workflow",
))
N8N = N8N_READ | N8N_EXECUTE | N8N_MUTATE
assert len(N8N)==57 and not (N8N_READ & N8N_EXECUTE or N8N_READ & N8N_MUTATE or N8N_EXECUTE & N8N_MUTATE)

# Credentials must be referenced by ID/name rather than copied into an agent.
# This is a defence in depth for known secret-shaped fields, not a proof that
# arbitrary free-form user code/data cannot contain an unlabelled secret.
import json
import re

_PRIVATE_FIELDS = frozenset((
    "password","passwd","passphrase","secret","secretvalue","clientsecret",
    "apikey","accesstoken","refreshtoken","authorization","bearertoken","token",
    "privatekey","secretkey","credentialdata","encrypteddata","webhooksecret",
    "cookie","setcookie","xapikey","xauthtoken","proxyauthorization",
    "xauthkey","clientkey","signingkey",
))
_REDACTED = "[REDACTED]"
_REFERENCE = re.compile(r"^=?\{\{\s*\$credentials\.[A-Za-z0-9_.]+\s*\}\}$")
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----")
_BEARER = re.compile(r"(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9_./+\-=]{8,}")
_URL_USERINFO = re.compile(r"(https?://)[^/@\s]+:[^/@\s]+@", re.IGNORECASE)
_INLINE = re.compile(r"""(?i)(\b(?:password|passwd|passphrase|client[_-]?secret|api[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|authorization|webhook[_-]?secret|token)\b\s*[:=]\s*)(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;}&]+)""")

def _text(value):
    value=_PEM.sub(_REDACTED,value)
    value=_BEARER.sub(_REDACTED,value)
    value=_URL_USERINFO.sub(lambda m:m.group(1)+_REDACTED+"@",value)
    return _INLINE.sub(lambda match:match.group(1)+_REDACTED,value)

def redact(value, depth=0):
    if depth>64:
        raise ValueError("n8n result nesting exceeds safe bound")
    if isinstance(value,dict):
        result={}
        # n8n commonly represents HTTP headers/parameters as name/value rows.
        named=value.get("name",value.get("key",None))
        named_private=(isinstance(named,str) and
                       re.sub(r"[^a-z0-9]","",named.casefold()) in _PRIVATE_FIELDS)
        for key,val in value.items():
            normalized=re.sub(r"[^a-z0-9]","",key.casefold())
            if normalized in _PRIVATE_FIELDS or (named_private and normalized=="value"):
                if isinstance(val,str) and _REFERENCE.fullmatch(val):
                    result[key]=val  # n8n reference only, not value
                elif val is None:
                    result[key]=None
                elif isinstance(val,dict) and val.get("type") in ("string","integer","number","boolean") and set(val)<={"type","description","format","title","minLength","maxLength"}:
                    result[key]=redact(val,depth+1)  # input schema, no default/value
                else:
                    result[key]=_REDACTED
            else:
                result[key]=redact(val,depth+1)
        return result
    if isinstance(value,list):
        return [redact(item,depth+1) for item in value]
    if isinstance(value,str):
        return _text(value)
    return value

def _credential_listing(value):
    """Preserve the documented metadata contract, never an arbitrary record."""
    if not isinstance(value,dict):
        raise ValueError("Invalid credential metadata")
    if "data" not in value and "error" not in value:
        raise ValueError("Credential metadata envelope unrecognized")
    result={k:value[k] for k in ("count","error","gatewayCredits") if k in value}
    if "data" in value:
        if not isinstance(value["data"],list):
            raise ValueError("Invalid credential rows")
        result["data"]=[]
        for row in value["data"]:
            if not isinstance(row,dict):
                raise ValueError("Invalid credential row")
            item={k:row[k] for k in ("id","name","type","isGlobal","isManaged","scopes") if k in row}
            if "homeProject" in row:
                home=row["homeProject"]
                if home is not None and not isinstance(home,dict):
                    raise ValueError("Invalid credential project")
                item["homeProject"]=None if home is None else {k:home[k] for k in ("id","name","type") if k in home}
            result["data"].append(item)
    if "gatewayCredits" in result:
        credits=result["gatewayCredits"]
        if not isinstance(credits,dict):
            raise ValueError("Invalid credit metadata")
        result["gatewayCredits"]={k:credits[k] for k in ("credentialTypes","nodes") if k in credits}
    return result

def sanitize_result(tool, payload):
    """Sanitize both JSON content representations; retain native result shape."""
    payload=dict(payload)
    def document(data):
        if tool=="list_credentials":
            data=_credential_listing(data)
        return redact(data)
    if "structuredContent" in payload:
        payload["structuredContent"]=document(payload["structuredContent"])
    if "content" in payload:
        sanitized=[]
        for item in payload["content"]:
            if not isinstance(item,dict) or item.get("type")!="text" or not isinstance(item.get("text"),str):
                # Native n8n tools have textual/structured contracts. Unknown
                # binary/resource shapes need explicit review, not blind relay.
                raise ValueError("Unexpected n8n result content")
            raw=item["text"]
            try:data=json.loads(raw)
            except json.JSONDecodeError:
                if tool=="list_credentials":
                    raise ValueError("Credential metadata is not JSON")
                output=_text(raw)
            else:
                cleaned=document(data)
                output=raw if cleaned==data else json.dumps(cleaned,ensure_ascii=False,separators=(",",":"))
            sanitized.append({"type":"text","text":output})
        payload["content"]=sanitized
    return payload
