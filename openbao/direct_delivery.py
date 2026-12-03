"""Direct mTLS consumer adapter. Never expose bearer values in receipts."""
import json
import ssl
import urllib.parse
import urllib.request
from provision import check, digest
from runtime import NoRedirect


class DirectDelivery:
    def __init__(self, origin, ca, cert, key):
        u = urllib.parse.urlsplit(origin)
        check(u.scheme == "https" and u.hostname and u.path in ("", "/")
              and not (u.username or u.password or u.query or u.fragment))
        self.url = origin.rstrip("/") + "/v1/direct-consumer"
        tls = ssl.create_default_context(cafile=str(ca))
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(cert, key)
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                               urllib.request.HTTPSHandler(context=tls))

    @staticmethod
    def receipt(meta):
        check(meta["consumer"] == "portal-direct")
        return {"lease_id": meta["lease_id"], "credential_id": meta["lease_id"][:16],
                "state": "direct_consumer_verified"}

    def _call(self, operation, meta, **extra):
        self.receipt(meta)
        body = {"operation": operation, "lease_id": meta["lease_id"],
                "token_hash": meta["token_hash"], "expires_at": meta["expires_at"], **extra}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("ascii"),
                                     headers={"Content-Type": "application/json"})
        try:
            with self.http.open(req, timeout=15) as response:
                raw = response.read(4097)
                check(response.status == 200 and len(raw) <= 4096)
            value = json.loads(raw)
            check(isinstance(value, dict))
            return value
        except Exception:
            raise RuntimeError("DIRECT_CONSUMER_RECONCILE") from None

    def provision(self, meta, token):
        check(digest(token) == meta["token_hash"])
        check(self._call("deliver", meta, bearer=token) == self.receipt(meta))
        return self.receipt(meta)

    def reconcile(self, meta):
        check(self._call("inspect", meta) == self.receipt(meta))
        return self.receipt(meta)

    def probe(self, meta, mode):
        check(mode in ("used", "denied"))
        return self._call(mode, meta) == {"observation": mode}

    def revoke(self, meta, receipt, destination_denied):
        check(destination_denied is True and receipt == self.receipt(meta))
        result = self._call("remove", meta)
        check(result == {"state": "consumer_absent"})
        return result
