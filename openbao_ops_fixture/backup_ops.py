"""Synthetic-only off-host roundtrip. No production vault access or keys in exported artifact."""
import base64, hashlib, json, os, secrets, ssl, subprocess, tempfile, time
from pathlib import Path
from http.server import HTTPServer,BaseHTTPRequestHandler
from runtime import Client,Failure,require,tls,configure,start,stop,init,unseal,check_value
PORT=18250
MAX=1048576
TARGET="technical/data/qa/backup/marker"
def log(k,v="PASS"): print("OPENBAO_BACKUP "+k+"="+str(v),flush=True)
def cms(args,data):
    r=subprocess.run(["openssl","cms",*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True)
    require(0<len(r.stdout)<=MAX,"CMS_SIZE")
    return r.stdout
def digest(b):return hashlib.sha256(b).hexdigest()
def main():
    # /tmp is a dedicated tmpfs for this fixture, not the test.3 data volume.
    require(any(x.split()[4]=="/tmp" and " - tmpfs " in x for x in Path("/proc/self/mountinfo").read_text().splitlines()),"TMPFS")
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(("SwapTotal:","SwapFree:")):log(line.split(":")[0].upper()+"_KIB",line.split()[1])
    for name in ("memory.swap.max","memory.swap.current"):
        p=Path("/sys/fs/cgroup")/name
        if p.is_file():
            value=p.read_text().strip()
            if value=="max" or value.isdigit():log(name.upper().replace(".","_"),value)
    with tempfile.TemporaryDirectory(prefix="openbao-backup-",dir="/tmp") as w:
        work=Path(w); cert=work/"tls"; tls(cert)
        recipient=work/"recipient";recipient.mkdir(mode=0o700)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","1","-subj","/CN=synthetic-backup-custody","-addext","keyUsage=critical,keyEncipherment","-keyout",str(recipient/"key.pem"),"-out",str(recipient/"cert.pem")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        (recipient/"key.pem").chmod(0o600)
        marker="synthetic-"+secrets.token_hex(24)
        with tempfile.TemporaryDirectory(prefix="source-",dir=work) as s:
            cli=Client(18200,cert);proc=start(configure(Path(s),cert,18200),cli)
            try:
                root,keys=init(cli);unseal(cli,keys)
                cli.put("sys/mounts/technical",root,{"type":"kv","options":{"version":"2"}})
                cli.put("technical/config",root,{"cas_required":True})
                cli.put(TARGET,root,{"data":{"value":marker},"options":{"cas":0}})
                snap=cli.request("sys/storage/raft/snapshot",root,raw=True)
                require(snap[:2]==b"\x1f\x8b" and marker.encode() not in snap,"RAFT_SNAPSHOT")
                snap_sha=digest(snap)
                # Separate CMS AuthEnvelopedData AES-256-GCM, RSA-OAEP SHA-256.
                encrypted=cms(["-encrypt","-binary","-outform","DER","-aes-256-gcm","-recip",str(recipient/"cert.pem"),"-keyopt","rsa_padding_mode:oaep","-keyopt","rsa_oaep_md:sha256"],snap)
                require(marker.encode() not in encrypted,"ENCRYPTED_PLAINTEXT")
                snap=None
                cli.put("auth/token/revoke-self",root,{})
                for line in Path(f"/proc/{proc.pid}/status").read_text().splitlines():
                    if line.startswith("VmSwap:"):log("BAO_SWAP_KIB",line.split()[1])
            finally:stop(proc)
        require(not Path(s).exists(),"SOURCE_CLEANUP")
        log("SOURCE_REMOVED")
        # Only the disposable CMS ciphertext and hashes can leave the fixture.
        # The listener is NOT a Vault API, has no mapped host port, and does not accept keys.
        # No plaintext, root token, shares, recipient key, or general filesystem API is exposed.
        expected=digest(encrypted); size=len(encrypted); nonce=secrets.token_hex(16)
        state={"ciphertext":encrypted,"discarded":False,"returned":None}
        encrypted=None
        log("CIPHERTEXT_SHA256",expected);log("CIPHERTEXT_BYTES",size)
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def respond(self,code,obj):
                data=json.dumps(obj,separators=(",",":")).encode()
                self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
            def do_GET(self):
                if self.path=="/manifest":
                    self.respond(200,{"fixture":"synthetic-only","nonce":nonce,"size":size,"sha256":expected,"format":"CMS-DER-AES-256-GCM-RSA-OAEP-SHA256","discarded":state["discarded"]})
                elif self.path=="/artifact" and state["ciphertext"] is not None:
                    self.respond(200,{"nonce":nonce,"sha256":expected,"ciphertext_b64":base64.b64encode(state["ciphertext"]).decode()})
                else:self.respond(404,{"error":"not available"})
            def do_POST(self):
                if self.path not in ("/discard","/restore"):self.respond(404,{"error":"not available"});return
                try:
                    length=int(self.headers.get("Content-Length","0"))
                    require(0<length<MAX*2,"BODY_LENGTH")
                    data=json.loads(self.rfile.read(length))
                    require(data.get("nonce")==nonce and data.get("sha256")==expected,"SESSION_DIGEST")
                    if self.path=="/discard":
                        require(state["ciphertext"] is not None and set(data)=={"nonce","sha256"},"DISCARD")
                        state["ciphertext"]=None;state["discarded"]=True
                        log("LOCAL_CIPHERTEXT_DISCARDED")
                        self.respond(200,{"discarded":True})
                    else:
                        require(state["discarded"] and state["returned"] is None and set(data)=={"nonce","sha256","ciphertext_b64"},"RESTORE_STATE")
                        returned=base64.b64decode(data["ciphertext_b64"],validate=True)
                        require(len(returned)==size and digest(returned)==expected,"RETURNED_HASH")
                        state["returned"]=returned
                        log("RETURNED_CIPHERTEXT_SHA256",digest(returned))
                        self.respond(200,{"received":True,"sha256":expected})
                except Exception:self.respond(400,{"error":"invalid fixture input"})
        # Window bounded to 10 minutes, no host mapping and no ingress.
        class BoundedServer(HTTPServer):
            def get_request(self):
                sock,addr=super().get_request();sock.settimeout(5);return sock,addr
        http=BoundedServer(("0.0.0.0",PORT),Handler);http.timeout=1
        log("ARTIFACT_READY")
        end=time.monotonic()+600
        try:
            while state["returned"] is None and time.monotonic()<end:http.handle_request()
        finally:http.server_close()
        require(state["returned"] is not None,"EXTERNAL_RETURN_TIMEOUT")
        restored_snap=cms(["-decrypt","-binary","-inform","DER","-recip",str(recipient/"cert.pem"),"-inkey",str(recipient/"key.pem")],state["returned"])
        require(digest(restored_snap)==snap_sha,"SNAPSHOT_DIGEST")
        log("CMS_DECRYPT_INTEGRITY")
        # Restore to NEW data directory, original source already removed.
        with tempfile.TemporaryDirectory(prefix="restore-",dir=work) as dst:
            cli=Client(18300,cert);cfg=configure(Path(dst),cert,18300);proc=start(cfg,cli)
            try:
                dst_root,dst_keys=init(cli);unseal(cli,dst_keys)
                log("DESTINATION_INITIAL_UNSEAL")
                cli.put("sys/storage/raft/snapshot-force",dst_root,restored_snap)
                log("SNAPSHOT_FORCE_ACCEPTED")
                time.sleep(2);stop(proc);proc=start(cfg,cli);log("DESTINATION_RESTARTED");unseal(cli,keys)
                log("ORIGINAL_SHARES_UNSEAL")
                # Snapshot captures pre-revocation synthetic root. Use only for test, revoke after proof.
                check_value(cli,root,TARGET,marker)
                log("ISOLATED_RESTORE_FROM_RETURNED_BYTES")
                cli.put("auth/token/revoke-self",root,{})
                cli.request(TARGET,root,expected=(403,))
                log("ROOT_REVOKED")
            finally:stop(proc)
        require(not Path(dst).exists(),"RESTORE_CLEANUP")
        log("RESTORE_CLEANUP")
    log("RESULT")
    while True:time.sleep(30)
if __name__=="__main__":
    try:main()
    except Failure as e:log("FAIL",str(e));raise SystemExit(1)
    except BaseException as e:log("FAIL",type(e).__name__);raise SystemExit(1)
