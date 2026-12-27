"""Qualificação sintética de pares do inventário, sem serviço ou credencial real."""
from contextlib import contextmanager
import json
import re
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from external_credential_store import ExternalProfile, require
from external_intake import profile_id
from external_profiles import ExternalProfiles, ExternalProfileAdmin, KANBAN_INVENTORY_AUDIENCE
from owner_credential_inventory import canonical, OwnerCredentialInventory
from owner_admin_preflight import OwnerAdminPreflight
from owner_panel import make_server
from owner_recovery import save

NOW = 1_801_000_000
FINGERPRINT = "d" * 64
OWNER = "c" * 32


class Parent:
    def __init__(self):
        self.sealed = False

    def request(self, path, expected):
        assert path == "sys/health" and expected == (200,)
        return {"initialized": True, "sealed": self.sealed}


class BindingTest(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = Parent()
        self.now = NOW
        self.gate_ok = True
        self.values = {}
        self.reads = []
        self.roles = []
        self.keys_created = []
        self.root = Path(self.tmp.name)
        self.profiles = ExternalProfiles(self.parent, self.root, gate=lambda: require(self.gate_ok),
                                         now=lambda: self.now)
        self.start_patch(ExternalProfiles, "ready", return_value=True)
        self.start_patch(ExternalProfiles, "owns", side_effect=lambda principal: principal == OWNER)

        def keypair(path):
            if not path.exists():
                save(path, b"consumer-key-fixture")
                self.keys_created.append(path)
            return "-----BEGIN PUBLIC KEY-----\nCONSUMER-FIXTURE\n-----END PUBLIC KEY-----"

        @contextmanager
        def session(parent, key):
            self.assertIs(parent, self.parent)
            yield object(), "synthetic-authority"

        @contextmanager
        def identity(client, profile, role, path):
            self.assertEqual(role, "consumer")
            self.assertTrue(path.is_file())
            yield profile.path

        test = self
        class ReadStore:
            def __init__(self, client, profile):
                self.profile = profile
            def read_for_consumer(self, identity):
                test.assertEqual(identity, self.profile.path)
                test.reads.append(identity)
                return test.values[identity]

        self.start_patch("external_profiles.keypair", side_effect=keypair)
        self.start_patch("external_profiles.session", side_effect=session)
        self.start_patch("external_profiles.identity", side_effect=identity)
        self.start_patch("external_profiles.configure_identity", side_effect=lambda _, token, profile, role, public:
                         self.roles.append((profile.path, role, token)))
        self.start_patch("external_profiles.ExternalCredentialStore", side_effect=ReadStore)
        self.start_patch(OwnerCredentialInventory, "_state",
                         side_effect=lambda path, source: "stored" if path.name in self.stored else "empty")

        self.stored = set()
        self.first, self.first_path = self.add_inventory("a", "Central-Kanban-Repo-Read")
        self.second, self.second_path = self.add_inventory("b", "Central-Kanban-Projects")
        self.other, _ = self.add_inventory("e", "Credencial de outro app")

    def start_patch(self, target, name=None, **kwargs):
        patcher = patch(target, **kwargs) if name is None else patch.object(target, name, **kwargs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_inventory(self, suffix, label, service="github"):
        contract = {"service":service,"consumer":"owner-inventory","credential":"cred-"+suffix*32,
                    "label":label,"purpose":"Fixture sintética somente para teste","scope":["owner-inventory"]}
        p = ExternalProfile(service, contract["consumer"], contract["credential"])
        pid = profile_id(p)
        directory = self.profiles.inventory.directory / pid
        directory.mkdir(mode=0o700)
        save(directory / "contract.json", canonical(contract))
        import hashlib
        save(directory / "prepared.json", canonical({"contract_sha256":hashlib.sha256(canonical(contract)).hexdigest()}))
        save(directory / "intake.pem", b"unchanged-intake-fixture")
        self.stored.add(pid)
        self.values[p.path] = "synthetic-" + suffix
        return pid, directory

    def params(self):
        return {"fingerprint":FINGERPRINT,
                "repository_read":{"profile":self.first,"expires_at":NOW+3600},
                "projects":{"profile":self.second,"expires_at":NOW+3700}}

    def consume(self, pid, fingerprint=FINGERPRINT, audience=KANBAN_INVENTORY_AUDIENCE):
        return self.profiles.consume(fingerprint, {"profile":pid,"audience":audience})

    def test_prepares_idempotent_read_roles_for_stored_values_without_read_or_rewrite(self):
        snapshot = {path: {v.name:v.read_bytes() for v in path.iterdir()}
                    for path in (self.first_path, self.second_path)}
        before = dict(self.values)
        prepared = self.profiles.prepare_kanban_inventory_pair(self.params())
        self.assertEqual(prepared["profiles"], [{"id":self.first,"state":"pending"},{"id":self.second,"state":"pending"}])
        self.assertEqual(prepared, self.profiles.prepare_kanban_inventory_pair(self.params()))
        self.assertEqual(self.values, before)
        self.assertEqual(self.reads, [])
        self.assertEqual([role for _,role,_ in self.roles], ["consumer","consumer"])
        self.assertEqual(len(self.keys_created), 2)
        for path, original in snapshot.items():
            self.assertEqual({v.name:v.read_bytes() for v in path.iterdir()},original)
        self.assertFalse((self.root/self.first/"intake.pem").exists())
        self.assertNotIn("synthetic-", json.dumps(prepared))
        with self.assertRaises(ValueError):
            self.consume(self.first)
        with self.assertRaises(ValueError):
            self.profiles.submit(self.first, "not-a-new-value")

    def test_only_authorized_consumer_can_read_and_suspension_revokes_delivery(self):
        self.profiles.prepare_kanban_inventory_pair(self.params())
        self.profiles.authorization(self.first, "authorize")
        with self.assertRaises(ValueError):
            self.consume(self.first, fingerprint="f"*64)
        with self.assertRaises(ValueError):
            self.consume(self.first, audience="other-app")
        with self.assertRaises((ValueError, OSError)):
            self.consume(self.other)
        with self.assertRaises(ValueError):
            self.consume(self.second)
        result = self.consume(self.first)
        self.assertEqual((result["scope"], result["value"]), (["kanban-repository-read"],"synthetic-a"))
        self.profiles.authorization(self.first,"suspend")
        self.profiles.authorization(self.second,"authorize")
        self.assertEqual(self.consume(self.second)["scope"], ["kanban-projects-read"])
        with self.assertRaises(ValueError):
            self.consume(self.first)
        self.now = NOW+3700
        with self.assertRaises(ValueError):
            self.consume(self.second)

    def test_declines_invalid_pair_before_provisioning(self):
        candidates = []
        for field, value in [("profile",self.other),("profile",self.first),("expires_at",NOW),("expires_at",NOW+93*86400)]:
            payload = self.params()
            payload["projects"][field] = value
            candidates.append(payload)
        for payload in candidates:
            with self.assertRaises(ValueError):
                self.profiles.prepare_kanban_inventory_pair(payload)
        self.stored.remove(self.second)
        with self.assertRaises(ValueError):
            self.profiles.prepare_kanban_inventory_pair(self.params())
        self.assertEqual(self.roles, [])
        self.assertEqual(self.keys_created, [])
        self.assertEqual(self.reads, [])

    def test_personal_swap_exception_is_only_for_the_bound_consumer_and_fresh_memory(self):
        self.gate_ok = False
        self.profiles.kanban_preflight = OwnerAdminPreflight(self.root, clock=lambda: self.now)
        save(self.root / "memory-status.json", canonical({
            "state":"SWAP_DETECTED", "observed_at":NOW, "metrics":{"swap_bytes":4096, "bao_swap_bytes":256},
            "prevention":False, "swap_ever_observed":True, "incident_recorded":True
        }))
        save(self.root / "memory-incident.json", canonical({"kind":"synthetic"}))
        self.profiles.prepare_kanban_inventory_pair(self.params())
        with self.assertRaises(ValueError):
            self.profiles.authorization(self.first, "authorize") # generic administration remains strict
        with self.assertRaises((ValueError, OSError)):
            self.profiles.authorization(self.other, "authorize", kanban_owner=True)
        self.profiles.authorization(self.first, "authorize", kanban_owner=True)
        for fingerprint, audience in [("f"*64, KANBAN_INVENTORY_AUDIENCE), (FINGERPRINT,"other-app")]:
            with self.assertRaises(ValueError):
                self.consume(self.first, fingerprint=fingerprint, audience=audience)
        self.assertEqual(self.reads, [])
        self.assertEqual(self.consume(self.first)["value"], "synthetic-a")
        self.parent.sealed = True
        with self.assertRaises(ValueError):
            self.consume(self.first)
        self.parent.sealed = False
        self.now += 46
        with self.assertRaises(ValueError):
            self.consume(self.first)
        self.assertEqual(len(self.reads), 1)
        self.profiles.authorization(self.first, "suspend", kanban_owner=True)
        with self.assertRaises(ValueError):
            self.consume(self.first)

    def test_central_console_reuses_existing_pair_and_generic_policy(self):
        # Validate two consumer types on the real policy implementation.
        # The fixture supplies only cryptographic storage/peer plumbing.
        portal = "1" * 64
        central = "2" * 64
        facade = ExternalProfileAdmin(self.profiles, portal, console_profiles=self.profiles)

        def execute(operation, **payload):
            principal = payload.pop("principal", OWNER)
            peer = payload.pop("peer", central)
            return facade.execute(peer, {"operation": operation, "principal": principal, **payload})

        @contextmanager
        def fixture_identity(client, profile, role, path):
            self.assertTrue(path.is_file())
            yield profile.path

        class FixtureStore:
            def __init__(inner, client, profile):
                inner.path = profile.path
            def intake(inner, token, value):
                self.values[token] = value
                return {"state":"stored", "version":1}

        def create_distinct(path):
            if not path.exists():
                save(path, b"fixture-key-" + path.name.encode())
            return "public-" + path.name

        with patch.object(facade,"allows",side_effect=lambda pin: pin in (portal,central)), \
             patch("external_profiles.keypair",side_effect=create_distinct), \
             patch("external_profiles.identity",side_effect=fixture_identity), \
             patch("external_profiles.ExternalCredentialStore",side_effect=FixtureStore), \
             patch("external_profiles.metadata_state",side_effect=lambda _, profile, token: "stored" if token in self.values else "empty"):
            with self.assertRaises(ValueError):
                execute("access_list",principal="f"*32)
            with self.assertRaises(ValueError):
                execute("access_list",peer=portal)
            with self.assertRaises(ValueError):
                execute("list")   # No broader legacy Portal operations for the Central certificate.
            old = self.profiles.prepare_kanban_inventory_pair(self.params())
            saved = (self.root / self.first / "contract.json").read_bytes()
            self.assertEqual(execute("access_prepare_pair",binding=self.params()),old)
            self.assertEqual((self.root / self.first / "contract.json").read_bytes(),saved)
            self.assertEqual(execute("access_authorize",profile=self.first)["state"],"active")
            contract = {"service":"storage","consumer":"reports","credential":"daily",
                        "label":"Relatórios diários","purpose":"Consulta de relatórios",
                        "scope":["read"],"audience":"reports","fingerprint":"3"*64,"expires_at":NOW+7200}
            with self.assertRaises(ValueError):
                execute("access_prepare",contract={**contract,"fingerprint":central})
            other = execute("access_prepare",contract=contract)["id"]
            self.gate_ok = False
            with self.assertRaises(ValueError):
                execute("access_store",profile=other,value="fixture-secret-not-in-list")
            self.gate_ok = True
            self.assertEqual(execute("access_store",profile=other,value="fixture-secret-not-in-list"),
                             {"state":"stored","version":1})
            self.assertEqual(execute("access_authorize",profile=other)["state"],"active")
            rows = {row["id"]:row for row in execute("access_list")["profiles"]}
            self.assertEqual(rows[self.first]["audience"],KANBAN_INVENTORY_AUDIENCE)
            self.assertEqual(rows[other]["audience"],"reports")
            self.assertEqual(rows[other]["state"],"authorized")
            self.parent.sealed = True
            self.assertFalse(execute("access_list")["writable"])
            with self.assertRaises(ValueError):
                execute("access_suspend",profile=other)
            self.parent.sealed = False
            self.assertTrue(all(set(row)=={"id","label","state","audience","expires_at"} for row in rows.values()))
            self.assertNotIn("fixture-secret-not-in-list",json.dumps(rows))
            execute("access_suspend",profile=other)
            self.assertEqual({x["id"]:x["state"] for x in execute("access_list")["profiles"]}[other],"suspended")
            self.assertEqual({x["id"]:x["state"] for x in execute("access_list")["profiles"]}[self.first],"authorized")

    def test_owner_vault_only_view_after_central_pairing(self):
        class Recovery:
            def state(self):
                return {"phase":"INITIALIZED_SEALED","initialized":True,"sealed":True}
        # Do not require an already-paired certificate to keep the panel vault-only.
        # The bootstrap form stays reachable under Configuração do cofre.
        self.start_patch("owner_panel.render_central_identity_panel", return_value=
                         '<section><form id="central-identity-form"><button>Confiar na Central</button></form></section>')
        server = make_server(Recovery(), True, peer="127.0.0.1", bind=("127.0.0.1",0),
                             profile_admin=self.profiles, credential_admin_directory=self.root, vault_only=True)
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            req = Request(f"http://127.0.0.1:{server.server_port}/",headers={
                "X-Ingress-Path":"/api/hassio_ingress/synthetic", "X-Remote-User-Id":OWNER})
            with urlopen(req,timeout=5) as res:
                html = res.read().decode()
            self.assertIn("Cofre bloqueado",html)
            self.assertIn('data-action="unseal"',html)
            self.assertNotIn('aria-label="Seções do cofre"',html)
            self.assertNotIn('id="central"',html)
            self.assertNotIn('id="kanban"',html)
            self.assertIn('<details class="vault-configuration"><summary>Configuração do cofre</summary>',html)
            self.assertIn('<form id="central-identity-form">',html)
            self.assertNotIn('id="kanban-inventory-binding"',html)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)

    def test_owner_ingress_with_swap_offers_only_scoped_controls_and_keeps_csrf(self):
        class Recovery:
            def state(self):
                return {"phase":"BOOTSTRAP_COMPLETE","initialized":True,"sealed":False}
            def readiness(self, active):
                assert active
        class Strict:
            def allowed(self):
                return False
            def preflight(self):
                from owner_recovery import RecoveryError
                raise RecoveryError("MEMORY_PREFLIGHT_BLOCKED")
        self.profiles.kanban_preflight = lambda: {"state":"SWAP_DETECTED"}
        self.gate_ok = False
        server = make_server(Recovery(), True, peer="127.0.0.1", gate=Strict(),
                             profile_admin=self.profiles, bind=("127.0.0.1",0))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = "/api/hassio_ingress/fixture-session"
            host = "127.0.0.1:" + str(server.server_port)
            def read(principal):
                headers = {"X-Ingress-Path":base,"X-Remote-User-Id":principal}
                with urlopen(Request("http://"+host+"/",headers=headers),timeout=5) as response:
                    return response.read().decode(), headers
            page, headers = read(OWNER)
            self.assertIn('id="kanban-inventory-binding"',page)
            self.assertIn("credenciais em memória ainda podem ir para o disco",page)
            self.assertNotIn('id="external-registration"',page)
            other_page, _ = read("f"*32)
            self.assertNotIn('id="kanban-inventory-binding"',other_page)
            csrf = json.loads(re.search(r'const csrf=(".*?");',page)[1])
            def post(payload, *, nonce=None):
                req = Request("http://"+host+base+"/external-admin", data=json.dumps(payload).encode(), method="POST",
                              headers={**headers,"Origin":"https://"+host,"Content-Type":"application/json","X-Owner-CSRF":csrf if nonce is None else nonce})
                try:
                    with urlopen(req,timeout=5) as response:
                        return response.status
                except HTTPError as exc:
                    exc.close()
                    return exc.code
            payload = {"operation":"prepare_kanban_inventory_pair","binding":self.params()}
            self.assertEqual(post(payload,nonce="forged"),403)
            self.assertEqual(self.roles,[])
            self.assertEqual(post(payload),200)
            page, _ = read(OWNER)
            self.assertIn("Autorizar leitura",page)
            csrf = json.loads(re.search(r'const csrf=(".*?");',page)[1])
            self.assertEqual(post({"operation":"authorize","profile":self.first}),409)
            page, _ = read(OWNER)
            csrf = json.loads(re.search(r'const csrf=(".*?");',page)[1])
            self.assertEqual(post({"operation":"kanban_inventory_authorization","action":"authorize",
                                   "profile":self.first}),200)
            self.assertEqual(self.consume(self.first)["value"],"synthetic-a")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_no_rebind_or_bypass_of_admin_scope_risk_and_source_marker(self):
        admin = ExternalProfileAdmin(self.profiles, "a"*64)
        with self.assertRaises(ValueError):
            admin.execute("a"*64, {"principal":OWNER,"operation":"prepare_kanban_inventory_pair","binding":self.params()})
        self.gate_ok = False
        with self.assertRaises(ValueError):
            self.profiles.prepare_kanban_inventory_pair(self.params())
        self.gate_ok = True
        self.parent.sealed = True
        with self.assertRaises(ValueError):
            self.profiles.prepare_kanban_inventory_pair(self.params())
        self.parent.sealed = False
        self.profiles.prepare_kanban_inventory_pair(self.params())
        self.profiles.authorization(self.first, "authorize")
        with self.assertRaises(ValueError):
            self.profiles.prepare_kanban_inventory_pair({**self.params(),"fingerprint":"f"*64})
        (self.root/self.first/"inventory-source.json").unlink()
        with self.assertRaises(ValueError):
            self.consume(self.first)
        self.assertEqual(self.reads, [])

if __name__ == "__main__":
    main()
