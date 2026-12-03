"""Explicit local bootstrap for three separate service JWT auth mounts.
Run once on an initialized, unsealed coffer, using getpass (never CLI token).
Only public keys enter this tool. Partial failure requires manual reconciliation.
"""
import argparse
import getpass
import subprocess
import warnings
from pathlib import Path
from provision import check
from runtime import Client
from service_identity import ROLES,ISSUER,AUDIENCE,TTL

def public_der(key):
    check(isinstance(key,str) and key.startswith("-----BEGIN PUBLIC KEY-----") and "PRIVATE KEY" not in key and len(key)<=16384)
    out=subprocess.run(["openssl","pkey","-pubin","-outform","DER"],input=key.encode("ascii"),
                       capture_output=True,timeout=5)
    check(out.returncode==0 and bool(out.stdout))
    return out.stdout

def configure(client,token,keys):
    check(set(keys)==set(ROLES))
    # Reject reuse of the reader key as well as cross-role key reuse.
    reader=client.request("auth/credential-lease/config",token)["data"]["jwt_validation_pubkeys"]
    check(isinstance(reader,list) and len(reader)==1)
    fingerprints=[public_der(k) for k in [*keys.values(),*reader]]
    check(len(set(fingerprints))==4)
    auth=client.request("sys/auth",token)
    policies=client.request("sys/policies/acl",token,method="LIST")["data"]["keys"]
    check(all("credential-service-"+r+"/" not in auth and "credential-service-"+r not in policies for r in ROLES))
    path="provision"
    acl={
      "issuer":"\n".join(f'path "{path}/{kind}/services/portal-kanban-mcp/+" {{ capabilities = ["create","update"] }}' for kind in ("data","metadata")),
      "revoker":f'path "{path}/destroy/services/portal-kanban-mcp/+" {{ capabilities = ["update"] }}',
      "snapshot":'path "sys/storage/raft/snapshot" { capabilities = ["read"] }',
    }
    for role in ROLES:
        mount="credential-service-"+role
        client.put("sys/auth/"+mount,token,{"type":"jwt"})
        client.put("sys/policies/acl/"+mount,token,{"policy":acl[role]+'\npath "auth/token/revoke-self" { capabilities = ["update"] }'})
        client.put("auth/"+mount+"/config",token,{"jwt_validation_pubkeys":[keys[role]],"bound_issuer":ISSUER,"jwt_supported_algs":["RS256"]})
        client.put("auth/"+mount+"/role/"+role,token,{"role_type":"jwt","user_claim":"sub",
                   "bound_subject":role,"bound_audiences":[AUDIENCE],"token_policies":[mount],
                   "token_no_default_policy":True,"token_ttl":TTL,"token_explicit_max_ttl":TTL,"token_type":"service"})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--enable",action="store_true")
    p.add_argument("--ca-directory",type=Path,required=True)
    for role in ROLES:p.add_argument("--"+role+"-public-key",type=Path,required=True)
    a=p.parse_args()
    try:
        check(a.enable)
        keys={r:getattr(a,r+"_public_key").read_text() for r in ROLES}
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            token=getpass.getpass("Token temporário de bootstrap: ")
        configure(Client(8200,a.ca_directory),token,keys)
    except Exception:
        print("SERVICE_IDENTITY_BOOTSTRAP=FAIL_RECONCILE",flush=True);return 1
    print("SERVICE_IDENTITY_BOOTSTRAP=PASS",flush=True);return 0
if __name__=="__main__":raise SystemExit(main())
