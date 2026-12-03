"""Single-owner protected recovery ceremony for an uninitialized coffer.
Private OpenPGP key is delivered only to the authenticated local owner, before init.
Temporary GPG keyrings live on tmpfs. Never emit recovery material in logs.
"""
import base64,contextlib,hashlib,json,os,stat,subprocess,tempfile,time
from pathlib import Path
from provision import check
from init_custody import initialize,primary_key_digest
from runtime import Client,unseal
from bootstrap_credentials import configure as bootstrap_reader
from bootstrap_service_identities import configure as bootstrap_services,ROLES

def private_dir(p):
    s=p.lstat()
    check(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077)
def read(p,limit=131072):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno());check(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077 and 0<s.st_size<=limit)
        data=f.read(limit+1);check(len(data)==s.st_size);return data
def save(p,data):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
    d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(d)
    finally:os.close(d)
@contextlib.contextmanager
def keyring():
    check(any(line.split(" - ",1)[0].split()[4]=="/dev/shm" and line.split(" - ",1)[1].split()[0]=="tmpfs" for line in Path("/proc/self/mountinfo").read_text().splitlines() if " - " in line))
    with tempfile.TemporaryDirectory(prefix="owner-",dir="/dev/shm") as d:
        try:yield Path(d)
        finally:subprocess.run(["gpgconf","--homedir",d,"--kill","gpg-agent"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
def gpg(home,*args,data=None):
    return subprocess.run(["gpg","--homedir",str(home),"--batch","--no-auto-key-retrieve","--pinentry-mode","loopback","--passphrase","",*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=40,check=True).stdout
class OwnerRecovery:
    def __init__(self,client,directory,admin):
        self.client=client;self.dir=Path(directory);self.admin=Path(admin)
        private_dir(self.dir);private_dir(self.admin)
        self.public=self.dir/"owner-public.pgp";self.custody=self.dir/"custody";self.done=self.dir/"bootstrap-complete.json"
    def state(self):
        init=self.client.request("sys/init")["initialized"]
        sealed=self.client.request("sys/seal-status")["sealed"]
        return {"initialized":init,"sealed":sealed,"prepared":self.public.exists(),"complete":self.done.exists(),"intent":(self.custody/"initialization-intent.json").exists()}
    def generate(self):
        check(self.client.request("sys/init")["initialized"] is False and not self.public.exists() and not self.custody.exists())
        with keyring() as home:
            name="OpenBao Owner <owner@example.invalid>"
            gpg(home,"--quick-generate-key",name,"rsa3072","encr","0")
            public=gpg(home,"--export",name)
            private=gpg(home,"--armor","--export-secret-keys",name)
            check(0<len(private)<=65536 and gpg(home,"--list-secret-keys","--with-colons").count(b"sec:")==1)
            save(self.public,public)
            return private
    def open_key(self,home,raw):
        check(isinstance(raw,bytes) and 0<len(raw)<=65536)
        try:
            gpg(home,"--import",data=raw)
        except subprocess.CalledProcessError:
            raise ValueError("RECOVERY_FILE_INVALID") from None
        public=gpg(home,"--export")
        check(primary_key_digest(public)==primary_key_digest(read(self.public)))
        check(gpg(home,"--list-secret-keys","--with-colons").count(b"sec:")==1)
    def activate(self,raw):
        # Proof of possession of the file received before any irreversible init.
        with keyring() as home:
            self.open_key(home,raw)
            state=self.state()
            if not state["initialized"]:
                check(not state["intent"] and not self.done.exists())
                self.custody.mkdir(mode=0o700)
                initialize(self.client,self.custody,[self.public],self.public,1,single_owner=True)
            env=json.loads(read(self.custody/"custody.json"))
            share=gpg(home,"--decrypt",data=base64.b64decode(env["shares"][0],validate=True)).decode("ascii")
            if self.client.request("sys/seal-status")["sealed"]:unseal(self.client,[share])
            if self.done.exists():return "UNSEALED"
            # Only once, against the fresh initialized service; never overwrite
            # a previous partially applied bootstrap without reconciliation.
            intent=self.dir/"bootstrap-intent.json"
            check(not intent.exists())
            token=gpg(home,"--decrypt",data=base64.b64decode(env["initial_root_token"],validate=True)).decode("ascii")
            save(intent,b'{"scope":"fixture-21","state":"started"}')
            def pub(role):
                return subprocess.run(["openssl","pkey","-in",str(self.admin/(role+"-signing.pem")),"-pubout"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,check=True).stdout.decode("ascii")
            bootstrap_reader(self.client,token,pub("lease"),"portal-credential-pilot","portal-credential-pilot")
            bootstrap_services(self.client,token,{r:pub(r) for r in ROLES})
            self.client.put("auth/token/revoke-self",token,{})
            self.client.request("sys/mounts",token,expected=(403,))
            save(self.done,b'{"scope":"fixture-21","bootstrap":"complete","root":"retired"}')
            return "INITIALIZED"
