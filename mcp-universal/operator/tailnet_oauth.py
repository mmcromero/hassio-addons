"""Tailscale OAuth credential handling inside the isolated operator process.

No token or secret is returned to MCP, logged, or accepted from an agent.
OAuth requests use precisely the provider-mandated policy scope dependencies.
The persisted client credential must be writable only by the owner-operated
credential provisioning path, readable only by the dedicated process UID.
"""
import json, os, re, stat, threading, time
from pathlib import Path
import httpx
from owner_operations import DecisionError,require
from tailnet_api import TOKEN,TAILNET

URL='https://api.tailscale.com/api/v2/oauth/token'
SCOPES=frozenset(('policy_file','devices:core:read','devices:posture_attributes'))
# Provider UI automatically selects the read variants of the two Write scopes.
SCOPE_CLOSURE=SCOPES|{'policy_file:read','devices:posture_attributes:read'}
MAX=8192
CLIENT_ID=re.compile(r'[A-Za-z0-9._-]{8,128}\Z')
CLIENT_SECRET=re.compile(r'[A-Za-z0-9._~+/-]{24,2048}={0,2}\Z')

def _unique(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'credential_invalid')
        result[key]=value
    return result

def parse_credentials(raw):
    try:
        require(type(raw) is bytes and 0<len(raw)<=MAX,'credential_invalid')
        d=json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
        require(type(d) is dict and set(d)=={'client_id','client_secret','tailnet'},'credential_invalid')
        require(type(d['client_id']) is str and CLIENT_ID.fullmatch(d['client_id'])
                and type(d['client_secret']) is str and CLIENT_SECRET.fullmatch(d['client_secret'])
                and type(d['tailnet']) is str and TAILNET.fullmatch(d['tailnet']),'credential_invalid')
        return d
    except Exception:raise DecisionError('tailnet_credential_invalid') from None

