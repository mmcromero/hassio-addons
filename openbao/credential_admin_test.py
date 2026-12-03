"""Drive the administrative boundary against disposable OpenBao and synthetic consumers."""

import base64
import hashlib
import hmac
import json
import os
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from credential_admin import CredentialAdmin, create_server
from credential_journal import CredentialJournal
from credential_lifecycle import Contract, Lifecycle
from credential_lifecycle_test import Destination, SyntheticDelivery
from portal_grants import PortalGrants
from provision import Request, digest, path_for
from runtime import Client, configure, init, start, stop, tls, unseal


def qualify(directory):
    cert = directory / "tls"
    tls(cert)
    client = Client(18520, cert)
    proc = start(configure(directory / "bao", cert, 18520), client)
    try:
        root, shares = init(client)
        unseal(client, shares)
        client.put("sys/mounts/provision", root, {"type": "kv", "options": {"version": "2"}})

        def token(name, policy):
            client.put("sys/policies/acl/" + name, root, {"policy": policy})
            return client.put("auth/token/create", root, {
                "policies": [name], "no_default_policy": True, "ttl": "180s",
            })["auth"]["client_token"]

        issuer = token("admin-issuer", '\n'.join(
            f'path "provision/{kind}/services/{service}/+" {{ capabilities = ["create","update"] }}'
            for kind in ("metadata", "data") for service in ("portal-kanban-mcp", "synthetic")
        ))
        readers = {}

        def reader(meta):
            lease = meta["lease_id"]
            if lease not in readers:
                path = path_for(meta["service"], lease)
                readers[lease] = token("lease-" + lease, f'path "provision/data/{path}" {{ capabilities = ["read"] }}')
            return readers[lease]

        def revoke_reader(meta):
            reader_token = readers.pop(meta["lease_id"], None)
            if reader_token is not None:
                client.put("auth/token/revoke", root, {"token": reader_token})
            return True

        revoker = token("admin-revoker", '\n'.join(
            f'path "provision/destroy/services/{service}/+" {{ capabilities = ["update"] }}'
            for service in ("portal-kanban-mcp", "synthetic")
        ))
        events, storage = [], {}
        delivery = SyntheticDelivery(events, storage)
        journal = CredentialJournal(directory)
        lifecycle = Lifecycle(client, issuer, revoker, reader, revoke_reader, journal)
        grant_store = PortalGrants(directory, "fixture-21",
                                   lambda meta: not authenticates(meta))
        pilot = grant_store.contract(delivery, 120)
        other = Contract(Request("synthetic", "worker", "local", 120),
                         Destination(events), delivery, "synthetic-worker", ("read",))

        def authenticates(meta):
            bearer = storage.get(meta["lease_id"])
            if bearer is None:
                return False
            return any(hmac.compare_digest(digest(bearer), entry["tokenHash"])
                       for entry in json.loads(grant_store.path.read_text())["grants"])

        ca = cert / "cert.pem"
        pem = ssl.PEM_cert_to_DER_cert(ca.read_text())
        fingerprint = hashlib.sha256(pem).hexdigest()
        admin = CredentialAdmin(lifecycle, {c.contract_id: c for c in (pilot, other)},
                                {fingerprint: {pilot.contract_id, other.contract_id}},
                                lambda contract, meta, _: authenticates(meta) if contract is pilot
                                else digest(storage[meta["lease_id"]]) == meta["token_hash"],
                                projects={pilot.contract_id: "fixture-21", other.contract_id: "worker-project"},
                                grant_readers={pilot.contract_id: grant_store.read_active})
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=ca)
        context.load_cert_chain(ca, cert / "key.pem")
        context.verify_mode = ssl.CERT_REQUIRED
        with create_server(("127.0.0.1", 0), context, admin) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                test_portal_transport(server.server_port, cert, pilot, other, admin, fingerprint,
                                      journal, client, root, readers, storage, authenticates)
            finally:
                server.shutdown()
                worker.join()
    finally:
        stop(proc)


def test_portal_transport(port, cert, pilot, other, admin, fingerprint, journal,
                          client, root, readers, storage, authenticates):
    salt = bytes(16)
    verifier = hashlib.scrypt(b"fixture-only", salt=salt, n=16384, r=8, p=1, dklen=32)
    private = cert.parent / "portal-admin"
    private.mkdir(mode=0o700)
    files = {"origin": f"https://localhost:{port}".encode("ascii"),
             "reauth": (salt.hex() + ":" + verifier.hex()).encode("ascii"),
             "ca.pem": (cert / "cert.pem").read_bytes(),
             "client.pem": (cert / "cert.pem").read_bytes(),
             "client-key.pem": (cert / "key.pem").read_bytes(),
             "mcp-server.pem": (cert / "cert.pem").read_bytes(),
             "mcp-server-key.pem": (cert / "key.pem").read_bytes(),
             "proof-ca.pem": (cert / "cert.pem").read_bytes(),
             "proof-fingerprint": fingerprint.encode("ascii")}
    for name, contents in files.items():
        target = private / name
        target.write_bytes(contents)
        target.chmod(0o600)
    env = {"PATH": os.environ["PATH"], "NODE_ENV": "production", "PORT": "0",
           "GITHUB_TOKEN": "synthetic-unused-fixture",
           "PORTAL_HOST": "127.0.0.1", "PORTAL_BASIC_USER": "fixture",
           "PORTAL_BASIC_PASSWORD": "fixture-local-http-only",
           "PORTAL_CREDENTIAL_ADMIN_ENABLED": "true",
           "PORTAL_CREDENTIAL_ADMIN_DIRECTORY": str(private),
           "PORTAL_KANBAN_MCP_ENABLED": "true", "PORTAL_KANBAN_MCP_TLS_ENABLED": "true",
           "PORTAL_KANBAN_MCP_MANAGED_GRANTS": "true",
           "PORTAL_KANBAN_MCP_JOURNAL_DIR": str(private / "kanban")}
    with subprocess.Popen(["node", "server/index.mjs"], cwd=Path(__file__).resolve().parents[1],
                          env=env, stdout=subprocess.PIPE, text=True) as portal:
        try:
            line = portal.stdout.readline()
            if line.startswith("[kanban-mcp]"):
                line = portal.stdout.readline()
            assert line.startswith("Portal ouvindo em 127.0.0.1:")
            origin = "http://" + line.split()[3]
            exercise_routes(origin, pilot, other, admin, fingerprint, journal, client,
                            root, readers, storage, authenticates, cert / "cert.pem")
        finally:
            portal.terminate()
            portal.wait(timeout=10)


