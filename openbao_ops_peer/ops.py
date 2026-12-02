"""Synthetic operational qualification only. Never uses persistent OpenBao service."""
import base64, json, os, ssl, subprocess, tempfile, time, urllib.error, urllib.request, statistics, signal, socket
from pathlib import Path
from runtime import Client, Failure, require, configure, start, stop, init, unseal, check_value, NoRedirect
ROOT=Path("/data/openbao")
HOST="45c28620-openbao-ops-fixture"
PEER="45c28620-openbao-ops-peer"
PORT=18200
TARGET="technical/data/qa/ops/marker"
MARKER="OPENBAO-OPS-SYNTHETIC-ONLY-V1"
def log(k,v="PASS"):
    print("OPENBAO_OPS "+k+"="+str(v),flush=True)
def cert(role):
    p=ROOT/"identity"
    if not p.exists():
        p.mkdir(mode=0o700)
        name=HOST if role=="server" else PEER
        usage="serverAuth" if role=="server" else "clientAuth"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","2","-subj","/CN="+name,"-addext","subjectAltName=DNS:"+name+",DNS:localhost,IP:127.0.0.1","-addext","extendedKeyUsage="+usage,"-addext","basicConstraints=critical,CA:FALSE","-keyout",str(p/"key.pem"),"-out",str(p/"cert.pem")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        (p/"key.pem").chmod(0o600)
    require((p/"key.pem").stat().st_mode&0o077==0,"KEY_MODE")
    log("PUBLIC_CERT_B64",base64.b64encode((p/"cert.pem").read_bytes()).decode())
    return p
def trust():
    opt=json.loads((ROOT/"public-options.json").read_text())
    data=opt.get("trusted_cert","")
    if not data: return None
    raw=base64.b64decode(data,validate=True)
    require(len(raw)<8192 and raw.count(b"-----BEGIN CERTIFICATE-----")==1 and b"PRIVATE KEY" not in raw,"PUBLIC_CERT")
    ssl.PEM_cert_to_DER_cert(raw.decode())
    return raw.decode()
def wait_idle():
    while True: time.sleep(30)
def proc_sample(pid):
    fields=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
    ticks=int(fields[11])+int(fields[12])
    rss=int(fields[21])*os.sysconf("SC_PAGE_SIZE")
    return ticks,rss
def server(identity,trusted):
    if not trusted: log("WAIT_PUBLIC_CLIENT_CERT"); wait_idle()
    # Each run is new, isolated, synthetic; no access to test.3 volume or its service.
    with tempfile.TemporaryDirectory(prefix="ops-",dir=ROOT) as w:
        path=Path(w)
        cfg=configure(path/"raft-node",identity,PORT)
        cli=Client(PORT,identity)
        p=None
        try:
            p=start(cfg,cli)
            root,keys=init(cli); unseal(cli,keys)
            cli.put("sys/mounts/technical",root,{"type":"kv","options":{"version":"2"}})
            cli.put("technical/config",root,{"cas_required":True})
            cli.put(TARGET,root,{"data":{"value":MARKER},"options":{"cas":0}})
            cli.put("sys/auth/cert",root,{"type":"cert"})
            cli.put("sys/policies/acl/ops-peer",root,{"policy":'path "'+TARGET+'" { capabilities = ["read"] }'})
            cli.put("auth/cert/certs/ops-peer",root,{"certificate":trusted,"allowed_common_names":[PEER],"token_policies":["ops-peer"],"token_no_default_policy":True,"token_ttl":"120s","token_max_ttl":"120s"})
            cli.put("sys/quotas/rate-limit/global",root,{"rate":100,"interval":"1s"})
            require(cli.request("sys/audit",root)["data"]["file/"]["type"]=="file","AUDIT")
            cli.put("auth/token/revoke-self",root,{})
            cli.request(TARGET,root,expected=(403,))
            root=None
            log("ROOT_REVOKED_BEFORE_NETWORK")
            stop(p); p=None
            # Bind only inside the HA container network AFTER initialization and root revocation.
            content=cfg.read_text().replace(f'address = "127.0.0.1:{PORT}"',f'address = "0.0.0.0:{PORT}"').replace(f'api_addr = "https://localhost:{PORT}"',f'api_addr = "https://{HOST}:{PORT}"')
            cfg.write_text(content)
            p=start(cfg,cli); unseal(cli,keys)
            keys=None
            log("NETWORK_READY",HOST+":"+str(PORT))
            # Bound time; terminate listener even if peer never connects.
            t0=time.monotonic(); last=t0; cpu,rss=proc_sample(p.pid); peak=rss; maxcpu=0.0
            for _ in range(90):
                time.sleep(2)
                require(p.poll() is None,"SERVER_EXIT")
                now=time.monotonic(); ticks,rss=proc_sample(p.pid)
                peak=max(peak,rss); maxcpu=max(maxcpu,100*(ticks-cpu)/os.sysconf("SC_CLK_TCK")/(now-last));cpu=ticks;last=now
                if _%5==4: log("SAMPLE_RSS_BYTES",rss);log("SAMPLE_CPU_ONE_CORE_PCT",round(maxcpu,2))
            log("PEAK_RSS_BYTES",peak);log("PEAK_CPU_ONE_CORE_PCT",round(maxcpu,2))
            log("SERVER_WINDOW_COMPLETE")
        finally: stop(p)
    log("SERVER_CLEANUP")
