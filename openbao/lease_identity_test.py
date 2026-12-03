"""Check JWT role and exact lease ACL on disposable OpenBao."""

import subprocess
import tempfile
from pathlib import Path

from bootstrap_credentials import configure as bootstrap
from lease_identity import LeaseIdentity
from provision import Request, issue, path_for, retrieve
from runtime import Client, configure, init, start, stop, tls, unseal


def qualify(root):
    cert = root / "tls"
    tls(cert)
    client = Client(18530, cert)
    process = start(configure(root / "raft", cert, 18530), client)
    try:
        admin, shares = init(client)
        unseal(client, shares)
        signing_key = cert / "key.pem"
        public_key = subprocess.check_output(["openssl", "pkey", "-in", str(signing_key), "-pubout"], text=True)
        issuer = "portal-disposable"
        audience = "openbao-lease"
        bootstrap(client, admin, public_key, issuer, audience, service="synthetic")
        bootstrap(client, admin, public_key, issuer, audience, service="synthetic")
        role = client.request("auth/credential-backup/role/snapshot/role-id", admin)["data"]["role_id"]
        secret = client.put("auth/credential-backup/role/snapshot/secret-id", admin, {})["data"]["secret_id"]
        backup = client.put("auth/credential-backup/login", None, {"role_id": role, "secret_id": secret})["auth"]
        assert backup["lease_duration"] <= 180
        snapshot_token = backup["client_token"]
        assert client.request("sys/storage/raft/snapshot", snapshot_token, raw=True).startswith(b"\x1f\x8b")
        request = Request("synthetic", "worker", "fixture", 120)
        meta = issue(client, admin, request)
        other = issue(client, admin, request)
        identities = LeaseIdentity(client, signing_key, issuer, audience, service="synthetic")
        token = identities.reader(meta)
        assert len(retrieve(client, token, meta, request.consumer)) == 64
        foreign = path_for(request.service, other["lease_id"])
        client.request("provision/data/" + foreign, token, expected=(403,))
        client.put("provision/destroy/" + foreign, token, {"versions": [1]}, expected=(403,))
        assert identities.retire(meta)
        own = path_for(request.service, meta["lease_id"])
        client.request("provision/data/" + own, snapshot_token, expected=(403,))
        client.put("auth/token/revoke-self", snapshot_token, {})
        client.request("sys/storage/raft/snapshot", snapshot_token, expected=(403,))
        client.request("provision/data/" + own, token, expected=(403,))
    finally:
        stop(process)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        qualify(Path(tmp))
    print("LEASE_IDENTITY_AND_SNAPSHOT_ROLE_OPENBAO=PASS")
