"""Independent short-lived OpenBao JWT identities for service operations.
No persistent service bearer or automatic root login. Each role has its own key
and auth mount; a stolen issuer key cannot authenticate as revoker or snapshot.
"""
import base64
import contextlib
import json
import os
import stat
import subprocess
import time
from provision import check

ROLES = ("issuer", "revoker", "snapshot")
ISSUER = "credential-service-v1"
AUDIENCE = "openbao-credential-service"
TTL = 180

def enc(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")

class ServiceIdentity:
    def __init__(self, client, role, key, *, clock=time.time):
        check(role in ROLES)
        self.client, self.role, self.key, self.clock = client, role, key, clock

    @contextlib.contextmanager
    def token(self):
        now = int(self.clock())
        header = enc(b'{"alg":"RS256","typ":"JWT"}')
        payload = enc(json.dumps({"iss":ISSUER,"aud":AUDIENCE,"sub":self.role,
                                  "iat":now,"exp":now+30},separators=(",",":")).encode("ascii"))
        message = header+b"."+payload
        fd = os.open(self.key, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            s=os.fstat(fd)
            check(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid()
                  and not s.st_mode&0o077 and 0<s.st_size<=65536)
            signed=subprocess.run(["openssl","dgst","-sha256","-sign","/proc/self/fd/"+str(fd)],
                                  input=message,capture_output=True,timeout=5,pass_fds=(fd,))
            check(signed.returncode==0 and signed.stdout)
        finally:
            os.close(fd)
        jwt=(message+b"."+enc(signed.stdout)).decode("ascii")
        auth=self.client.put("auth/credential-service-"+self.role+"/login",None,
                             {"role":self.role,"jwt":jwt})["auth"]
        token=auth.get("client_token")
        check(isinstance(token,str) and 0<len(token)<=4096)
        try:
            check(type(auth["lease_duration"]) is int and 0<auth["lease_duration"]<=TTL
                  and set(auth["policies"])=={"credential-service-"+self.role})
            yield token
        finally:
            # No refresh/reuse of an old token; bounded TTL even if retirement fails.
            self.client.put("auth/token/revoke-self",token,{})

@contextlib.contextmanager
def service_token(identity):
    if isinstance(identity,ServiceIdentity):
        with identity.token() as token:
            yield token
    else:
        # Legacy opt-in path remains unchanged.
        check(isinstance(identity,str) and bool(identity))
        yield identity