def remote(trusted,identity=None,host=HOST):
    c=object.__new__(Client)
    c.base=f"https://{host}:{PORT}/v1/"
    ctx=ssl.create_default_context(cadata=trusted)
    if identity: ctx.load_cert_chain(str(identity/"cert.pem"),str(identity/"key.pem"))
    c.http=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    return c
def peer(identity,trusted):
    if not trusted: log("WAIT_PUBLIC_SERVER_CERT"); wait_idle()
    c=remote(trusted,identity)
    for _ in range(40):
        try:
            c.request("sys/health");break
        except (urllib.error.URLError,Failure):time.sleep(1)
    else: raise Failure("REMOTE_READY")
    # Verify that CA trust cannot be bypassed and a certificate without a matching DNS name is rejected.
    try:
        remote(trusted,identity,socket.gethostbyname(HOST)).request("sys/health")
    except urllib.error.URLError as e: require(isinstance(e.reason,ssl.SSLCertVerificationError),"HOSTNAME_VERIFY")
    else: raise Failure("HOSTNAME_NOT_REJECTED")
    log("TLS_HOSTNAME")
    anon=remote(trusted)
    anon.put("auth/cert/login",None,{"name":"ops-peer"},expected=(400,403))
    log("NO_CERT_DENIED")
    a=c.put("auth/cert/login",None,{"name":"ops-peer"})["auth"]
    token=a["client_token"]
    require(set(a["policies"])=={"ops-peer"} and 0<a["lease_duration"]<=120,"TOKEN_SCOPE_TTL")
    log("CERT_IDENTITY")
    check_value(c,token,TARGET,MARKER)
    c.request("technical/data/qa/other/marker",token,expected=(403,))
    c.put(TARGET,token,{"data":{"value":"DENIED"},"options":{"cas":1}},expected=(403,))
    anon.request(TARGET,expected=(403,))
    log("REMOTE_ACL")
    samples=[]
    t0=time.monotonic()
    for _ in range(100):
        t=time.monotonic();check_value(c,token,TARGET,MARKER);samples.append((time.monotonic()-t)*1000);time.sleep(.10)
    log("LOAD_REQUESTS",len(samples));log("LOAD_DURATION_S",round(time.monotonic()-t0,2))
    log("P50_MS",round(statistics.median(samples),2));log("P95_MS",round(sorted(samples)[94],2));log("PEER_RESULT")
def main():
    role=os.environ["OPS_ROLE"]
    identity=cert(role)
    trusted=trust()
    if role=="server":server(identity,trusted)
    else:peer(identity,trusted)
    wait_idle()
if __name__=="__main__":
    try:main()
    except Failure as e:log("FAIL",str(e));raise SystemExit(1)
    except BaseException as e:log("FAIL",type(e).__name__);raise SystemExit(1)
