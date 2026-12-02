"""New test.4-only check: snapshot-only policy and encryption helper against isolated Bao."""
import hashlib
import subprocess
import tempfile
import urllib.error
from pathlib import Path
from runtime import Client, configure, tls, start, stop, init, unseal, require, check_value
from snapshot_backup import save
def qualify(root):
    with tempfile.TemporaryDirectory(prefix="snapshot-test4-",dir=root) as w:
        p=Path(w);cert=p/"tls";tls(cert)
        recipient=p/"public.pem";key=p/"synthetic-private.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","1","-subj","/CN=synthetic-qa-only","-keyout",str(key),"-out",str(recipient)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        out=p/"out";out.mkdir(mode=0o700)
        client=Client(18400,cert);proc=start(configure(p/"source",cert,18400),client)
        try:
            admin,shares=init(client);unseal(client,shares)
            client.put("sys/mounts/technical",admin,{"type":"kv","options":{"version":"2"}})
            path="technical/data/qa/snapshot-test4"
            client.put(path,admin,{"data":{"value":"synthetic-test4-only"}})
            client.put("sys/policies/acl/qa-snapshot",admin,{"policy":'path "sys/storage/raft/snapshot" { capabilities = ["read"] }'})
            token=client.put("auth/token/create",admin,{"policies":["qa-snapshot"],"no_default_policy":True,"ttl":"120s","explicit_max_ttl":"120s"})["auth"]["client_token"]
            client.request(path,token,expected=(403,))
            client.request("sys/storage/raft/snapshot",expected=(403,))
            target,manifest=save(token,recipient,out,cert/"cert.pem","https://localhost:18400")
            enc=(target/"snapshot.cms").read_bytes()
            require(hashlib.sha256(enc).hexdigest()==manifest["sha256"],"NEW_BACKUP_DIGEST")
            require(manifest["transport"]=="PENDING_EXTERNAL_VERIFICATION","NEW_BACKUP_RECEIPT")
            plain=subprocess.run(["openssl","cms","-decrypt","-binary","-inform","DER","-recip",str(recipient),"-inkey",str(key)],input=enc,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True).stdout
            require(hashlib.sha256(plain).hexdigest()==manifest["snapshot_sha256"] and plain[:2]==b"\x1f\x8b","NEW_BACKUP_DECRYPT")
            client.put("auth/token/revoke",admin,{"token":token})
            client.request("sys/storage/raft/snapshot",token,expected=(403,))
            client.put("auth/token/revoke-self",admin,{})
        finally:stop(proc)
    print("OPENBAO_TEST4 SNAPSHOT_POLICY_CMS=PASS",flush=True)
