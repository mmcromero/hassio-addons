"""Prova dirigida: OpenBao real isolado, adaptador n8n simulado, grant DEV.97."""
import json
import time
import tempfile
import hashlib
import hmac
from pathlib import Path
from runtime import Client,configure,tls,start,stop,init,unseal,require
from provision import Request,issue,retrieve,path_for,kanban_grant,destroy_after_destination_revoked,N8nAdapter,digest

def qualify(root):
    with tempfile.TemporaryDirectory(prefix="provision-test5-",dir=root) as w:
        p=Path(w);cert=p/"tls";tls(cert)
        client=Client(18500,cert);proc=start(configure(p/"source",cert,18500),client)
        try:
            admin,shares=init(client);unseal(client,shares)
            client.put("sys/mounts/provision",admin,{"type":"kv","options":{"version":"2"}})
            client.put("provision/config",admin,{"cas_required":True,"max_versions":1})
            client.put("sys/policies/acl/qa-issuer",admin,{"policy":'path "provision/metadata/services/portal-kanban-mcp/+" { capabilities = ["create","update"] }\npath "provision/data/services/portal-kanban-mcp/+" { capabilities = ["create","update"] }'})
            def access(name):
                return client.put("auth/token/create",admin,{"policies":[name],"no_default_policy":True,"ttl":"120s","explicit_max_ttl":"120s"})["auth"]["client_token"]
            issuer=access("qa-issuer")
            meta=issue(client,issuer,Request("portal-kanban-mcp","n8n","portal-governanca",120))
            path=path_for(meta["service"],meta["lease_id"])
            client.request("provision/data/"+path,issuer,expected=(403,))
            client.request("provision/data/"+path,expected=(403,))
            client.put("sys/policies/acl/qa-consumer",admin,{"policy":f'path "provision/data/{path}" {{ capabilities = ["read"] }}'})
            client.put("sys/policies/acl/qa-revoker",admin,{"policy":f'path "provision/destroy/{path}" {{ capabilities = ["update"] }}'})
            consumer=access("qa-consumer");revoker=access("qa-revoker")
            token=retrieve(client,consumer,meta,"n8n")
            require(len(token)==64 and digest(token)==meta["token_hash"],"BEARER_FORMAT_HASH")
            require("token" not in meta,"METADATA_ONLY")
            client.request("provision/data/services/other-service/"+meta["lease_id"],consumer,expected=(403,))
            client.put("provision/data/"+path,consumer,{"data":{"value":"denied"},"options":{"cas":1}},expected=(403,))
            client.put("provision/data/"+path,issuer,{"data":{"value":"duplicate"},"options":{"cas":0}},expected=(400,))
            for wrong,clock in (("other",time.time),("n8n",lambda:meta["expires_at"]/1000+1)):
                try:retrieve(client,consumer,meta,wrong,clock)
                except ValueError:pass
                else:raise ValueError("CONSUMER_OR_EXPIRY")
            scope={"actor":"homologacao-17","projectId":"poc-kanban-mcp-001","repository":"mmcromero/poc-kanban-mcp-001","repositoryId":"R_kgDOWD-y9Q","operations":["discover","get_board","get_card","verify"]}
            grant=kanban_grant(meta,scope)["grants"][0]
            require(set(grant)==set(scope)|{"tokenHash","expiresAt"} and token not in json.dumps(grant),"GRANT_ONLY_HASH")
            # Emula somente validação do destino; não chama Portal/n8n/GitHub.
            def allowed(value,now):
                return grant is not None and grant["expiresAt"]>now and hmac.compare_digest(digest(value),grant["tokenHash"])
            require(allowed(token,int(time.time()*1000)) and not allowed("0"*64,int(time.time()*1000)) and not allowed(token,meta["expires_at"]),"GRANT_DENIAL")
            # Testa formato de request n8n sem rede, sem persistir token.
            class Mock(N8nAdapter):
                def __init__(self):self.created=False
                def _request(self,path,method="GET",body=None):
                    if path=="credentials/schema/httpHeaderAuth":return {"properties":{"name":{},"value":{}}}
                    require(path=="credentials" and method=="POST" and body["type"]=="httpHeaderAuth" and body["data"]=={"name":"Authorization","value":"Bearer "+token},"N8N_PAYLOAD")
                    self.created=True
                    return {"id":"synthetic-test-id"}
            adapter=Mock();receipt=adapter.create(meta,token)
            require(adapter.created and token not in json.dumps(receipt),"N8N_RECEIPT")
            # Revocation cannot proceed until destination denial is confirmed.
            try:destroy_after_destination_revoked(client,revoker,meta,False)
            except ValueError:pass
            else:raise ValueError("PREMATURE_DESTROY")
            grant=None
            require(not allowed(token,int(time.time()*1000)),"DESTINATION_REVOKED")
            destroy_after_destination_revoked(client,revoker,meta,True)
            client.request("provision/data/"+path,consumer,expected=(404,))
            log=(p/"audit.jsonl").read_text()
            require(token not in log and admin not in log and consumer not in log and issuer not in log and revoker not in log,"PROVISION_AUDIT_SECRET")
            for t in (issuer,consumer,revoker):client.put("auth/token/revoke",admin,{"token":t})
            client.put("auth/token/revoke-self",admin,{})
        finally:stop(proc)
    print("OPENBAO_TEST5 PROVISION_KV_ACL_EXPIRY_CAS_REVOKE_AUDIT=PASS N8N_ADAPTER=SIMULATED PORTAL_GRANT=SIMULATED",flush=True)
