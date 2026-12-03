"""Issue short-lived per-lease tokens through an already provisioned OpenBao JWT role."""

import base64
import json
import subprocess
import time

from provision import check, path_for


def _base64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


class LeaseIdentity:
    """The JWT role maps its subject alias to the exact lease path in ACL policy."""

    def __init__(self, client, signing_key, issuer, audience, *, service, mount="credential-lease"):
        path_for(mount, "0" * 32)
        self.client = client
        self.signing_key = signing_key
        self.issuer = issuer
        self.audience = audience
        self.mount = mount
        path_for(service, "0" * 32)
        self.service = service
        self.tokens = {}

    def _login(self, meta, subject):
        now = int(time.time())
        expires = min(now + 30, meta["expires_at"] // 1000)
        check(expires > now)
        claims = {"iss": self.issuer, "aud": self.audience, "sub": meta["lease_id"], "iat": now, "exp": expires}
        header = _base64url(b'{"alg":"RS256","typ":"JWT"}')
        payload = _base64url(json.dumps(claims, separators=(",", ":")).encode("ascii"))
        message = header + b"." + payload
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(self.signing_key)],
            input=message, capture_output=True, timeout=5, check=False,
        )
        check(result.returncode == 0 and result.stdout)
        jwt = (message + b"." + _base64url(result.stdout)).decode("ascii")
        auth = self.client.put(f"auth/{self.mount}/login", None, {"role": "reader", "jwt": jwt})["auth"]
        check(type(auth["lease_duration"]) is int and 0 < auth["lease_duration"] <= 60)
        token = auth["client_token"]
        self.tokens[subject] = (token, now + auth["lease_duration"])
        return token

    def reader(self, meta):
        check(meta["service"] == self.service)
        subject = path_for(self.service, meta["lease_id"])
        existing = self.tokens.get(subject)
        if existing and existing[1] > time.time() + 5:
            return existing[0]
        # Revoke even a nearly expired token before replacing it.
        if existing:
            self.revoke(meta)
        return self._login(meta, subject)

    def revoke(self, meta):
        check(meta["service"] == self.service)
        subject = path_for(self.service, meta["lease_id"])
        existing = self.tokens.get(subject)
        if existing is not None:
            if existing[1] > time.time():
                self.client.put("auth/token/revoke-self", existing[0], {})
            self.tokens.pop(subject, None)
        return True

    def retire(self, meta):
        """After delivery, release the short-lived reader immediately."""
        return self.revoke(meta)
