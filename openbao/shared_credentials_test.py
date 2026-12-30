"""Integration through the existing mTLS admin and delivery handlers with real OpenBao."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import tempfile
from unittest import TestCase, main

from credential_admin import create_server
from external_integration_test import certificates, fingerprint, served
from external_intake import public_key
from external_profiles import ExternalProfiles, ExternalProfileAdmin, keypair
from memory_monitor import record
from namespace_admin import bootstrap
from owner_admin_preflight import OwnerAdminPreflight
from shared_owner_warning_policy import SharedOwnerWarningPolicy
from owner_ceremony_test import fixture, launch
from owner_recovery import save
from runtime import stop


class SharedIntegration(TestCase):
    def test_shared_record_rotation_and_revocation_through_both_mtls_routes(self):
        with tempfile.TemporaryDirectory(prefix="shared-credential-pilot-") as tmp:
            root = Path(tmp)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            cfg, bao, _ = fixture(root / "bao", port)
            proc = launch(cfg, bao, root / "bao.log")
            try:
                init = bao.put("sys/init", None, {"secret_shares": 1, "secret_threshold": 1})
                bao.put("sys/unseal", None, {"key": init["keys_base64"][0]})
                directory = root / "profiles"
                directory.mkdir(mode=0o700)
                key = directory / "owner-signing.pem"
                keypair(key)
                public = public_key(key)
                owner = "a" * 32
                prepared = bootstrap(bao, init["root_token"], public)
                init.clear()
                save(directory / "namespace-ready.json", json.dumps({
                    "schema": 1, "namespace": prepared["namespace"], "namespace_id": prepared["namespace_id"],
                    "owner_public_sha256": hashlib.sha256(public.encode("ascii")).hexdigest(),
                    "owner_principal": owner
                }).encode())
                # Reproduce the deployment blocker: a historical incident with
                # a currently clean sample. The legacy gate stays closed.
                now = 1_801_000_000
                def memory(state="NO_SWAP_OBSERVED", swap=0):
                    record(root, state, {"swap_bytes": swap, "bao_swap_bytes": 0, "events":{"high":0,"max":0,"oom":0,"oom_kill":0}, "psi_avg10":{"some":0.0,"full":0.0}}, now, emit=False)

                def legacy_closed():
                    raise ValueError("LEGACY_GATE_CLOSED")

                memory("SWAP_DETECTED", 4096)
                incident = (root / "memory-incident.json").read_bytes()
                memory()
                profiles = ExternalProfiles(bao, directory, gate=legacy_closed,
                    shared_memory_gate=OwnerAdminPreflight(root, clock=lambda: now).shared_current_memory)
                certs = root / "certs"
                certificates(certs)
                central = certs / "admin.pem"
                portal = "f"*64
                api = ExternalProfileAdmin(profiles, portal, additional_certificate=central, console_profiles=profiles)

                def tls():
                    c = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=str(certs / "clients.pem"))
                    c.load_cert_chain(certs / "server.pem", certs / "server-key.pem")
                    c.verify_mode = ssl.CERT_REQUIRED
                    return c

                def post(port, route, cert, payload):
                    ctx = ssl.create_default_context(cafile=str(certs / "clients.pem"))
                    ctx.load_cert_chain(certs / (cert+".pem"), certs / (cert+"-key.pem"))
                    c = http.client.HTTPSConnection("localhost", port, context=ctx, timeout=20)
                    try:
                        c.request("POST", route, json.dumps(payload), {"Content-Type": "application/json"})
                        res = c.getresponse()
                        return res.status, json.loads(res.read())
                    finally:
                        c.close()

                v1, v2, writer = ["synthetic-" + secrets.token_hex(16) for _ in range(3)]
                with served(create_server(("127.0.0.1", 0), tls(), None, profile_admin=api)) as admin_port, \
                     served(create_server(("127.0.0.1", 0), tls(), None, external=profiles)) as read_port:
                    def admin(op, **kw):
                        principal = kw.pop("principal", owner)
                        return post(admin_port, "/v1/external-profiles", "admin",
                                    {"operation": "shared_" + op, "principal": principal, **kw})
                    def read(cert, name, app):
                        return post(read_port, "/v1/external-credential", cert, {"shared_credential": name, "app": app})

                    def configure(name, value, roles):
                        contract = {"name": name, "provider": "github", "scope": roles, "label": name}
                        self.assertEqual(admin("register", contract=contract)[0],200)
                        self.assertEqual(admin("rotate", name=name, expected=0, value=value),(200,{"name":name,"version":1}))

                    configure("repo-read",v1,["contents:read"])
                    contract = {"service":"github", "consumer":"owner-inventory",
                                "credential":"cred-"+"d"*32, "label":"Existing GitHub writer",
                                "purpose":"Owner inventory", "scope":["owner-inventory"]}
                    source = profiles.inventory.register(contract)["id"]
                    self.assertEqual(profiles.inventory.store(source, writer)["version"], 1)
                    self.assertEqual(admin("link",source_id=source,name="repo-write",scope=["contents:write"])[0], 200)
                    self.assertEqual(admin("grant",name="repo-write",app="writer",fingerprint=fingerprint(certs/"second.pem"))[0],200)
                    self.assertEqual(read("second","repo-write","writer"),(200,{"name":"repo-write","version":1,"value":writer}))
                    self.assertEqual((root / "memory-incident.json").read_bytes(),incident)
                    memory("SWAP_DETECTED", 4096)
                    self.assertEqual(read("second","repo-write","writer")[0],409)
                    self.assertEqual(admin("rotate",name="repo-write",expected=1,value=v2)[0],409)
                    incident = (root / "memory-incident.json").read_bytes()
                    memory()
                    self.assertEqual(read("second","repo-write","writer")[1]["value"],writer)
                    self.assertEqual((root / "memory-incident.json").read_bytes(),incident)
                    self.assertEqual(admin("list",principal="b"*32)[0],409)
                    self.assertEqual(read("first","repo-read","app-a")[0],409)
                    for app,cert in (("app-a","first"),("app-b","second")):
                        self.assertEqual(admin("grant",name="repo-read",app=app,fingerprint=fingerprint(certs/(cert+".pem")))[0],200)
                        self.assertEqual(read(cert,"repo-read",app), (200,{"name":"repo-read","version":1,"value":v1}))
                        self.assertEqual(read(cert,"repo-write",app)[0],409)
                    self.assertEqual(read("first","repo-read","app-b")[0],409)
                    self.assertEqual(read("admin","repo-read","app-a")[0],409)
                    self.assertEqual(admin("rotate",name="repo-read",expected=1,value=v2),(200,{"name":"repo-read","version":2}))
                    self.assertEqual(admin("rotate",name="repo-read",expected=1,value=v1)[0],409)
                    for cert,app in (("first","app-a"),("second","app-b")):
                        self.assertEqual(read(cert,"repo-read",app),(200,{"name":"repo-read","version":2,"value":v2}))
                    self.assertEqual(admin("revoke",name="repo-read",app="app-a")[0],200)
                    self.assertEqual(read("first","repo-read","app-a")[0],409)
                    self.assertEqual(read("second","repo-read","app-b")[1]["version"],2)
                    # Optional cross-repository check of the actual Node client
                    # against the same OpenBao and mTLS delivery listener.
                    sdk = os.environ.get("CENTRAL_SHARED_SDK")
                    if sdk:
                        script = """
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
const {sdk, dir, port, pin} = JSON.parse(readFileSync(0,'utf8'));
const {createSharedCredentialReader} = await import(pathToFileURL(sdk).href);
const file = name => readFileSync(dir+'/'+name);
const reader = createSharedCredentialReader({origin:'https://localhost:'+port,app:'app-b',
 ca:file('clients.pem'),cert:file('second.pem'),key:file('second-key.pem'),serverFingerprint:pin});
