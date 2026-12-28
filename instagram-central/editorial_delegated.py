"""Private mTLS entry point, reusing the existing multi-account import API."""
import re
from pathlib import Path
import editorial_multi_api
from editorial_connections import BUSINESS
from delegated_tls import ACTORS,CENTRAL_HOST,CENTRAL_PORT,PrivateServer,PrivateHandler,read_config,server_context,start

def policy(config):
    if set(config)!={"client_sha256","common_accounts","mapped_connections"}:
        raise ValueError("invalid delegation configuration")
    accounts=config["common_accounts"];mapping=config["mapped_connections"]
    if (type(accounts) is not list or len(accounts)>100 or len(set(accounts))!=len(accounts)
            or any(type(a) is not str or not BUSINESS.fullmatch(a) for a in accounts)
            or type(mapping) is not dict or not set(mapping)<=ACTORS
            or any(type(v) is not str or not re.fullmatch(r"[a-f0-9]{32}",v) for v in mapping.values())
            or len(set(mapping.values()))!=len(mapping)):
        raise ValueError("invalid actor resource policy")
    return frozenset(accounts),dict(mapping)

def handler_for(connections,settings,store_for,accounts,mapping):
    class DelegatedHandler(PrivateHandler):
        def do_POST(self):
            actor=self.actor()
            if actor is None or not self.transport_https():
                return self.respond(403,{"error":"unauthorized"})
            grants=connections()
            auth=lambda:grants.authorize_delegated(actor,accounts,mapping)
            if not editorial_multi_api.handle(self,grants,settings,store_for,delegated_authorize=auth):
                self.respond(404,{"error":"not_found"})
    return DelegatedHandler

def start_optional(root,connections,settings,store_for):
    root=Path(root)
    if not (root/"config.json").exists():return None
    cfg=read_config(root);accounts,mapping=policy(cfg)
    handler=handler_for(connections,settings,store_for,accounts,mapping)
    server=PrivateServer(("0.0.0.0",CENTRAL_PORT),handler,server_context(root),cfg["client_sha256"],CENTRAL_HOST+":"+str(CENTRAL_PORT))
    return start(server)

