"""Synthetic Ingress and real OpenBao/mTLS end-to-end. Runs on the build target."""

import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch

from bao_maintenance import ManagedBao
from external_admin_recovery import NamespaceRecovery
from central_identity import register_central_client_certificate
from credential_admin import create_server
from external_profiles import ExternalProfileAdmin, record_id
from external_runtime import external_server
from owner_ceremony_test import fixture, launch
from owner_panel import make_server
from owner_recovery import RecoveryError, save

os.umask(0o077)
OWNER = "a" * 32
OTHER = "b" * 32
INGRESS = "/api/hassio_ingress/synthetic"
HOST = "owner.example.invalid"


@contextmanager
def served(server):
    with server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join(timeout=5)


def calls(*args):
    subprocess.run(("openssl", *args), check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=20)


def certificates(root):
    root.mkdir(mode=0o700)
    calls("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
          "-subj", "/CN=integration-synthetic-ca", "-keyout", str(root / "ca-key.pem"),
          "-out", str(root / "clients.pem"),
          "-addext", "basicConstraints=critical,CA:TRUE",
          "-addext", "keyUsage=critical,keyCertSign,cRLSign",
          "-addext", "subjectKeyIdentifier=hash")
    for name in ("server", "first", "second", "admin"):
        key = root / (name + "-key.pem")
        csr = root / (name + ".csr")
        cert = root / (name + ".pem")
        config = root / (name + ".ext")
        server = name == "server"
        usage = "digitalSignature,keyEncipherment" if server else "digitalSignature"
        role = "serverAuth" if server else "clientAuth"
        extensions = [
            "basicConstraints=critical,CA:FALSE",
            "keyUsage=critical," + usage,
            "extendedKeyUsage=" + role,
            "subjectKeyIdentifier=hash",
            "authorityKeyIdentifier=keyid:always",
        ]
        if server:
            extensions.append("subjectAltName=DNS:localhost")
        config.write_text("\n".join(extensions) + "\n")
        calls("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=" + name,
              "-keyout", str(key), "-out", str(csr))
        calls("x509", "-req", "-days", "1", "-in", str(csr), "-CA", str(root / "clients.pem"),
              "-CAkey", str(root / "ca-key.pem"), "-CAcreateserial", "-extfile", str(config), "-out", str(cert))


def fingerprint(path):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(path.read_text())).hexdigest()


def self_signed_certificate(root, name, usage):
    key = root / (name + "-key.pem")
    cert = root / (name + ".pem")
    calls("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-sha256",
          "-subj", "/CN=" + name,
          "-addext", "basicConstraints=critical,CA:FALSE",
          "-addext", "keyUsage=critical,digitalSignature,keyEncipherment",
          "-addext", "extendedKeyUsage=" + usage,
          "-keyout", str(key), "-out", str(cert))
    return cert.read_text()


