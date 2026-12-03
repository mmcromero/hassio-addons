"""New test.4-only check: snapshot-only policy and encryption helper against isolated Bao."""
import argparse
import hashlib
import io
import json
import subprocess
import tempfile
import time
import urllib.error
from pathlib import Path
from runtime import Client, configure, tls, start, stop, init, unseal, require, check_value, wait_restore_sealed
from snapshot_backup import save
from backup_delivery import publish
from backup_job import run_job
def qualify(root, *, mounted=None):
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
            if mounted is None:
                target,manifest=save(token,recipient,out,cert/"cert.pem","https://localhost:18400")
                external = p / "external"
                external.mkdir(mode=0o700)
                copied = publish(target, external, 2)
                require(publish(target, external, 2) == copied, "EXTERNAL_BACKUP_RETRY")
            else:
                external, source = mounted
                require(not any(external.iterdir()), "DISPOSABLE_MOUNT_MUST_BE_EMPTY")
                args = argparse.Namespace(enable=True, destination=external, mount_source=source,
                                          recipient=recipient, staging=out, ca=cert/"cert.pem",
                                          address="https://localhost:18400", keep=1)
                for _ in range(2):
                    run_job(args, io.StringIO(token))
                bundles = [entry for entry in external.iterdir() if entry.is_dir()]
                require(len(bundles) == 1, "MOUNTED_RETENTION")
                copied = bundles[0]
                manifest = json.loads((copied / "manifest.json").read_text())
                args.mount_source = "disposable-incorrect-source"
                try:
                    run_job(args, io.StringIO(token))
                except ValueError:
                    pass
                else:
                    raise AssertionError("incorrect mount identity accepted")
            enc = (copied / "snapshot.cms").read_bytes()
            require(hashlib.sha256(enc).hexdigest()==manifest["sha256"],"NEW_BACKUP_DIGEST")
            require(manifest["transport"]=="PENDING_EXTERNAL_VERIFICATION","NEW_BACKUP_RECEIPT")
            plain=subprocess.run(["openssl","cms","-decrypt","-binary","-inform","DER","-recip",str(recipient),"-inkey",str(key)],input=enc,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True).stdout
            require(hashlib.sha256(plain).hexdigest()==manifest["snapshot_sha256"] and plain[:2]==b"\x1f\x8b","NEW_BACKUP_DECRYPT")
            wrong_key = p / "wrong-key.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-out", str(wrong_key)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            rejected = subprocess.run(
                ["openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
                 "-recip", str(recipient), "-inkey", str(wrong_key)],
                input=enc, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            require(rejected.returncode != 0, "NEW_BACKUP_WRONG_KEY")
            client.put("auth/token/revoke",admin,{"token":token})
            client.request("sys/storage/raft/snapshot",token,expected=(403,))
            restored = Client(18410, cert)
            destination = configure(p / "restore", cert, 18410)
            other = start(destination, restored)
            try:
                restore_admin, restore_shares = init(restored)
                unseal(restored, restore_shares)
                restored.put("sys/storage/raft/snapshot-force", restore_admin, plain)
                wait_restore_sealed(restored, other)
                stop(other)
                other = None
                other = start(destination, restored)
                unseal(restored, shares)
                check_value(restored, admin, path, "synthetic-test4-only")
                restored.put("auth/token/revoke", admin, {"token": token})
                restored.request("sys/storage/raft/snapshot", token, expected=(403,))
                restored.put("auth/token/revoke-self", admin, {})
            finally:
                stop(other)
            client.put("auth/token/revoke-self",admin,{})
        finally:stop(proc)
    print("OPENBAO_TEST4 SNAPSHOT_POLICY_CMS_WRONG_KEY_ISOLATED_RESTORE=PASS",flush=True)
    if mounted:
        print("OPENBAO_MOUNTED_SNAPSHOT_RETENTION_RESTORE=PASS", flush=True)