def exercise_routes(origin, pilot, other, admin, fingerprint, journal, client, root,
                    readers, storage, authenticates, ca):
    def call(operation, contract=None, *, browser_origin=origin, **fields):
        args = {"operation": operation, "reauth": "fixture-only", **fields}
        if contract:
            args["contract"] = contract
        headers = {"Content-Type": "application/json", "Origin": browser_origin,
                   "Authorization": "Basic " + base64.b64encode(b"fixture:fixture-local-http-only").decode("ascii")}
        req = urllib.request.Request(origin + "/api/v1/credentials/admin",
                                     data=json.dumps(args).encode("ascii"), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return {"status": response.status, "data": json.load(response)}
        except urllib.error.HTTPError as error:
            return {"status": error.code}

    def mcp(bearer, secure=True):
        address = "https://localhost:8444" if secure else origin
        req = urllib.request.Request(address + "/internal/kanban-mcp", data=json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-11-25"},
        }).encode("ascii"), headers={"Authorization": "Bearer " + bearer,
                                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10, context=ssl.create_default_context(cafile=ca)) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def proof(meta, mode, authenticated=True):
        context = ssl.create_default_context(cafile=ca)
        if authenticated:
            context.load_cert_chain(ca, ca.with_name("key.pem"))
        request = urllib.request.Request("https://localhost:8444/v1/credential-proof",
            data=json.dumps({"mode": mode, "nonce": "a" * 32, "lease_id": meta["lease_id"],
                             "credential_id": meta["lease_id"][:16],
                             "token_hash": meta["token_hash"]}).encode("ascii"),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10, context=context) as response:
                assert json.load(response)["observation"] == mode
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    assert call("contracts", browser_origin="https://other.invalid")["status"] == 403
    assert call("contracts", reauth="wrong")["status"] == 403
    assert call("contracts")["status"] == 429
    time.sleep(2.05)
    assert len(call("contracts")["data"]["contracts"]) == 2
    assert call("issue", "outside", operation_id="1" * 32)["status"] == 409
    for contract in (pilot, other):
        key = contract.contract_id
        project = "fixture-21" if contract is pilot else "worker-project"
        assert call("issue", key, operation_id="2" * 32)["status"] == 409
        assert call("register_consumer", key, project="unapproved")["status"] == 409
        assert call("authorize_consumer", key)["status"] == 409
        assert call("register_consumer", key, project=project)["data"]["state"] == "pending"
        assert call("issue", key, operation_id="2" * 32)["status"] == 409
        assert call("authorize_consumer", key)["data"]["state"] == "active"
        initial = call("issue", key, operation_id="2" * 32)["data"]
        lease_id = initial["lease_id"]
        bearer = storage[lease_id]
        meta, _, _ = journal.read(lease_id)
        if contract is pilot:
            assert authenticates(meta)
            assert proof(meta, "used") == 409
            assert mcp(bearer) == 200
            assert proof(meta, "used", authenticated=False) == 403
            assert proof(meta, "used") == 200
            assert mcp(bearer, secure=False) == 404
        assert bearer not in json.dumps(initial)
        assert call("verify", key, lease_id=lease_id)["data"]["consumer_confirmed"]
        assert call("lookup", key, operation_id="2" * 32)["data"] == initial
        assert call("status", (other if contract is pilot else pilot).contract_id,
                    lease_id=lease_id)["status"] == 409
        previous_reader = readers[lease_id]
        replacement = call("renew", key, lease_id=lease_id, operation_id="3" * 32)["data"]
        assert replacement["lease_id"] != lease_id and lease_id not in storage
        if contract is pilot:
            assert mcp(bearer) == 401
            assert proof(meta, "denied") == 200
            assert mcp(storage[replacement["lease_id"]]) == 200
        path = path_for(meta["service"], lease_id)
        client.request("provision/data/" + path, previous_reader, expected=(403,))
        history = client.request("provision/metadata/" + path, root)["data"]
        assert history["versions"]["1"]["destroyed"] is True
        audit = call("history", key, lease_id=lease_id)["data"]
        assert bearer not in json.dumps(audit)
        phases = [event["phase"] for event in audit["events"]]
        assert phases.index("destination_denied") < phases.index("consumer_removed") < phases.index("destroyed")
        assert call("suspend_consumer", key)["data"]["state"] == "suspended"
        assert call("rotate", key, lease_id=replacement["lease_id"], operation_id="4" * 32)["status"] == 409
        assert CredentialJournal(journal.path.parent).enrollment(contract.binding())["state"] == "suspended"
        assert call("revoke", key, lease_id=replacement["lease_id"])["data"]["phase"] == "destroyed"
    assert storage == {}
    assert admin.access[fingerprint] == {pilot.contract_id, other.contract_id}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        qualify(Path(tmp))
    print("CREDENTIAL_ADMIN_MTLS_OPENBAO=PASS (synthetic consumers)")