class CredentialFile:
    name='tailscale-policy-oauth.json'
    def __init__(self,directory,uid):
        self.uid=uid;self.fd=os.open(Path(directory),os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
        try:
            s=os.fstat(self.fd)
            require(s.st_uid==uid and stat.S_IMODE(s.st_mode)==0o700,'credential_directory_invalid')
        except Exception:os.close(self.fd);raise
    def close(self):os.close(self.fd)
    def read(self):
        try:
            fd=os.open(self.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=self.fd)
            with os.fdopen(fd,'rb') as f:
                s=os.fstat(f.fileno())
                require(stat.S_ISREG(s.st_mode) and s.st_uid==self.uid and s.st_nlink==1 and stat.S_IMODE(s.st_mode) in (0o400,0o600)
                        and 0<s.st_size<=MAX,'credential_identity_invalid')
                raw=f.read(MAX+1);after=os.fstat(f.fileno())
                require(len(raw)==s.st_size and after.st_mtime_ns==s.st_mtime_ns and after.st_ctime_ns==s.st_ctime_ns,'credential_changed')
            return parse_credentials(raw),(s.st_dev,s.st_ino,s.st_mtime_ns,s.st_ctime_ns)
        except Exception:raise DecisionError('tailnet_credential_unavailable') from None

class OAuthProvider:
    def __init__(self,credentials,*,transport=None,clock=time.monotonic):
        self.credentials=credentials;self._clock=clock;self._mutex=threading.Lock()
        self._client=httpx.Client(verify=True,follow_redirects=False,trust_env=False,
            timeout=httpx.Timeout(15,connect=5),transport=transport)
        self._token=None;self._expiry=0;self._revision=None
    def close(self):
        with self._mutex:self._token=None;self._client.close()
    def __call__(self):
        with self._mutex:
            d,rev=self.credentials.read()
            now=self._clock()
            if self._token and self._revision==rev and now<self._expiry:return self._token
            self._token=None
            try:
                with self._client.stream('POST',URL,data={'grant_type':'client_credentials','client_id':d['client_id'],
                    'client_secret':d['client_secret'],'scope':' '.join(sorted(SCOPES))},headers={'Accept':'application/json'}) as r:
                    require(r.status_code==200,'oauth_unavailable')
                    raw=bytearray()
                    for chunk in r.iter_bytes():
                        require(len(raw)+len(chunk)<=MAX,'oauth_response_invalid')
                        raw.extend(chunk)
                result=json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
                token=result.get('access_token');ttl=result.get('expires_in');scope=result.get('scope')
                require(type(token) is str and TOKEN.fullmatch(token) and str(result.get('token_type','')).casefold()=='bearer'
                        and type(ttl) is int and 120<=ttl<=3600 and type(scope) is str and SCOPES<=frozenset(scope.split())<=SCOPE_CLOSURE,'oauth_response_invalid')
                self._token=token;self._expiry=now+ttl-60;self._revision=rev
                return token
            except Exception:raise DecisionError('tailnet_oauth_unavailable') from None

class CredentialManager:
    """Admin-only provisioning; validate native READ before persisting.
    No output carries the client ID, secret, bearer, or raw ACL.
    """
    def __init__(self,directory,uid,*,oauth_transport=None,api_transport=None):
        self.file=CredentialFile(directory,uid)
        self._oauth_transport=oauth_transport;self._api_transport=api_transport
        self.provider=OAuthProvider(self.file,transport=oauth_transport)
        self._lock=threading.RLock()
    def close(self):self.provider.close();self.file.close()
    def status(self):
        try:self.file.read();return {'status':'configured'}
        except DecisionError:return {'status':'unavailable'}
    def configure(self,owner,payload):
        from owner_operations import RID
        from tailnet_api import TailnetAPI
        require(type(owner) is str and RID.fullmatch(owner),'owner_identity_invalid')
        # This function is only called via authenticated owner form/RPC.
        try:
            raw=json.dumps(payload,separators=(',',':'),ensure_ascii=True).encode()
            proposed=parse_credentials(raw)
        except Exception:raise DecisionError('tailnet_credential_invalid') from None
        with self._lock:
            try:
                # Once the tailnet is selected, rotating the credential cannot
                # silently switch networks and reuse old approval receipts.
                try:old,_=self.file.read()
                except DecisionError:
                    try:os.stat(self.file.name,dir_fd=self.file.fd,follow_symlinks=False)
                    except FileNotFoundError:old=None
                    else:raise DecisionError('credential_existing_invalid')
                require(old is None or old['tailnet']==proposed['tailnet'],'tailnet_change_requires_operator')
                class Candidate:
                    def read(self):return proposed,'candidate'
                candidate=OAuthProvider(Candidate(),transport=self._oauth_transport)
                api=TailnetAPI(proposed['tailnet'],candidate,transport=self._api_transport)
                try:api.get() # native authenticated read only
                finally:api.close();candidate.close()
                tmp='.credential-'+os.urandom(16).hex()
                fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=self.file.fd)
                try:
                    with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
                    if old is None:
                        os.link(tmp,self.file.name,src_dir_fd=self.file.fd,dst_dir_fd=self.file.fd,follow_symlinks=False)
                        os.unlink(tmp,dir_fd=self.file.fd)
                    else:os.replace(tmp,self.file.name,src_dir_fd=self.file.fd,dst_dir_fd=self.file.fd)
                    os.fsync(self.file.fd)
                    saved,_=self.file.read()
                    require(saved==proposed,'credential_write_unconfirmed')
                finally:
                    try:os.unlink(tmp,dir_fd=self.file.fd)
                    except FileNotFoundError:pass
                return {'status':'configured','read_verified':True}
            except Exception:raise DecisionError('tailnet_credential_not_saved') from None
    def _call(self,method,*args):
        from tailnet_api import TailnetAPI
        with self._lock:
            d,_=self.file.read()
            api=TailnetAPI(d['tailnet'],self.provider,transport=self._api_transport)
            try:return getattr(api,method)(*args)
            finally:api.close()
    def get(self):return self._call('get')
    def validate(self,raw):return self._call('validate',raw)
    def compare_and_set(self,raw,etag):return self._call('compare_and_set',raw,etag)
