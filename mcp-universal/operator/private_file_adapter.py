"""Concrete private file source/sink adapters for supported services.

Only instantiated by a service from its protected local profile registry using
already verified directory descriptors. No MCP-supplied filesystem path or
network endpoint. The consumer owns the storage and must use the same lock for
ALL writes. For existing apps whose secrets live in Supervisor options, a
separate native consumer adapter is required; do not silently replace options.
"""
import fcntl,hmac,os,re,secrets,stat,threading
from dataclasses import dataclass
from contextlib import contextmanager
from owner_operations import sha,require,DecisionError
from service_transfer import MAX_SECRET,TransferProfile,seal,valid_secret

NAME=re.compile(r'[A-Za-z.][A-Za-z0-9._-]{0,95}\Z')
ABSENT=sha({'state':'absent'})

@dataclass(frozen=True)
class FileSlot:
    reference: str
    name: str
    trailing_newline: bool = False
    def __post_init__(self):
        require(isinstance(self.reference,str) and NAME.fullmatch(self.reference),'reference_invalid')
        require(isinstance(self.name,str) and NAME.fullmatch(self.name) and self.name not in ('.','..','owner-operations.sqlite3','owner-operations.lock','.service-transfer.lock') and not self.name.startswith(('.transfer-','.owner-')),'file_name_invalid')
        require(type(self.trailing_newline) is bool,'file_format_invalid')

class Directory:
    def __init__(self,dir_fd,uid):
        self.fd=os.dup(dir_fd);self.uid=uid
        try:
            s=os.fstat(self.fd)
            require(stat.S_ISDIR(s.st_mode) and s.st_uid==uid and stat.S_IMODE(s.st_mode)==0o700,'directory_invalid')
        except Exception:os.close(self.fd);raise
        self.mutex=threading.RLock()
    def close(self):os.close(self.fd)
    def _open(self,name):
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=self.fd)
        try:
            s=os.fstat(fd)
            require(stat.S_ISREG(s.st_mode) and s.st_uid==self.uid and s.st_nlink==1 and stat.S_IMODE(s.st_mode) in (0o400,0o600) and 0<s.st_size<=MAX_SECRET+1,'file_identity_invalid')
            return fd,s
        except Exception:os.close(fd);raise
    @staticmethod
    def _revision(s):
        # Metadata, not a hash of the credential value (which could be weak).
        return sha({'state':'present','dev':s.st_dev,'ino':s.st_ino,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'size':s.st_size,'mode':stat.S_IMODE(s.st_mode)})
    def revision(self,slot):
        try:fd,s=self._open(slot.name)
        except FileNotFoundError:return ABSENT
        os.close(fd);return self._revision(s)
    def read(self,slot):
        fd,s=self._open(slot.name)
        with os.fdopen(fd,'rb') as f:
            value=f.read(MAX_SECRET+2);after=os.fstat(f.fileno())
            require(self._revision(s)==self._revision(after) and len(value)==s.st_size,'source_changed')
            if slot.trailing_newline:
                require(value.endswith(b"\n"),"source_format_invalid");value=value[:-1]
            return valid_secret(value)
    @contextmanager
    def write_lock(self):
        # All writes within this dedicated private slot directory must adhere
        # to the same lock. Owner/operator remains the trusted local authority.
        with self.mutex:
            fd=os.open('.service-transfer.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=self.fd)
            try:
                s=os.fstat(fd);require(stat.S_ISREG(s.st_mode) and s.st_uid==self.uid and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,'lock_identity_invalid')
                fcntl.flock(fd,fcntl.LOCK_EX)
                yield
            finally:os.close(fd)
    def write(self,slot,expected,mode,value):
        valid_secret(value)
        with self.write_lock():
            require(self.revision(slot)==expected,'destination_changed')
            require((mode=='initial' and expected==ABSENT) or (mode=='rotate' and expected!=ABSENT),'write_mode_invalid')
            name='.transfer-'+secrets.token_hex(16)
            fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self.fd)
            try:
                with os.fdopen(fd,'wb') as f:
                    f.write(value+(b"\n" if slot.trailing_newline else b""));f.flush();os.fsync(f.fileno())
                require(self.revision(slot)==expected,'destination_changed')
                if mode=='initial':
                    # Hard-link atomically fails if another file appeared.
                    os.link(name,slot.name,src_dir_fd=self.fd,dst_dir_fd=self.fd,follow_symlinks=False);os.unlink(name,dir_fd=self.fd)
                else:os.replace(name,slot.name,src_dir_fd=self.fd,dst_dir_fd=self.fd)
                os.fsync(self.fd)
                return hmac.compare_digest(self.read(slot),value)
            finally:
                try:os.unlink(name,dir_fd=self.fd)
                except FileNotFoundError:pass

class PrivateFileSource:
    """Local source endpoint; authenticated transport is still mandatory."""
    def __init__(self,directory,slot,peer,local_profile_revision,authorized):
        self.directory=directory;self.slot=slot;self.peer=peer;self.rev=local_profile_revision;self.authorized=authorized
    def check_profile(self,profile):
        return (isinstance(profile,TransferProfile) and profile.source_peer==self.peer and profile.source_reference==self.slot.reference and profile.source_revision==self.rev and self.authorized() is True)
    def seal(self,profile,challenge):
        require(self.check_profile(profile),'source_not_authorized')
        # Source value never exits in plaintext; recipient key belongs to the
        # private coordinator, never supplied as an MCP argument.
        secret=self.directory.read(self.slot)
        try:return seal(profile,challenge,secret)
        finally:del secret

class PrivateFileRecipient:
    """Consumer-owned per-service secret file. Not Supervisor options."""
    def __init__(self,directory,slot,peer,app,field,authorized,healthy):
        self.directory=directory;self.slot=slot;self.peer=peer;self.app=app;self.field=field;self.authorized=authorized;self.healthy=healthy
    def check_profile(self,profile):
        return (isinstance(profile,TransferProfile) and profile.recipient_peer==self.peer and profile.recipient_app==self.app and profile.recipient_field==self.field and self.authorized() is True)
    def revision(self,profile,mode):
        require(self.check_profile(profile),'recipient_not_authorized')
        rev=self.directory.revision(self.slot)
        require((mode=='initial' and rev==ABSENT) or (mode=='rotate' and rev!=ABSENT),'write_mode_invalid')
        return rev
    def apply(self,profile,expected,mode,secret):
        require(self.check_profile(profile),'recipient_not_authorized')
        return self.directory.write(self.slot,expected,mode,secret)
    def verify(self,profile,secret):
        require(self.check_profile(profile),'recipient_not_authorized')
        return hmac.compare_digest(self.directory.read(self.slot),secret) and self.healthy() is True
