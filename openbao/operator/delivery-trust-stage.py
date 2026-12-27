"""Stage only a public technical consumer leaf for next normal OpenBao addon restart.
No process restart, no root token, no credential read. Run as existing service identity.
"""
import argparse,base64,hashlib,os,pathlib,ssl,stat,subprocess,tempfile
ROOT=pathlib.Path('/data/openbao/external-delivery')
TRUST=ROOT/'clients.pem'
def require(ok):
    if not ok:raise ValueError('DELIVERY_TRUST_STAGE_BLOCKED')
def sha(v):return hashlib.sha256(v).hexdigest()
def read(p):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        s=os.fstat(f.fileno());require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600 and 0<s.st_size<=65536)
        b=f.read(65537);require(len(b)==s.st_size);return b
def sync():
    fd=os.open(ROOT,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def write_once(p,b):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    sync()
def replace(b):
    fd,p=tempfile.mkstemp(prefix='.clients-',dir=ROOT)
    try:
        with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(p,TRUST);sync()
    finally:
        if os.path.lexists(p):os.unlink(p)
def leaf_checked(leaf,pin):
    require(leaf.count(b'-----BEGIN CERTIFICATE-----')==1 and leaf.count(b'-----END CERTIFICATE-----')==1 and b'PRIVATE KEY' not in leaf)
    require(sha(ssl.PEM_cert_to_DER_cert(leaf.decode('ascii')))==pin)
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d,'leaf.pem');p.write_bytes(leaf)
        def run(*a):return subprocess.check_output(['openssl',*a],stderr=subprocess.DEVNULL)
        e=run('x509','-in',str(p),'-noout','-ext','basicConstraints,extendedKeyUsage')
        require(b'CA:FALSE' in e and b'TLS Web Client Authentication' in e and b'TLS Web Server Authentication' not in e)
        run('verify','-purpose','sslclient','-CAfile',str(p),str(p));run('x509','-in',str(p),'-noout','-checkend','3600')
def stage(mode,old_hash,leaf,pin):
    leaf_checked(leaf,pin);backup=ROOT/('clients.pre-'+pin+'.pem');current=read(TRUST)
    if mode=='rollback':
        old=read(backup);require(sha(old)==old_hash and current==old+b'\n'+leaf)
        replace(old);require(read(TRUST)==old);return 'ROLLBACK_PASS'
    require(sha(current)==old_hash and current.count(b'-----BEGIN CERTIFICATE-----')==1 and leaf not in current)
    # Build a temporary context to reject malformed union before any write.
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_verify_locations(cadata=(current+b'\n'+leaf).decode('ascii'))
    if mode=='check':return 'PREFLIGHT_PASS'
    write_once(backup,current)
    replace(current+b'\n'+leaf);require(read(TRUST)==current+b'\n'+leaf and read(backup)==current)
    return 'STAGED_NEXT_NORMAL_RESTART'
def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['check','stage','rollback']);p.add_argument('--old-hash',required=True);p.add_argument('--leaf-pin',required=True);p.add_argument('--leaf-b64',required=True);a=p.parse_args()
    require(os.geteuid()==100 and os.getegid()==1000)
    require(ROOT.is_dir() and not ROOT.is_symlink() and ROOT.stat().st_uid==100 and not ROOT.stat().st_mode&0o077)
    print('DELIVERY_TRUST='+stage(a.mode,a.old_hash,base64.b64decode(a.leaf_b64,validate=True),a.leaf_pin))
if __name__=='__main__':
    try:main()
    except Exception:
        print('DELIVERY_TRUST=BLOCKED');raise SystemExit(1) from None
