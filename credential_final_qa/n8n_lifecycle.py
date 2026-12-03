"""N8n 2.47.3 credential lifecycle. Only an authenticated operator can enroll.
No plaintext key in configuration, argv, workflow data or logs.
"""
import getpass
import http.client
import json
import re
import socket
import ssl
import time
import warnings
from urllib.parse import urlsplit
from provision import check, digest

class APIError(Exception):
    def __init__(self, status):
        self.status=status
        super().__init__("N8N_HTTP_"+str(status))

class SecureN8n:
    def __init__(self, origin, api_key, connect_host=None, ca=None):
        parsed=urlsplit(origin)
        check(parsed.scheme=="https" and parsed.hostname and parsed.path in ("","/") and not parsed.query and not parsed.fragment and not parsed.username and not parsed.password)
        check(isinstance(api_key,str) and 0<len(api_key)<=4096 and all(32<ord(c)<127 for c in api_key))
        self.host=parsed.hostname
        self.port=parsed.port or 443
        self.connect_host=connect_host or self.host
        check(re.fullmatch(r"[a-zA-Z0-9.-]{1,253}",self.connect_host))
        self.context=ssl.create_default_context(cafile=ca)
        self.context.minimum_version=ssl.TLSVersion.TLSv1_2
        self.api_key=api_key
    def _request(self,path,method="GET",data=None,idempotency=None):
        check(path=="credentials/schema/httpHeaderAuth" or path=="credentials" or re.fullmatch(r"credentials/[a-zA-Z0-9_-]{1,16}",path))
        check(method in ("GET","POST","DELETE"))
        # TLS name verification is independent of internal Docker DNS.
        # No proxy, no redirects, no fallback to HTTP.
        conn=http.client.HTTPSConnection(self.host,self.port,timeout=15,context=self.context)
        conn._create_connection=lambda address,timeout,source_address:socket.create_connection((self.connect_host,self.port),timeout,source_address)
        headers={"X-N8N-API-KEY":self.api_key,"Accept":"application/json"}
        if data is not None:headers["Content-Type"]="application/json"
        if idempotency is not None:headers["Idempotency-Key"]=idempotency
        try:
            conn.request(method,"/api/v1/"+path,body=json.dumps(data).encode() if data is not None else None,headers=headers)
            resp=conn.getresponse()
            if resp.status not in (200,201,204):
                raise APIError(resp.status)
            raw=resp.read(262145);check(len(raw)<=262144)
            return json.loads(raw) if raw else {}
        except APIError:raise
        except Exception:
            raise RuntimeError("N8N_TRANSPORT_UNKNOWN_RECONCILE") from None
        finally:conn.close()
    def preflight(self):
        schema=self._request("credentials/schema/httpHeaderAuth")
        check({"name","value"}<=set(schema.get("properties",{})))
        return {"tls_verified":True,"schema_verified":True,"type":"httpHeaderAuth"}
    @staticmethod
    def identity(meta):
        check(re.fullmatch(r"[a-f0-9]{32}",meta["lease_id"]))
        check(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}",meta["service"]))
        # 64-bit deterministic ID, collision checked before mutation; exact name binds all 128 bits.
        return {"id":meta["lease_id"][:16],"name":"OpenBao homologacao "+meta["service"]+" "+meta["lease_id"],"type":"httpHeaderAuth"}
    def get(self,cid):
        try:return self._request("credentials/"+cid)
        except APIError as e:
            if e.status==404:return None
            raise
    @staticmethod
    def matches(value,identity):
        return isinstance(value,dict) and all(value.get(k)==v for k,v in identity.items()) and value.get("isManaged") is False and value.get("isGlobal") is False
    def provision(self,meta,token,project_id=None):
        identity=self.identity(meta)
        check(digest(token)==meta["token_hash"] and meta["expires_at"]>int(time.time()*1000))
        self.preflight()
        # A preexisting ID is never treated as proof of delivery. Even a matching
        # record cannot prove the secret content. Operator must reconcile separately.
        check(self.get(identity["id"]) is None)
        body=dict(identity,data={"name":"Authorization","value":"Bearer "+token})
        if project_id is not None:
            check(re.fullmatch(r"[a-zA-Z0-9_-]{1,100}",project_id))
            body["projectId"]=project_id
        result=self._request("credentials","POST",body,idempotency=meta["lease_id"])
        check(self.matches(result,identity))
        check(self.matches(self.get(identity["id"]),identity))
        return {"lease_id":meta["lease_id"],"credential_id":identity["id"],"name":identity["name"],"type":identity["type"],"state":"consumer_created_verified"}
    def reconcile(self, meta, prove_use):
        """Accept an uncertain creation only after a trusted consumer proof."""
        check(meta["expires_at"] > int(time.time() * 1000))
        return self.prove_ownership(meta, prove_use)

    def prove_ownership(self, meta, prove_use):
        """Ownership evidence for cleanup also applies to expired leases."""
        identity = self.identity(meta)
        check(self.matches(self.get(identity["id"]), identity))
        check(prove_use(meta, identity["id"]) is True)
        check(self.matches(self.get(identity["id"]), identity))
        return {"lease_id": meta["lease_id"], "credential_id": identity["id"],
                "name": identity["name"], "type": identity["type"],
                "state": "consumer_created_verified"}

    def revoke(self,meta,receipt,destination_denied):
        check(destination_denied is True)
        identity=self.identity(meta)
        check(receipt["lease_id"]==meta["lease_id"] and receipt["credential_id"]==identity["id"] and receipt["name"]==identity["name"] and receipt["type"]==identity["type"] and receipt["state"]=="consumer_created_verified")
        current=self.get(identity["id"])
        if current is None:
            return {"credential_id":identity["id"],"state":"consumer_absent"}
        check(self.matches(current,identity))
        deleted=self._request("credentials/"+identity["id"],"DELETE")
        check(self.matches(deleted,identity))
        check(self.get(identity["id"]) is None)
        return {"credential_id":identity["id"],"state":"consumer_deleted_verified"}

def operator_session(action, origin, connect_host=None, ca=None):
    """Run one operation in a local session authenticated by the operating system."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            key = getpass.getpass("Chave API n8n dedicada (entrada oculta): ")
        except (getpass.GetPassWarning, EOFError, OSError):
            raise RuntimeError("N8N_PROTECTED_TERMINAL_REQUIRED") from None
    client = SecureN8n(origin, key, connect_host, ca)
    del key
    try:
        return action(client)
    finally:
        client.api_key = None


def operator_preflight(origin, connect_host=None, ca=None):
    return operator_session(SecureN8n.preflight, origin, connect_host, ca)
