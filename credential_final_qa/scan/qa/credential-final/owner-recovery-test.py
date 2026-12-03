"""Qualify the new single-owner mode only, on disposable real ARM64 OpenBao."""
import tempfile, subprocess, json, base64, os
from pathlib import Path
from init_custody import initialize
from runtime import Client, configure, start, stop, tls, unseal
from init_custody_test import gpg

os.umask(0o077)
def run(root):
    home=root/"gpg";home.mkdir(mode=0o700)
    name="Disposable single owner <owner@example.invalid>"
    gpg(home,"--quick-generate-key",name,"rsa2048","encr","1d")
    pub=root/"owner.pgp";pub.write_bytes(gpg(home,"--export",name))
    custody=root/"custody";custody.mkdir(mode=0o700)
    cert=root/"tls";tls(cert);client=Client(18540,cert);cfg=configure(root/"raft",cert,18540)
    proc=start(cfg,client)
    try:
        try:initialize(client,custody,[pub],pub,1)
        except ValueError:pass
        else:raise AssertionError("explicit owner opt-in required")
        initialize(client,custody,[pub],pub,1,single_owner=True)
        envelope=json.loads((custody/"custody.json").read_text())
        assert len(envelope["shares"])==1
        share=gpg(home,"--decrypt",data=base64.b64decode(envelope["shares"][0])).decode("ascii")
        root_token=gpg(home,"--decrypt",data=base64.b64decode(envelope["initial_root_token"])).decode("ascii")
        assert share not in json.dumps(envelope) and root_token not in json.dumps(envelope)
        unseal(client,[share]);client.request("sys/mounts",root_token)
        print("OWNER_SINGLE_KEY_INIT=PASS",flush=True)
        stop(proc);proc=start(cfg,client)
        assert client.request("sys/seal-status")["sealed"] is True
        unseal(client,[share]);client.request("sys/mounts",root_token)
        print("OWNER_SINGLE_KEY_RESTART=PASS",flush=True)
        client.put("auth/token/revoke-self",root_token,{})
        client.request("sys/mounts",root_token,expected=(403,))
        assert share not in (root/"audit.jsonl").read_text() and root_token not in (root/"audit.jsonl").read_text()
        print("OWNER_ROOT_REVOKED=PASS",flush=True)
    finally:stop(proc)
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:run(Path(d))
    print("OWNER_RECOVERY_RESULT=PASS",flush=True)