class Integration(TestCase):
    def test_central_identity_pairing_does_not_unseal_or_bootstrap_pilot(self):
        with tempfile.TemporaryDirectory(prefix="sealed-central-pairing-") as folder:
            directory = Path(folder) / "credential-admin"
            directory.mkdir(mode=0o700)
            os.chmod(directory, 0o700)
            portal = self_signed_certificate(directory, "portal-client", "clientAuth")
            server = self_signed_certificate(directory, "45c28620-openbao-server", "serverAuth")
            central = self_signed_certificate(directory, "central-de-credenciais", "clientAuth")
            for name, value in (("portal-ca.pem", portal), ("server.pem", server)):
                path = directory / name
                path.write_text(value, encoding="ascii")
                path.chmod(0o600)

            class SealedRecovery:
                def __init__(self):
                    self.phase = "INITIALIZED_SEALED"
                    self.unseal_calls = 0
                    self.bootstrap_calls = 0
                    self.readiness_calls = 0

                def state(self):
                    return {"phase": self.phase, "initialized": True,
                            "sealed": self.phase == "INITIALIZED_SEALED"}

                def readiness(self, *, active):
                    self.readiness_calls += 1
                    if self.phase == "INITIALIZED_SEALED":
                        raise AssertionError("sealed-state certificate enrollment must not query active Vault")
                    return {}

                def unseal_only(self, raw):
                    assert raw == b"synthetic-recovery-file"
                    self.unseal_calls += 1
                    self.phase = "INITIALIZED_UNSEALED"
                    return "UNSEALED_ONLY"

            class OwnerProfiles:
                def owns(self, principal):
                    return principal == OWNER

            recovery = SealedRecovery()
            profiles = OwnerProfiles()
            server_app = make_server(
                recovery, True, peer="127.0.0.1", bind=("127.0.0.1", 0),
                profile_admin=profiles, credential_admin_directory=directory
            )

            with served(server_app) as port:
                def request(path="/", *, body=None, principal=OWNER, csrf=None, content_type=None):
                    headers = {"X-Ingress-Path": INGRESS, "Host": HOST, "Origin": "https://" + HOST,
                               "X-Remote-User-Id": principal}
                    if body is not None:
                        headers["Content-Type"] = content_type
                        headers["X-Owner-CSRF"] = csrf or ""
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                    try:
                        connection.request("GET" if body is None else "POST", path, body, headers)
                        response = connection.getresponse()
                        return response.status, response.read().decode()
                    finally:
                        connection.close()

                def token(page):
                    match = re.search(r'const csrf="([A-Za-z0-9_-]+)"', page)
                    self.assertIsNotNone(match, "owner panel did not issue CSRF")
                    return match.group(1)

                status, page = request()
                self.assertEqual(status, 200)
                self.assertIn('data-action="unseal"', page)
                self.assertNotIn('data-action="activate"', page)
                self.assertIn("Central de Credenciais — identidade mTLS", page)
                self.assertIn("Etapa 1 de 2", page)
                self.assertIn('<form id="central-identity-form"', page)
                self.assertIn("cofre pode permanecer selado", page)
                self.assertNotIn('id="copy-openbao-server-cert"', page)
                self.assertNotIn("PRIVATE KEY", page)
                self.assertEqual(recovery.readiness_calls, 0)

                status, result = request(
                    "/central-identity",
                    body=json.dumps({"certificate": central}).encode("ascii"),
                    csrf=token(page), content_type="application/json"
                )
                self.assertEqual(status, 200, result)
                self.assertEqual((directory / "central-client.pem").read_text(), central)
                self.assertEqual(recovery.readiness_calls, 0)

                status, page = request()
                self.assertEqual(status, 200)
                self.assertIn("Identidade da Central cadastrada e validada", page)
                self.assertIn("Etapa 2 de 2", page)
                self.assertIn("Fingerprint SHA-256 da identidade da Central", page)
                self.assertIn('id="copy-openbao-server-cert"', page)
                self.assertNotIn('<form id="central-identity-form"', page)
                self.assertIn("ainda não foi testada", page)
                self.assertEqual(recovery.unseal_calls, 0)
                self.assertEqual(recovery.bootstrap_calls, 0)
                self.assertEqual(recovery.phase, "INITIALIZED_SEALED")
                self.assertNotIn('<form id="central-identity-form"', page)
                self.assertNotIn('data-action="activate"', page)

                status, other_page = request(principal=OTHER)
                self.assertEqual(status, 200)
                self.assertNotIn('id="central-identity-form"', other_page)
                status, result = request(
                    "/central-identity",
                    body=json.dumps({"certificate": central}).encode("ascii"),
                    principal=OTHER, csrf=token(other_page), content_type="application/json"
                )
                self.assertEqual(status, 403)
                self.assertEqual((directory / "central-client.pem").read_text(), central)

    def test_owner_unseal_route_is_separate_from_mtls_pairing(self):
        class SealedRecovery:
            def __init__(self):
                self.phase = "INITIALIZED_SEALED"
                self.unseal_calls = 0
                self.bootstrap_calls = 0

            def state(self):
                return {"phase": self.phase, "initialized": True, "sealed": self.phase == "INITIALIZED_SEALED"}

            def unseal_only(self, raw):
                assert raw == b"synthetic-recovery-file"
                self.unseal_calls += 1
                self.phase = "INITIALIZED_UNSEALED"
                return "UNSEALED_ONLY"

        class OwnerProfiles:
            def owns(self, principal):
                return False  # Unseal must not depend on the separate mTLS namespace owner.

        recovery = SealedRecovery()
        server_app = make_server(
            recovery, True, peer="127.0.0.1", bind=("127.0.0.1", 0),
            profile_admin=OwnerProfiles()
        )
        with served(server_app) as port:
            def request(path="/", *, body=None, csrf=None, content_type=None):
                headers = {"X-Ingress-Path": INGRESS, "Host": HOST, "Origin": "https://" + HOST,
                           "X-Remote-User-Id": OWNER}
                if body is not None:
                    headers["Content-Type"] = content_type
                    headers["X-Owner-CSRF"] = csrf or ""
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
                try:
                    connection.request("GET" if body is None else "POST", path, body, headers)
                    response = connection.getresponse()
                    return response.status, response.read().decode()
                finally:
                    connection.close()

            status, page = request()
            self.assertEqual(status, 200)
            self.assertIn('data-action="unseal"', page)
            match = re.search(r'const csrf="([A-Za-z0-9_-]+)"', page)
            self.assertIsNotNone(match, "owner panel did not issue CSRF")
            status, result = request(
                "/unseal", body=b"synthetic-recovery-file", csrf=match.group(1),
                content_type="application/octet-stream"
            )
            self.assertEqual(status, 200, result)
            self.assertIn("Nenhum bootstrap ou autorização do piloto #21", result)
            self.assertEqual(recovery.unseal_calls, 1)
            self.assertEqual(recovery.bootstrap_calls, 0)
            self.assertEqual(recovery.phase, "INITIALIZED_UNSEALED")

    def test_namespace_owner_panel_and_external_delivery(self):
        with tempfile.TemporaryDirectory(prefix="credential-final-") as folder:
            base = Path(folder) / "fixture"
            cfg, client, recovery = fixture(base, 18571)
            original = cfg.read_bytes()
            log = base / "server.log"
            managed = ManagedBao(cfg, client, lambda path: launch(path, client, log))
            managed.start()
            opened = 0

            @contextmanager
            def maintenance(share):
                nonlocal opened
                opened += 1
                with managed.window(share):
                    yield

            try:
                raw = recovery.generate()
                recovery.confirm(raw)
                recovery.activate(raw)
                directory = base / "external-admin"
                directory.mkdir(mode=0o700)
                def preflight():
                    recovery.readiness(active=True)
                ceremony = NamespaceRecovery(recovery, directory, maintenance, preflight=preflight)
                profiles = ceremony.profiles

                def panel(port, path="/", *, body=None, nonce=None, principal=OWNER,
                          origin="https://" + HOST, binary=False):
                    headers = {"X-Ingress-Path": INGRESS, "Host": HOST, "Origin": origin,
                               "X-Remote-User-Id": principal}
                    if body is not None:
                        headers.update({"Content-Type": "application/octet-stream" if binary else "application/json",
                                        "X-Owner-CSRF": nonce})
                        if not binary:
                            body = json.dumps(body).encode()
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
                    try:
                        connection.request("GET" if body is None else "POST", path, body, headers)
                        reply = connection.getresponse()
                        return reply.status, reply.read().decode()
                    finally:
                        connection.close()

                def nonce(port, principal=OWNER):
                    for _ in range(20):
                        status, page = panel(port, principal=principal)
                        self.assertEqual(status, 200)
                        if match := re.search(r'const csrf="([A-Za-z0-9_-]+)"', page):
                            return match[1]
                        time.sleep(0.05)
                    self.fail("No CSRF after previous request released the panel")

                with served(make_server(recovery, True, peer="127.0.0.1", bind=("127.0.0.1", 0),
                                        profile_admin=profiles, ceremony=ceremony)) as port:
                    route = "/prepare-external-administration"
                    no_nonce = panel(port, route, body=raw, binary=True, nonce="missing")
                    self.assertEqual(no_nonce[0], 403)
                    self.assertEqual(panel(port, route, body=raw, binary=True, nonce=nonce(port),
                                           origin="http://" + HOST)[0], 403)
                    self.assertEqual(panel(port, route, body=b"not a recovery key", binary=True, nonce=nonce(port))[0], 409)
                    self.assertEqual(opened, 0)
                    start = time.monotonic()
                    received = nonce(port)
                    send = client.put
                    lost_revocation = False
                    def interrupt_revocation(path, *args, **kwargs):
                        nonlocal lost_revocation
                        result = send(path, *args, **kwargs)
                        if path == "auth/token/revoke-self" and not lost_revocation:
                            lost_revocation = True
                            raise TimeoutError("synthetic response loss after revocation")
                        return result
                    with patch.object(client, "put", side_effect=interrupt_revocation):
                        response = panel(port, route, body=raw, binary=True, nonce=received)
                    self.assertEqual(response[0], 200, response)
                    self.assertTrue(lost_revocation)
                    print(f"EXTERNAL_NAMESPACE_MAINTENANCE_SECONDS={time.monotonic() - start:.3f}", flush=True)
                    self.assertEqual(panel(port, route, body=raw, binary=True, nonce=received)[0], 403)
                    self.assertEqual(panel(port, route, body=raw, binary=True, nonce=nonce(port))[0], 403)
                    self.assertEqual(opened, 1)
                    self.assertEqual(cfg.read_bytes(), original)
                    self.assertTrue(profiles.owns(OWNER))
                    self.assertFalse(profiles.owns(OTHER))
                    self.assertFalse(ceremony.sealed_authority.exists())
                    ceremony.normal_listener()

                    delivery_dir = base / "external-delivery"
                    certificates(delivery_dir)
                    save(delivery_dir / "delivery.json", b'{"bind":"127.0.0.1","port":18574}')
                    contracts = [
                        {"service": "synthetic", "consumer": name, "credential": "first-token",
                         "label": name, "purpose": "Synthetic test", "audience": "fixture",
                         "scope": ["synthetic:read"], "fingerprint": fingerprint(delivery_dir / (name + ".pem")),
                         "expires_at": int(time.time()) + 600}
                        for name in ("first", "second")
                    ]
                    values = ("synthetic-fixture-value-one", "synthetic-fixture-value-two")
                    ids = [record_id(row) for row in contracts]
                    for row, value, pid in zip(contracts, values, ids, strict=True):
                        register = {"operation": "register", "contract": row}
                        self.assertEqual(panel(port, "/external-admin", body=register,
                                               nonce=nonce(port, OTHER), principal=OTHER)[0], 403)
                        import external_profiles
                        configure = external_profiles.configure_identity
                        def fail_after_first_policy(*args):
                            configure(*args)
                            raise TimeoutError("synthetic policy write response lost")
                        nonce_before = nonce(port)
                        with patch.object(external_profiles, "configure_identity", side_effect=fail_after_first_policy):
                            self.assertEqual(panel(port, "/external-admin", body=register, nonce=nonce_before)[0], 409)
                        left = (directory / pid / "intake.pem").read_bytes()
                        self.assertEqual(panel(port, "/external-admin", body=register,
                                               nonce=nonce(port))[0], 200)
                        self.assertTrue((directory / pid / "intake.pem").read_bytes() == left)
                        self.assertEqual(panel(port, "/external-intake", body={"profile": pid, "value": value},
                                               nonce=nonce(port))[0], 200)
                        self.assertEqual(panel(port, "/external-intake", body={"profile": pid, "value": "overwrite"},
                                               nonce=nonce(port))[0], 409)
                        self.assertEqual(panel(port, "/external-admin", body={"profile": pid, "operation": "authorize"},
                                               nonce=nonce(port))[0], 200)
                    html = panel(port)[1]
                    self.assertIn("Autorizada", html)
                    self.assertTrue(all(value not in html for value in values))

                    def consume(https_port, name, pid, audience="fixture", *, wrong_host=False, use_ca=True):
                        ctx = ssl.create_default_context(cafile=str(delivery_dir / "clients.pem") if use_ca else None)
                        ctx.verify_flags |= ssl.VERIFY_X509_STRICT
                        ctx.load_cert_chain(delivery_dir / (name + ".pem"), delivery_dir / (name + "-key.pem"))
                        conn = http.client.HTTPSConnection("127.0.0.1" if wrong_host else "localhost", https_port,
                                                           context=ctx, timeout=15)
                        try:
                            conn.request("POST", "/v1/external-credential", json.dumps({"profile": pid,
                                         "audience": audience}), {"Content-Type": "application/json"})
                            response = conn.getresponse()
                            return response.status, json.loads(response.read())
                        finally:
                            conn.close()

                    for restart in range(2):
                        # A new adapter loads the same immutable state after restart.
                        from external_profiles import ExternalProfiles
                        reloaded = ExternalProfiles(client, directory, gate=preflight)
                        with served(external_server(base, reloaded)) as https_port:
                            for name, pid, value in zip(("first", "second"), ids, values, strict=True):
                                status, reply = consume(https_port, name, pid)
                                self.assertEqual(status, 200)
                                self.assertTrue(reply["value"] == value and reply["scope"] == ["synthetic:read"])
                            self.assertEqual(consume(https_port, "second", ids[0])[0], 409)
                            self.assertEqual(consume(https_port, "first", ids[0], "wrong")[0], 409)
                            self.assertEqual(consume(https_port, "first", "0" * 32)[0], 409)
                            for tls in ({"wrong_host": True}, {"use_ca": False}):
                                with self.assertRaises(ssl.SSLError):
                                    consume(https_port, "first", ids[0], **tls)
                            if restart:
                                self.assertEqual(panel(port, "/external-admin",
                                                       body={"profile": ids[0], "operation": "suspend"},
                                                       nonce=nonce(port))[0], 200)
                                self.assertEqual(consume(https_port, "first", ids[0])[0], 409)
                                self.assertEqual(consume(https_port, "second", ids[1])[0], 200)
                    expired = ExternalProfiles(client, directory, gate=preflight, now=lambda: time.time() + 900)
                    self.assertEqual([row["state"] for row in expired.list() if row["id"] == ids[1]], ["expired"])
                    for path in (base / "audit.jsonl", log):
                        self.assertTrue(all(value not in path.read_text() for value in values))
                    self.central_operations(base, profiles)
                    self.portal_operations(base, profiles, contracts[0])
            finally:
                managed.close()

    def central_operations(self, base, profiles):
        script = os.environ.get("CENTRAL_OPENBAO_E2E")
        if not script:
            return
        root = base / "central-mtls"
        root.mkdir(mode=0o700)
        calls("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
              "-subj", "/CN=45c28620-openbao-server", "-addext", "subjectAltName=DNS:45c28620-openbao",
              "-addext", "basicConstraints=critical,CA:FALSE",
              "-addext", "keyUsage=critical,digitalSignature,keyEncipherment",
              "-addext", "extendedKeyUsage=serverAuth",
              "-keyout", str(root / "server-key.pem"), "-out", str(root / "server.pem"))
        certificates(root / "portal")
        portal = root / "portal"
        save(root / "portal-ca.pem", (portal / "admin.pem").read_bytes())
        server_certificate = root / "server.pem"

        def node(stage):
            result = subprocess.run(["node", script, stage, str(root), str(server_certificate)],
                                    text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        identity = json.loads(node("identity"))
        receipt = register_central_client_certificate(root, identity["certificate"])
        self.assertEqual(receipt["fingerprint"], identity["fingerprint"])
        extra = root / "central-client.pem"
        profile_admin = ExternalProfileAdmin(profiles, fingerprint(portal / "admin.pem"),
                                             additional_certificate=extra)

        def portal_context():
            tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=portal / "clients.pem")
            tls.load_cert_chain(server_certificate, root / "server-key.pem")
            tls.verify_mode = ssl.CERT_REQUIRED
            return tls

        server = create_server(("127.0.0.1", 18447), portal_context(), None,
                               profile_admin=profile_admin, extra_client_ca_file=extra,
                               context_factory=portal_context)
        lost_responses = 0

        class DropStoreReceipt(server.RequestHandlerClass):
            def _dispatch(self):
                nonlocal lost_responses
                status, receipt = super()._dispatch()
                if status == 200 and receipt.get("state") == "stored":
                    lost_responses += 1
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.lost_receipt = True
                return status, receipt

            def do_POST(self):
                try:
                    super().do_POST()
                except OSError:
                    if not getattr(self, "lost_receipt", False):
                        raise

        server.RequestHandlerClass = DropStoreReceipt
        with served(server):
            self.assertIn("CENTRAL_OPENBAO_REAL_MTLS=PASS", result := node("inventory"))
            self.assertEqual(lost_responses, 1)
            print(result.strip(), flush=True)

    def portal_operations(self, base, profiles, existing):
        provisioned = base / "admin-pki"
        certificates(provisioned)
        pin = fingerprint(provisioned / "admin.pem")
        context = ssl.create_default_context(
            ssl.Purpose.CLIENT_AUTH, cafile=str(provisioned / "clients.pem")
        )
        context.load_cert_chain(provisioned / "server.pem", provisioned / "server-key.pem")
        context.verify_mode = ssl.CERT_REQUIRED

        class FixtureCredentialAdmin:
            access = {pin: {"fixture-contract"}}

            def execute(self, peer, request):
                if request == {"operation": "contracts"}:
                    return {"contracts": [{"id": "fixture-contract"}]}
                raise ValueError("ADMIN_REQUEST")

            def read_grants(self, peer, request):
                if request != {}:
                    raise ValueError("ADMIN_GRANTS_REQUEST")
                return {"version": 1, "grants": []}

        admin = FixtureCredentialAdmin()
        profile_admin = ExternalProfileAdmin(profiles, pin)

        def call(port, data, *, owner=OWNER, cert="admin", path="/v1/external-profiles"):
            tls = ssl.create_default_context(cafile=str(provisioned / "clients.pem"))
            tls.verify_flags |= ssl.VERIFY_X509_STRICT
            tls.load_cert_chain(provisioned / (cert + ".pem"), provisioned / (cert + "-key.pem"))
            conn = http.client.HTTPSConnection("localhost", port, context=tls, timeout=20)
            try:
                payload = data if path in ("/v1/credentials", "/v1/credential-grants") else {
                    "principal": owner, **data
                }
                conn.request("POST", path, json.dumps(payload),
                             {"Content-Type": "application/json"})
                reply = conn.getresponse()
                return reply.status, json.loads(reply.read())
            finally:
                conn.close()

        replacement = {**existing, "credential": "replacement-token"}
        pid = record_id(replacement)
        with served(create_server(("127.0.0.1", 0), context, admin,
                                  profile_admin=profile_admin)) as port:
            self.assertEqual(call(port, {"operation": "contracts"}, path="/v1/credentials"),
                             (200, {"contracts": [{"id": "fixture-contract"}]}))
            self.assertEqual(call(port, {}, path="/v1/credential-grants"),
                             (200, {"version": 1, "grants": []}))
            self.assertEqual(call(port, {"operation": "contracts"}, cert="first",
                                  path="/v1/credentials")[0], 403)
            self.assertEqual(call(port, {"operation": "list"}, cert="first")[0], 403)
            self.assertEqual(call(port, {"operation": "list"}, owner=OTHER)[0], 409)
            self.assertEqual(call(port, {"operation": "list"}, path="/v1/external-credential")[0], 403)
            invalid = {**replacement, "fingerprint": pin}
            self.assertEqual(call(port, {"operation": "register", "contract": invalid})[0], 409)
            self.assertEqual(call(port, {"operation": "register", "contract": replacement}),
                             (200, {"state": "prepared", "id": pid}))
            self.assertEqual(call(port, {"operation": "authorize", "profile": pid})[0], 409)
            value = "synthetic-new-profile-portal-admin"
            data = {"operation": "store", "profile": pid, "value": value}
            status, receipt = call(port, data)
            self.assertEqual(status, 200)
            self.assertEqual(receipt["version"], 1)
            self.assertNotIn(value, str(receipt))
            self.assertEqual(call(port, data)[0], 409)
            self.assertEqual(call(port, {"operation": "authorize", "profile": pid})[0], 200)
            listing = call(port, {"operation": "list"})[1]["profiles"]
            self.assertIn({"id": pid, "label": replacement["label"], "state": "authorized"}, listing)
            self.assertNotIn(value, str(listing))
            delivery = profiles.consume(existing["fingerprint"], {"profile": pid, "audience": existing["audience"]})
            self.assertEqual(delivery["value"], value)
            self.assertEqual(call(port, {"operation": "suspend", "profile": pid})[0], 200)

            inventory_contract = {
                "service": "synthetic", "consumer": "owner-inventory",
                "credential": "cred-owner-inventory", "label": "Inventário sintético",
                "purpose": "Teste integrado do intake manual", "scope": ["owner-inventory"],
            }
            prepared = call(port, {"operation": "inventory_register", "contract": inventory_contract})
            self.assertEqual(prepared[0], 200, prepared)
            inventory_id = prepared[1]["id"]
            self.assertRegex(inventory_id, r"^[a-f0-9]{32}$")
            before = call(port, {"operation": "inventory_list"})
            self.assertEqual(before[0], 200)
            self.assertTrue(before[1]["write_enabled"])
            row = next(item for item in before[1]["credentials"] if item["id"] == inventory_id)
            self.assertEqual(row["state"], "empty")
            inventory_secret = "synthetic-owner-inventory-value"
            stored = call(port, {"operation": "inventory_store", "profile": inventory_id,
                                 "value": inventory_secret})
            self.assertEqual(stored[0], 200, stored)
            self.assertEqual(stored[1]["state"], "stored")
            self.assertEqual(stored[1]["version"], 1)
            self.assertNotIn(inventory_secret, str(stored))
            after = call(port, {"operation": "inventory_list"})
            row = next(item for item in after[1]["credentials"] if item["id"] == inventory_id)
            self.assertEqual(row["state"], "stored")
            self.assertNotIn(inventory_secret, str(after))
            self.assertEqual(call(port, {"operation": "inventory_store", "profile": inventory_id,
                                         "value": "synthetic-overwrite"})[0], 409)
            self.assertTrue(profile_admin._inventory_ready_logged)

        self.assertEqual(next(row["state"] for row in profiles.list() if row["id"] == pid), "suspended")
        with self.assertRaises(ValueError):
            profiles.consume(existing["fingerprint"], {"profile": pid, "audience": existing["audience"]})
        self.assertNotIn(value, (base / "audit.jsonl").read_text())
        self.assertNotIn(inventory_secret, (base / "audit.jsonl").read_text())


    def test_lost_root_generation_response_restores_normal_listener_and_blocks_retry(self):
        with tempfile.TemporaryDirectory(prefix="credential-loss-") as folder:
            base = Path(folder) / "fixture"
            cfg, client, recovery = fixture(base, 18576)
            original = cfg.read_bytes()
            managed = ManagedBao(cfg, client, lambda path: launch(path, client, base / "server.log"))
            managed.start()
            try:
                raw = recovery.generate()
                recovery.confirm(raw)
                recovery.activate(raw)
                directory = base / "external-admin"
                directory.mkdir(mode=0o700)
                ceremony = NamespaceRecovery(recovery, directory, managed.window, preflight=lambda: None)
                send = client.put
                def interrupt_update(path, *args, **kwargs):
                    result = send(path, *args, **kwargs)
                    if path == "sys/generate-root/update":
                        raise TimeoutError("synthetic response loss after generation")
                    return result
                with patch.object(client, "put", side_effect=interrupt_update):
                    with self.assertRaises(TimeoutError):
                        ceremony.prepare(raw, OWNER)
                self.assertEqual(cfg.read_bytes(), original)
                self.assertFalse(ceremony.profiles.ready())
                self.assertFalse(ceremony.sealed_authority.exists())
                ceremony.normal_listener()
                before, _ = managed.snapshot()
                with self.assertRaisesRegex(RecoveryError, "EXTERNAL_GENERATION_UNCONFIRMED"):
                    ceremony.prepare(raw, OWNER)
                self.assertIs(managed.snapshot()[0], before)
            finally:
                managed.close()


if __name__ == "__main__":
    main(verbosity=2)
