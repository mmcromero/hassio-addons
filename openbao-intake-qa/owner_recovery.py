"""Single-owner protected recovery ceremony for an uninitialized coffer.
Private OpenPGP key is delivered only to the authenticated local owner, before init.
Temporary GPG keyrings live on tmpfs. Never emit recovery material in logs.
"""
import base64,contextlib,hashlib,json,os,stat,subprocess,tempfile
from pathlib import Path
from provision import check
from init_custody import initialize,primary_key_digest,validate_ciphertext
from runtime import Failure,unseal
from bootstrap_credentials import configure as bootstrap_reader
from bootstrap_service_identities import configure as bootstrap_services,verify as verify_services,ROLES


class RecoveryError(ValueError):
    pass

def private_dir(p):
    s=p.lstat()
    check(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077)
def read(p,limit=131072):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno());check(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077 and 0<s.st_size<=limit)
        data=f.read(limit+1);check(len(data)==s.st_size);return data
def save(p,data):
    fd,name=tempfile.mkstemp(prefix=".owner-",dir=p.parent)
    tmp=Path(name)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp,p,follow_symlinks=False)
        sync_dir(p.parent)
    finally:
        tmp.unlink()


def sync_dir(path):
    d=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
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
        self.public=self.dir/"owner-public.pgp"
        self.staged=self.dir/"owner-download-pending.pgp"
        self.custody=self.dir/"custody"
        self.done=self.dir/"bootstrap-complete.json"
        self.bootstrap=self.dir/"bootstrap-intent.json"
        self.configured=self.dir/"bootstrap-configured.json"
        self.bundle=self.custody/"custody.json"
        self.pending=self.custody/".custody-pending.json"

    def readiness(self, *, active):
        try:
            health=self.client.request("sys/health",expected=(200,429,472,473,474,501,503))
            if active:
                leader=self.client.request("sys/leader")
                if leader.get("is_self") is not True or health.get("standby") is not False:
                    raise RecoveryError("RAFT_LEADER_UNAVAILABLE")
            return health
        except (OSError, Failure, ValueError) as exc:
            if isinstance(exc,RecoveryError):
                raise
            raise RecoveryError("STORAGE_UNAVAILABLE") from None

    def state(self):
        if self.custody.exists():
            private_dir(self.custody)
        try:
            init=self.client.request("sys/init")["initialized"]
            seal_status=self.client.request("sys/seal-status")
            sealed=seal_status["sealed"]
            check(type(init) is bool and type(sealed) is bool)
        except (OSError, Failure, KeyError, ValueError):
            raise RecoveryError("STORAGE_UNAVAILABLE") from None
        intent=self.custody/"initialization-intent.json"
        prepared=self.public.exists()
        complete=self.done.exists()
        envelope=self.bundle.exists() or self.pending.exists()
        ambiguous=(self.custody/"initialization-dispatched.json").exists()
        if intent.exists() and not ambiguous:
            try:
                ambiguous=json.loads(read(intent)).get("version")!=2
            except (OSError, ValueError, AttributeError):
                ambiguous=True
        if init and (not envelope or not prepared):
            phase="RECOVERY_REQUIRED"
        elif not init and (ambiguous or envelope or complete):
            phase="INIT_UNCONFIRMED"
        elif init and sealed:
            phase="INITIALIZED_SEALED"
        elif init and complete:
            phase="BOOTSTRAP_COMPLETE"
        elif init and self.bootstrap.exists():
            phase="BOOTSTRAP_PARTIAL"
        elif init:
            phase="INITIALIZED_UNSEALED"
        elif intent.exists():
            phase="INIT_PREPARED"
        elif prepared:
            phase="RECOVERY_PREPARED"
        elif self.staged.exists():
            phase="DOWNLOAD_PENDING"
        else:
            phase="NOT_PREPARED"
        return {"phase":phase,"initialized":init,"sealed":sealed,"prepared":prepared,
                "complete":complete,"intent":intent.exists(),
                "seal_migration":seal_status.get("migration") is True,
                "auto_unseal":seal_status.get("type") == "static" and not sealed}

    def generate(self, *, replace=False):
        state=self.state()
        permitted=state["phase"]=="NOT_PREPARED" or (replace and state["phase"]=="DOWNLOAD_PENDING")
        if not permitted:
            raise RecoveryError("DOWNLOAD_NOT_AVAILABLE")
        with keyring() as home:
            name="OpenBao Owner <owner@example.invalid>"
            gpg(home,"--quick-generate-key",name,"rsa3072","encr","0")
            public=gpg(home,"--export",name)
            private=gpg(home,"--armor","--export-secret-keys",name)
            check(0<len(private)<=65536 and gpg(home,"--list-secret-keys","--with-colons").count(b"sec:")==1)
            if replace:
                with tempfile.TemporaryDirectory(prefix=".download-",dir=self.dir) as stage:
                    path=Path(stage)/"public.pgp"
                    save(path,public)
                    os.replace(path,self.staged)
                    sync_dir(self.dir)
            else:
                save(self.staged,public)
            return private

    def open_key(self,home,raw,expected):
        try:
            check(isinstance(raw,bytes) and 0<len(raw)<=65536)
            gpg(home,"--import",data=raw)
            public=gpg(home,"--export")
            digest=primary_key_digest(public)
            check(gpg(home,"--list-keys","--with-colons").count(b"pub:")==1)
            check(gpg(home,"--list-secret-keys","--with-colons").count(b"sec:")==1)
        except (subprocess.SubprocessError, ValueError):
            raise RecoveryError("RECOVERY_FILE_INVALID") from None
        if digest!=primary_key_digest(read(expected)):
            raise RecoveryError("RECOVERY_IDENTITY_MISMATCH")
        try:
            probe=os.urandom(32)
            encrypted=gpg(home,"--trust-model","always","--recipient","owner@example.invalid",
                          "--encrypt",data=probe)
            check(gpg(home,"--decrypt",data=encrypted)==probe)
        except (subprocess.SubprocessError, ValueError):
            raise RecoveryError("RECOVERY_FILE_INVALID") from None

    def confirm(self,raw):
        if self.state()["phase"]!="DOWNLOAD_PENDING":
            raise RecoveryError("DOWNLOAD_NOT_AVAILABLE")
        with keyring() as home:
            self.open_key(home,raw,self.staged)
            save(self.public,read(self.staged))
            self.staged.unlink()
            sync_dir(self.dir)

    def custody_material(self,home):
        path=self.bundle if self.bundle.exists() else self.pending
        try:
            env=json.loads(read(path))
            check(set(env)=={"shares","initial_root_token"} and len(env["shares"])==1)
            share=gpg(home,"--decrypt",data=base64.b64decode(validate_ciphertext(env["shares"][0]))).decode("ascii")
            root=gpg(home,"--decrypt",data=base64.b64decode(validate_ciphertext(env["initial_root_token"]))).decode("ascii")
            check(bool(share) and bool(root))
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            raise RecoveryError("CUSTODY_UNAVAILABLE") from None
        if path==self.pending:
            os.replace(self.pending,self.bundle)
            sync_dir(self.custody)
        return share,root

    def custody_share(self, home):
        """Read only the Shamir share; promote an interrupted pending envelope safely."""
        path = self.bundle if self.bundle.exists() else self.pending
        try:
            envelope = json.loads(read(path))
            check(set(envelope) == {"shares", "initial_root_token"} and len(envelope["shares"]) == 1)
            share = gpg(home, "--decrypt", data=base64.b64decode(validate_ciphertext(envelope["shares"][0])))
            check(0 < len(share) <= 256)
            if path == self.pending:
                os.replace(self.pending, self.bundle)
                sync_dir(self.custody)
            return share.decode("ascii")
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            raise RecoveryError("CUSTODY_UNAVAILABLE") from None

    def unseal_only(self, raw):
        """Unseal an initialized vault without reading root token or bootstrapping pilot #21."""
        with keyring() as home:
            state = self.state()
            if state["phase"] in ("RECOVERY_REQUIRED", "INIT_UNCONFIRMED"):
                raise RecoveryError(state["phase"])
            if not state["initialized"] or not state["prepared"]:
                raise RecoveryError("UNSEAL_NOT_AVAILABLE")
            self.open_key(home, raw, self.public)
            share = self.custody_share(home)
            try:
                seal_status = self.client.request("sys/seal-status")
                sealed = seal_status["sealed"]
                migrate = seal_status.get("migration", False)
                check(type(sealed) is bool and type(migrate) is bool)
                if migrate:
                    check(seal_status.get("initialized") is True and sealed is True)
            except (OSError, Failure, KeyError, ValueError):
                raise RecoveryError("STORAGE_UNAVAILABLE") from None
            if sealed:
                try:
                    if migrate:
                        unseal(self.client, [share], migrate=True)
                    else:
                        unseal(self.client, [share])
                except (OSError, Failure, ValueError) as exc:
                    if migrate:
                        stage = str(exc) if isinstance(exc, Failure) else type(exc).__name__
                        # Runtime migration errors are sanitized fixed identifiers.
                        if all(c.isalnum() or c == "_" for c in stage) and len(stage) <= 140:
                            print("OPENBAO_LOCAL_AUTO_UNSEAL=" + stage, flush=True)
                    try:
                        if self.client.request("sys/seal-status")["sealed"] is False:
                            self.readiness(active=True)
                    except (OSError, Failure, KeyError, ValueError):
                        pass
                    raise RecoveryError("UNSEAL_INCOMPLETE") from None
            self.readiness(active=True)
            if migrate:
                return "LOCAL_AUTO_UNSEAL_MIGRATED"
            return "UNSEALED_ONLY"

    def root_active(self,token):
        # A healthy active node may return 403 for a retired token. Transport,
        # redirect, sealed or standby replies are never proof of revocation.
        self.readiness(active=True)
        status,value=self.client.request("auth/token/lookup-self",token,expected=(200,403),
                                         with_status=True)
        if status==403:
            return False
        check(isinstance(value.get("data"),dict) and "root" in value["data"].get("policies",[]))
        return True

    def activate(self,raw,*,preflight=None):
        with keyring() as home:
            state=self.state()
            if state["phase"] in ("RECOVERY_REQUIRED","INIT_UNCONFIRMED"):
                raise RecoveryError(state["phase"])
            if not state["prepared"]:
                raise RecoveryError("DOWNLOAD_NOT_CONFIRMED")
            self.open_key(home,raw,self.public)
            if not state["initialized"]:
                if preflight is not None:
                    preflight()
                self.readiness(active=False)
                self.custody.mkdir(mode=0o700,exist_ok=True)
                sync_dir(self.dir)
                try:
                    initialize(self.client,self.custody,[self.public],self.public,1,single_owner=True)
                except (OSError, Failure, ValueError, KeyError):
                    raise RecoveryError("INIT_INTERRUPTED") from None
            share,token=self.custody_material(home)
            if self.client.request("sys/seal-status")["sealed"]:
                try:
                    unseal(self.client,[share])
                except (OSError, Failure, ValueError):
                    if self.client.request("sys/seal-status")["sealed"] is False:
                        self.readiness(active=True)
                    raise RecoveryError("UNSEAL_INCOMPLETE") from None
            self.readiness(active=True)
            if self.done.exists():return "UNSEALED"
            def pub(role):
                return subprocess.run(["openssl","pkey","-in",str(self.admin/(role+"-signing.pem")),"-pubout"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,check=True).stdout.decode("ascii")
            keys={r:pub(r) for r in ("lease",*ROLES)}
            receipt={"scope":"fixture-21","identity_sha256":{r:hashlib.sha256(k.encode("ascii")).hexdigest() for r,k in keys.items()}}
            if not self.bootstrap.exists():
                save(self.bootstrap,json.dumps(receipt).encode("ascii"))
            else:
                prior=json.loads(read(self.bootstrap))
                if prior not in (receipt,{"scope":"fixture-21","state":"started"}):
                    raise RecoveryError("BOOTSTRAP_IDENTITY_MISMATCH")
            active=self.root_active(token)
            if self.configured.exists():
                check(json.loads(read(self.configured))==receipt)
            elif active:
                lease=keys.pop("lease")
                bootstrap_reader(self.client,token,lease,"portal-credential-pilot","portal-credential-pilot")
                bootstrap_services(self.client,token,keys,resume=True)
                verify_services(self.client,token,keys)
                save(self.configured,json.dumps(receipt).encode("ascii"))
            else:
                raise RecoveryError("ROOT_RETIRED_WITHOUT_RECEIPT")
            if active:
                try:
                    self.client.put("auth/token/revoke-self",token,{})
                except (OSError, Failure, ValueError):
                    # The operation can succeed even if its response is lost.
                    pass
                if self.root_active(token):
                    raise RecoveryError("BOOTSTRAP_ROOT_ACTIVE")
            save(self.done,b'{"scope":"fixture-21","bootstrap":"complete","root":"retired"}')
            return "INITIALIZED"
