import tempfile,os,subprocess,json
from pathlib import Path
from runtime import Client,configure,start,stop,tls
from owner_recovery import OwnerRecovery
from owner_identity import prepare
os.umask(0o077)
def run(root):
    tls(root/"tls");c=Client(18541,root/"tls");cfg=configure(root/"raft",root/"tls",18541)
    admin,owner=prepare(root,{})
    proc=start(cfg,c)
    try:
        r=OwnerRecovery(c,owner,admin);key=r.generate()
        assert r.state()["prepared"] and not r.state()["initialized"]
        try:r.activate(b"invalid")
        except ValueError:pass
        else:raise AssertionError("invalid key accepted")
        assert not r.state()["initialized"]
        assert r.activate(key)=="INITIALIZED"
        assert r.state()["complete"] and not r.state()["sealed"]
        for p in owner.rglob("*"):
            if p.is_file():assert key not in p.read_bytes()
        stop(proc);proc=start(cfg,c);assert r.state()["sealed"]
        assert r.activate(key)=="UNSEALED" and not r.state()["sealed"]
        assert r.state()["complete"]
    finally:stop(proc)
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:run(Path(d))
    print("OWNER_PANEL_RECOVERY_RESULT=PASS",flush=True)
