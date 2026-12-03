import base64,hashlib,json,os,ssl,subprocess,time,urllib.request,urllib.error
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
ROOT=Path("/data/direct-pair")
HOSTS={"bao":"45c28620-bao-direct-pair","portal":"45c28620-portal-direct-pair"}
def check(v,s):
    if not v:raise RuntimeError(s)
def mark(s):print("PAIR_QA "+s,flush=True)
def setup(role):
    os.umask(0o077)
    ROOT.mkdir(mode=0o700,exist_ok=True)
    options=json.loads(Path("/data/options.json").read_text())
    cert=ROOT/"cert.pem";key=ROOT/"key.pem"
    if not cert.exists():
        subprocess.run(["openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","2","-subj","/CN="+HOSTS[role],"-addext","subjectAltName=DNS:"+HOSTS[role]+",DNS:localhost","-addext","basicConstraints=critical,CA:TRUE","-addext","keyUsage=critical,digitalSignature,keyEncipherment,keyCertSign","-addext","extendedKeyUsage=serverAuth,clientAuth","-out",str(cert),"-keyout",str(key)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    mark("PUBLIC_CERT_"+role.upper()+"="+base64.b64encode(cert.read_bytes()).decode())
    if not options.get("qa_enabled"):
        while True:time.sleep(10)
    peer=ROOT/"peer.pem";raw=base64.b64decode(options["peer_cert"],validate=True)
    check(raw.startswith(b"-----BEGIN CERTIFICATE-----") and b"PRIVATE KEY" not in raw,"PEER_CERT")
    peer.write_bytes(raw)
    other="portal" if role=="bao" else "bao"
    subprocess.run(["openssl","x509","-in",str(peer),"-noout","-checkhost",HOSTS[other]],check=True,stdout=subprocess.DEVNULL)
    return cert,key,peer
def fp(cert):return hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
def context(cert,key,peer,mutual=True):
    ctx=ssl.create_default_context(cafile=str(peer));ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    if mutual:ctx.load_cert_chain(cert,key)
    return ctx
def call(ctx,url,body):
    req=urllib.request.Request(url,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ctx)).open(req,timeout=15) as r:
        check(r.status==200,"HTTP");return json.loads(r.read(65536))
