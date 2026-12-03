"""Physical synthetic OpenBao 2.7.3 service JWT qualification."""
import os,sys,tempfile,subprocess,platform
from pathlib import Path
from runtime import Failure,Client,tls,configure,start,stop,init,unseal
from bootstrap_credentials import configure as bootstrap_reader
from bootstrap_service_identities import configure as bootstrap_services
from service_identity import ServiceIdentity,ROLES
from lease_identity import LeaseIdentity
from provision import Request,prepare_issue,store_issue,retrieve,destroy_after_destination_revoked,path_for
os.umask(0o077)

def check(v,stage):
    if not v:raise RuntimeError(stage)
def mark(s):print("FINAL_SERVICE "+s+"=PASS",flush=True)
def key(p,name):
    k=p/(name+".pem")
    subprocess.run(["openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048","-out",str(k)],capture_output=True,check=True,timeout=30)
    return k,subprocess.run(["openssl","pkey","-in",str(k),"-pubout"],capture_output=True,check=True,timeout=10).stdout.decode("ascii")
def run():
    check(platform.machine()=="aarch64","ARCH")
    with tempfile.TemporaryDirectory(prefix="service-jwt-") as d:
        p=Path(d);tls(p/"tls");c=Client(18200,p/"tls")
        reader,reader_pub=key(p,"reader")
        pairs={r:key(p,r) for r in ROLES}
        proc=None
        try:
            proc=start(configure(p/"source",p/"tls",18200),c);root,shares=init(c);unseal(c,shares)
            bootstrap_reader(c,root,reader_pub,"qa-reader","qa-reader")
            try:
                bootstrap_services(c,root,{r:reader_pub for r in ROLES})
            except ValueError:pass
            else:raise RuntimeError("DUPLICATE_KEY")
            bootstrap_services(c,root,{r:pairs[r][1] for r in ROLES})
            mark("DISTINCT_BOOTSTRAP")
            identities={r:ServiceIdentity(c,r,pairs[r][0]) for r in ROLES}
            # Prove a signing key from another mount cannot log in as this role.
            for r in ROLES:
                other=next(x for x in ROLES if x!=r)
                try:
                    with ServiceIdentity(c,r,pairs[other][0]).token():raise AssertionError("WRONG_KEY_ACCEPTED")
                except Failure:
                    pass
            mark("CROSS_ROLE_KEY_DENIED")
            c.put("auth/token/revoke-self",root,{})
            mark("ROOT_RETIRED")
            meta,bearer=prepare_issue(Request("portal-kanban-mcp","portal-direct","portal-governanca",120))
            path=path_for(meta["service"],meta["lease_id"])
            with identities["issuer"].token() as issuer:
                store_issue(c,issuer,meta,bearer)
                c.request("provision/data/"+path,issuer,expected=(403,))
                c.put("provision/destroy/"+path,issuer,{"versions":[1]},expected=(403,))
                c.request("sys/storage/raft/snapshot",issuer,expected=(403,))
            c.request("provision/data/"+path,issuer,expected=(403,))
            c.put("provision/metadata/"+path,issuer,{"cas_required":True},expected=(403,))
            mark("ISSUER_SCOPE_RETIRE")
            reader_id=LeaseIdentity(c,reader,"qa-reader","qa-reader",service="portal-kanban-mcp")
            check(retrieve(c,reader_id.reader(meta),meta,"portal-direct")==bearer,"READER")
            reader_id.retire(meta)
            with identities["snapshot"].token() as snap:
                check(len(c.request("sys/storage/raft/snapshot",snap,raw=True))>0,"SNAPSHOT")
                c.request("provision/data/"+path,snap,expected=(403,))
                c.put("provision/destroy/"+path,snap,{"versions":[1]},expected=(403,))
            c.request("sys/storage/raft/snapshot",snap,expected=(403,))
            mark("SNAPSHOT_SCOPE_RETIRE")
            with identities["revoker"].token() as revoker:
                c.request("provision/data/"+path,revoker,expected=(403,))
                c.put("provision/metadata/"+path,revoker,{"cas_required":True},expected=(403,))
                check(destroy_after_destination_revoked(c,revoker,meta,True)["state"]=="destroyed","DESTROY")
            c.put("provision/destroy/"+path,revoker,{"versions":[1]},expected=(403,))
            with identities["issuer"].token() as fresh:
                check(fresh!=issuer,"FRESH_IDENTITY")
            mark("REVOKER_SCOPE_FRESH_LOGIN")
            audit=(p/"audit.jsonl").read_text()
            check(all(value not in audit for value in [root,*shares,bearer,issuer,snap,revoker,fresh]),"AUDIT_RAW_SECRET")
            mark("NO_STATIC_SERVICE_TOKEN")
        finally:stop(proc)
    mark("CLEANUP")
if __name__=="__main__":
    try:run();print("FINAL_SERVICE_RESULT=PASS",flush=True)
    except Exception as e:
        print("FINAL_SERVICE_RESULT=FAIL type="+type(e).__name__+" stage="+(str(e) if isinstance(e,RuntimeError) and str(e).replace("_","").isalnum() else "SANITIZED"),flush=True)
        sys.exit(1)