const current = await reader.read('repo-read');
process.stdout.write(JSON.stringify({version:current.version,sha256:createHash('sha256').update(current.value).digest('hex')}));
"""
                        run = subprocess.run(["node","--input-type=module","--eval",script], input=json.dumps({
                            "sdk": str(Path(sdk).resolve(strict=True)), "dir": str(certs), "port": read_port,
                            "pin": fingerprint(certs / "server.pem"),
                        }), text=True, capture_output=True, timeout=15, check=True)
                        self.assertEqual(json.loads(run.stdout), {"version":2, "sha256":hashlib.sha256(v2.encode()).hexdigest()})
                        print("CENTRAL_SHARED_NODE_CLIENT=PASS")
                    # General owner warning: no new per-credential exception. Domain ACL remains.
                    fixture_source = profiles.inventory.register({"service":"cloudflare","consumer":"owner-inventory",
                        "credential":"cred-"+"e"*32,"label":"Synthetic shared owner warning",
                        "purpose":"Synthetic fixture only","scope":["owner-inventory"]})["id"]
                    fixture_value = "synthetic-" + secrets.token_hex(16)
                    self.assertEqual(profiles.inventory.store(fixture_source,fixture_value)["version"],1)
                    memory("SWAP_DETECTED",4096)
                    policy = SharedOwnerWarningPolicy(root,clock=lambda:now)
                    profiles.shared.owner_warning_policy = policy
                    self.assertEqual(admin("link",source_id=fixture_source,name="shared-approved",scope=["workers:individual-editor"],principal="b"*32)[0],409)
                    self.assertEqual(admin("link",source_id=fixture_source,name="shared-approved",scope=["workers:individual-editor"])[0],200)
                    self.assertEqual(admin("grant",name="shared-approved",app="wrong-consumer",fingerprint=fingerprint(certs/"first.pem"),principal="b"*32)[0],409)
                    self.assertEqual(admin("grant",name="shared-approved",app="fixture-consumer",fingerprint="invalid")[0],409)
                    self.assertEqual(admin("grant",name="shared-approved",app="fixture-consumer",fingerprint=fingerprint(certs/"first.pem"))[0],200)
                    self.assertEqual(admin("rotate",name="shared-approved",expected=1,value=v2)[0],409)
                    self.assertEqual(admin("register",contract={"name":"new-authorized","provider":"cloudflare","scope":["d1:write"],"label":"New authorized"})[0],200)
                    self.assertEqual(admin("register",contract={"name":"not-approved","provider":"cloudflare","scope":["workers:individual-editor"],"label":"Not approved"},principal="b"*32)[0],409)
                    self.assertEqual(admin("grant",name="shared-approved",app="another-alias",fingerprint=fingerprint(certs/"first.pem"))[0],409)
                    # Match production external_runtime shared_mode: existing consume policy
                    # accepts a valid monitored SWAP_DETECTED sample, but only the exact grant.
                    profiles.shared.consumer_memory_gate = OwnerAdminPreflight(root,clock=lambda:now)
                    self.assertEqual(read("first","shared-approved","fixture-consumer")[1]["value"],fixture_value)
                    self.assertEqual(read("second","shared-approved","fixture-consumer")[0],409)
                    self.assertEqual(read("first","shared-approved","wrong-consumer")[0],409)
                    memory()
                    self.assertEqual(read("first","shared-approved","fixture-consumer")[1]["value"],fixture_value)
                    status, listed = admin("list")
                    self.assertEqual(status,200)
                    listing = json.dumps(listed)
                    self.assertNotIn(v1,listing)
                    self.assertNotIn(v2,listing)
                    self.assertNotIn(writer,listing)
                    self.assertNotIn(fingerprint(certs/"first.pem"),listing)
                    self.assertNotIn(fixture_value,listing)
                    self.assertEqual(len(listed["credentials"]),4)
                    self.assertIs(listed["source_mapping"], True)
                    mapped = {row["name"]: row.get("source_id") for row in listed["credentials"]}
                    self.assertEqual(mapped["repo-write"], source)
                    self.assertEqual(mapped["shared-approved"], fixture_source)
            finally:
                stop(proc)


if __name__ == "__main__":
    main()
