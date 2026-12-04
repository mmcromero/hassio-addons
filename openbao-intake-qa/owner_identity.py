"""Prepare new local pilot identities; exchange only public certificates through options."""
import base64,hashlib,json,os,ssl,subprocess
from pathlib import Path
from provision import check
from owner_recovery import private_dir,read,save
HOST="45c28620-openbao"
def cmd(*args):return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=45).stdout
def local_cert(d,name,kind):
    cert=d/(name+".pem");key=d/((name.removesuffix("-client"))+"-key.pem")
    if not cert.exists() and not key.exists():
        cmd("openssl","req","-x509","-newkey","rsa:3072","-nodes","-days","90","-subj","/CN="+HOST+"-"+name,"-addext","subjectAltName=DNS:"+HOST,"-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage="+kind+"Auth","-out",str(cert),"-keyout",str(key))
    read(cert);read(key);check(cmd("openssl","x509","-in",str(cert),"-pubkey","-noout")==cmd("openssl","pkey","-in",str(key),"-pubout"))
    cmd("openssl","x509","-in",str(cert),"-checkend","600","-noout")
    raw=ssl.PEM_cert_to_DER_cert(cert.read_text());pin=hashlib.sha256(raw).hexdigest()
    print("OWNER_BAO_PUBLIC kind="+name+" sha256="+pin+" cert_der_base64="+base64.b64encode(raw).decode("ascii"),flush=True)
    return pin
def put_once(p,data):
    if p.exists():check(read(p)==data)
    else:save(p,data)
def prepare(root,peers):
    d=root/"credential-admin";owner=root/"owner-recovery"
    if not d.exists():
        d.mkdir(mode=0o700);save(d/"owner-pilot-marker",b"fixture-21")
    private_dir(d);check(read(d/"owner-pilot-marker")==b"fixture-21")
    owner.mkdir(mode=0o700,exist_ok=True);private_dir(owner)
    (d/"grants").mkdir(mode=0o700,exist_ok=True);private_dir(d/"grants")
    pins={n:local_cert(d,n,k) for n,k in (("server","server"),("proof-client","client"),("direct-client","client"))}
    for role in ("lease","issuer","revoker","snapshot"):
        p=d/(role+"-signing.pem")
        if not p.exists():cmd("openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:3072","-out",str(p))
        read(p)
    if not peers:return d,owner
    check(set(peers)=={"portal_client","portal_server","consumer_server"})
    for n,dest in (("portal_client","portal-ca.pem"),("portal_server","proof-ca.pem"),("consumer_server","direct-ca.pem")):
        v=peers[n];check(set(v)=={"cert","sha"});raw=base64.b64decode(v["cert"],validate=True);check(len(raw)<=8192 and hashlib.sha256(raw).hexdigest()==v["sha"] and v["sha"] not in pins.values())
        pem=ssl.DER_cert_to_PEM_cert(raw).encode("ascii")
        put_once(d/dest,pem)
        kind="sslclient" if n=="portal_client" else "sslserver"
        args=["openssl","verify","-CAfile",str(d/dest),"-purpose",kind]
        if n!="portal_client":args+=["-verify_hostname","45c28620-portal-governanca" if n=="portal_server" else "45c28620-direct-credential-consumer"]
        cmd(*args,str(d/dest))
    check(len({*pins.values(),*[v["sha"] for v in peers.values()]})==6)
    settings={"bind":"0.0.0.0","port":18447,"portal_fingerprint":peers["portal_client"]["sha"],"jwt_issuer":"portal-credential-pilot","jwt_audience":"portal-credential-pilot","proof_origin":"https://45c28620-portal-governanca:8444","project":"poc-kanban-mcp-001","ttl":900,"delivery_mode":"direct","direct_origin":"https://45c28620-direct-credential-consumer:18446","direct_fixture_writes":True,"service_identity_mode":"jwt","owner_pilot":True}
    # Seed issuance remains explicit, after owner authorization and safe runtime gates.
    put_once(d/"admin.json",json.dumps(settings,sort_keys=True).encode("ascii"))
    print("OWNER_BAO_IDENTITIES=READY",flush=True)
    return d,owner
