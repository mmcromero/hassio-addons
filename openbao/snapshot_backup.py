"""Operator-invoked encrypted Raft snapshot. No transport credentials, no restore on live service."""
import argparse
import datetime
import getpass
import hashlib
import json
import os
import ssl
import subprocess
import tempfile
import urllib.request
from pathlib import Path

MAX_BYTES=64*1024*1024
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def save(token, recipient, output_dir, ca, address="https://localhost:8200"):
    if not address.startswith("https://") or address.endswith("/") or not token:
        raise ValueError("HTTPS and token required")
    if not recipient.is_file() or recipient.is_symlink() or b"PRIVATE KEY" in recipient.read_bytes():
        raise ValueError("public certificate required")
    if not output_dir.is_dir() or output_dir.is_symlink() or output_dir.stat().st_mode&0o077:
        raise ValueError("private output directory required")
    cert_der=subprocess.run(["openssl","x509","-in",str(recipient),"-outform","DER"],check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL).stdout
    fingerprint=hashlib.sha256(cert_der).hexdigest()
    ctx=ssl.create_default_context(cafile=str(ca))
    http=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    req=urllib.request.Request(address+"/v1/sys/storage/raft/snapshot",headers={"X-Vault-Token":token})
    # Bound response size; never write plaintext snapshot to filesystem.
    with http.open(req,timeout=120) as response:
        if response.status!=200:raise ValueError("snapshot request failed")
        snap=response.read(MAX_BYTES+1)
    if len(snap)>MAX_BYTES or snap[:2]!=b"\x1f\x8b":raise ValueError("snapshot format or size")
    encrypted=subprocess.run(["openssl","cms","-encrypt","-binary","-outform","DER","-aes-256-gcm","-recip",str(recipient),"-keyopt","rsa_padding_mode:oaep","-keyopt","rsa_oaep_md:sha256"],input=snap,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=120).stdout
    if not encrypted:raise ValueError("empty ciphertext")
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    digest=hashlib.sha256(encrypted).hexdigest()
    manifest={"format":"CMS-DER-AES-256-GCM-RSA-OAEP-SHA256","sha256":digest,"bytes":len(encrypted),"recipient_sha256":fingerprint,"created_utc":stamp,"snapshot_sha256":hashlib.sha256(snap).hexdigest(),"transport":"PENDING_EXTERNAL_VERIFICATION"}
    # Atomic directory publication, no overwrite of older backups.
    with tempfile.TemporaryDirectory(prefix=".backup-",dir=output_dir) as tmp:
        staging=Path(tmp)/"snapshot";staging.mkdir(mode=0o700)
        for name,data in (("snapshot.cms",encrypted),("manifest.json",(json.dumps(manifest,sort_keys=True)+"\n").encode())):
            with (staging/name).open("xb") as f:
                os.fchmod(f.fileno(),0o600);f.write(data);f.flush();os.fsync(f.fileno())
        target=output_dir/(stamp+"-"+digest)
        if target.exists():raise FileExistsError("backup exists")
        staging.rename(target)
    return target,manifest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--recipient",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--ca",required=True,type=Path)
    p.add_argument("--address",default="https://localhost:8200")
    p.add_argument("--token-stdin",action="store_true",help="Read a short-lived snapshot-only token from a protected pipe")
    a=p.parse_args()
    try:
        import sys
        if a.token_stdin:
            token=sys.stdin.readline(4097).strip()
            if not token or len(token)>4096:raise ValueError("invalid token input")
        else:
            if not sys.stdin.isatty():raise ValueError("interactive terminal required")
            token=getpass.getpass("Snapshot-only token: ")
        path,receipt=save(token,a.recipient,a.output,a.ca,a.address)
        print("OPENBAO_SNAPSHOT_LOCAL=PASS "+json.dumps(receipt,sort_keys=True))
    except Exception as exc:
        print("OPENBAO_SNAPSHOT_LOCAL=FAIL "+type(exc).__name__)
        raise SystemExit(1)
if __name__=="__main__":main()
