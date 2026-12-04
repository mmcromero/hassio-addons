"""Provisionamento de bearer descartável no OpenBao KV v2.
Não é servidor HTTP. Não imprime, retorna em recibos ou recebe token bruto de tool/chat.
Uso de homologação; adaptadores de destino devem confirmar instalação/revogação.
"""
import hashlib
import json
import re
import secrets
import ssl
import time
import urllib.parse
import urllib.request
import urllib.error
from dataclasses import dataclass
from runtime import NoRedirect

NAME=re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
HEX=re.compile(r"[a-f0-9]{64}\Z")
MOUNT="provision"
MAX_TTL=900

def check(condition):
    if not condition:raise ValueError("PROVISION_CONTRACT")

def digest(token):
    check(isinstance(token,str) and HEX.fullmatch(token))
    return hashlib.sha256(token.encode("ascii")).hexdigest()

@dataclass(frozen=True)
class Request:
    service:str
    consumer:str
    audience:str
    ttl:int
    def validate(self):
        check(all(isinstance(v,str) and NAME.fullmatch(v) for v in (self.service,self.consumer,self.audience)))
        check(type(self.ttl) is int and 60<=self.ttl<=MAX_TTL)

def path_for(service,lease):
    check(isinstance(service,str) and NAME.fullmatch(service))
    check(isinstance(lease,str) and re.fullmatch(r"[a-f0-9]{32}",lease))
    return f"services/{service}/{lease}"

def prepare_issue(request, clock=time.time, *, contract_hash=None):
    request.validate()
    lease = secrets.token_hex(16)
    token = secrets.token_hex(32)
    now = int(clock() * 1000)
    meta = {"lease_id": lease, "service": request.service, "consumer": request.consumer,
            "audience": request.audience, "issued_at": now, "expires_at": now + request.ttl * 1000,
            "token_hash": digest(token), "state": "issued"}
    if contract_hash is not None:
        check(HEX.fullmatch(contract_hash))
        meta["contract_hash"] = contract_hash
    return meta, token


def store_issue(client, identity, meta, token):
    path = path_for(meta["service"], meta["lease_id"])
    check(digest(token) == meta["token_hash"])
    ttl = (meta["expires_at"] - meta["issued_at"]) // 1000
    client.put(f"{MOUNT}/metadata/{path}", identity,
               {"cas_required": True, "max_versions": 1, "delete_version_after": f"{ttl}s"})
    client.put(f"{MOUNT}/data/{path}", identity, {"options": {"cas": 0}, "data": dict(meta, token=token)})


def issue(client, identity, request, clock=time.time):
    meta, token = prepare_issue(request, clock)
    store_issue(client, identity, meta, token)
    return meta


def retrieve(client,identity,meta,consumer,clock=time.time):
    path=path_for(meta["service"],meta["lease_id"])
    data=client.request(f"{MOUNT}/data/{path}",identity)["data"]["data"]
    check(data["consumer"]==consumer and data["state"]=="issued")
    check(data["expires_at"]>int(clock()*1000))
    check(all(data.get(k) == value for k, value in meta.items()))
    check(digest(data["token"])==meta["token_hash"])
    return data["token"]  # runtime consumer only, never serialized into a receipt

def destroy_after_destination_revoked(client,identity,meta,confirmed):
    # Do not imply revocation when only KV is deleted. Caller must prove destination denial first.
    check(confirmed is True)
    path=path_for(meta["service"],meta["lease_id"])
    client.put(f"{MOUNT}/destroy/{path}",identity,{"versions":[1]})
    return {"lease_id":meta["lease_id"],"state":"destroyed","destination_revocation_confirmed":True}

def kanban_grant(meta,scope,*,audience="portal-governanca"):
    # Legacy callers remain pinned to the original audience; multi-target callers
    # must pass the audience already bound into their registered contract.
    check(meta["service"]=="portal-kanban-mcp" and meta["consumer"] in ("n8n","portal-direct") and meta["audience"]==audience and isinstance(audience,str) and NAME.fullmatch(audience))
    required={"actor","projectId","repository","repositoryId","operations"}
    check(set(scope)==required)
    check(all(isinstance(scope[k],str) and len(scope[k])<=200 for k in required-{"operations"}))
    check(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}",scope["actor"]) and re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*",scope["projectId"]))
    check(re.fullmatch(r"mmcromero/[A-Za-z0-9_.-]+",scope["repository"]) and re.fullmatch(r"[A-Za-z0-9_+=-]{1,200}",scope["repositoryId"]))
    allowed={"discover","get_board","get_card","verify","ensure_board","add_issue","create_draft","edit_draft","move","reorder","configure_columns"}
    ops=scope["operations"]
    check(isinstance(ops,list) and ops and len(set(ops))==len(ops) and set(ops)<=allowed)
    check(HEX.fullmatch(meta["token_hash"]) and type(meta["expires_at"]) is int)
    return {"version":1,"grants":[dict(scope,tokenHash=meta["token_hash"],expiresAt=meta["expires_at"])]}

class N8nAdapter:
    """API n8n oficial. Não recebe segredo em argv/config. Credencial de gestão
    é fornecida em runtime por identidade autorizada, não armazenada neste módulo."""
    def __init__(self,base,ca,api_key):
        u=urllib.parse.urlsplit(base)
        check(u.scheme=="https" and u.hostname and not u.username and not u.password and not u.query and not u.fragment)
        check(bool(api_key))
        self.base=base.rstrip("/")+"/api/v1/"
        self.key=api_key
        self.http=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca)))
    def _request(self,path,method="GET",body=None):
        req=urllib.request.Request(self.base+path,data=json.dumps(body).encode() if body is not None else None,headers={"X-N8N-API-KEY":self.key,"Content-Type":"application/json"},method=method)
        try:
            with self.http.open(req,timeout=15) as resp:
                check(resp.status in (200,201,204))
                raw=resp.read(262145);check(len(raw)<=262144)
                return json.loads(raw) if raw else {}
        except Exception:
            # Timeout can be ambiguous: reconcile using metadata, never auto-repeat create.
            raise RuntimeError("N8N_ADAPTER_REQUEST_FAILED_RECONCILE") from None
    def create(self,meta,token):
        check(digest(token)==meta["token_hash"] and meta["expires_at"]>int(time.time()*1000))
        schema=self._request("credentials/schema/httpHeaderAuth")
        properties=schema.get("properties",{})
        check("name" in properties and "value" in properties)
        name="OpenBao homologacao "+meta["service"]+" "+meta["lease_id"]
        result=self._request("credentials","POST",{"name":name,"type":"httpHeaderAuth","data":{"name":"Authorization","value":"Bearer "+token}})
        cid=result.get("id")
        check(isinstance(cid,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}",cid))
        return {"lease_id":meta["lease_id"],"credential_id":cid,"name":name,"state":"consumer_created"}
