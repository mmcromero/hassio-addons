"""Isolated lifecycle checks with synthetic adapters and fake KV."""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from credential_journal import CredentialJournal
from portal_grants import PortalGrants

from credential_lifecycle import Contract, Lifecycle
from provision import Request, digest, kanban_grant, prepare_issue
from n8n_lifecycle import APIError, SecureN8n


class Vault:
    def __init__(self, events):
        self.events = events
        self.data = {}

    def put(self, path, identity, payload):
        if "/metadata/" in path:
            assert identity == "issuer"
        elif "/data/" in path:
            assert identity == "issuer"
            if payload["options"] != {"cas": 0} or path in self.data:
                raise ValueError("CAS")
            self.data[path] = payload["data"]
        else:
            assert identity == "revoker" and payload == {"versions": [1]}
            self.events.append("destroy")

    def request(self, path, identity):
        assert identity == ("reader:" + path.rsplit("/", 1)[1])
        return {"data": {"data": self.data[path]}}


class Destination:
    def __init__(self, events):
        self.events = events
        self.denied = True
        self.publish_failed = False

    def publish(self, meta):
        assert "token" not in meta
        self.events.append("publish")
        if self.publish_failed:
            raise TimeoutError("synthetic fixture")

    def deny(self, meta):
        self.events.append("deny")
        return self.denied


class SyntheticDelivery:
    def __init__(self, events, storage):
        self.events = events
        self.storage = storage

    def provision(self, meta, token):
        assert digest(token) == meta["token_hash"]
        self.events.append("deliver")
        self.storage[meta["lease_id"]] = token
        return {"credential_id": meta["lease_id"]}

    def revoke(self, meta, receipt, destination_denied):
        assert destination_denied and receipt["credential_id"] == meta["lease_id"]
        self.events.append("remove")
        self.storage.pop(meta["lease_id"], None)
        return {"state": "consumer_absent"}


class SimulatedN8n(SecureN8n):
    def __init__(self, events, storage):
        self.events = events
        self.storage = storage

    def _request(self, path, method="GET", data=None, idempotency=None):
        if path == "credentials/schema/httpHeaderAuth":
            return {"properties": {"name": {}, "value": {}}}
        if method == "POST":
            self.events.append("deliver")
            record = {key: data[key] for key in ("id", "name", "type")}
            record.update(isManaged=False, isGlobal=False)
            self.storage[data["id"]] = record
            return record
        credential_id = path.rsplit("/", 1)[1]
        if credential_id not in self.storage:
            raise APIError(404)
        if method == "DELETE":
            self.events.append("remove")
            return self.storage.pop(credential_id)
        return self.storage[credential_id]


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.journal = CredentialJournal(self.directory)
        self.destination = Destination(self.events)
        self.vault = Vault(self.events)
        self.lifecycle = Lifecycle(
            self.vault, "issuer", "revoker", lambda meta: "reader:" + meta["lease_id"],
            self.revoke_consumer_identity, self.journal,
        )

    def revoke_consumer_identity(self, meta):
        self.events.append("revoke_reader")
        return True

    def test_two_contracts_use_same_lifecycle(self):
        for consumer, adapter in (("n8n", SimulatedN8n), ("worker", SyntheticDelivery)):
            with self.subTest(consumer=consumer):
                self.events.clear()
                storage = {}
                contract = Contract(Request("service", consumer, "test", 60),
                                    self.destination, adapter(self.events, storage))
                meta = self.lifecycle.start(contract, consumer)
                receipt = self.lifecycle.deliver(contract, consumer, meta["lease_id"])
                stored_token = self.vault.data["provision/data/services/service/" + meta["lease_id"]]["token"]
                self.assertNotIn(stored_token, repr(CredentialJournal(self.directory).read(meta["lease_id"])))
                self.assertEqual(receipt, self.lifecycle.deliver(contract, consumer, meta["lease_id"]))
                self.lifecycle.revoke(contract, consumer, meta["lease_id"])
                self.lifecycle.revoke(contract, consumer, meta["lease_id"])
                self.assertEqual(self.events, ["deliver", "publish", "deny", "remove", "revoke_reader", "destroy"])
                self.assertEqual(storage, {})

    def test_issuance_timeout_after_write_recovers_same_lease(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        put = self.vault.put

        def uncertain(path, identity, payload):
            put(path, identity, payload)
            if "/data/" in path:
                raise TimeoutError("fixture")

        self.vault.put = uncertain
        with self.assertRaises(TimeoutError):
            self.lifecycle.start(contract, "worker")
        [(lease_id, phase)] = self.journal.pending()
        self.assertEqual(phase, "issuing")
        receipt = self.lifecycle.deliver(contract, "worker", lease_id)
        self.assertEqual(receipt["credential_id"], lease_id)
        self.assertEqual(len(self.vault.data), 1)

    def test_legacy_cleanup_requires_proof_and_does_not_adopt(self):
        grant_dir = self.journal.path.parent
        denied = False
        target = PortalGrants(grant_dir, "fixture-21", lambda _: denied)
        delivery = SimulatedN8n(self.events, {})
        contract = target.contract(delivery, 120)
        meta, token = prepare_issue(contract.request)
        lease = meta["lease_id"]
        self.journal.record(meta, "issued", None)
        self.journal.record(meta, "delivery_pending", None)
        receipt = delivery.provision(meta, token)
        self.journal.record(meta, "consumer_created", receipt)
        grant = kanban_grant(meta, target._scope())["grants"][0]
        target._update(grant, True)
        self.journal.record(meta, "grant_published", receipt)
        with self.assertRaises(ValueError):
            self.lifecycle.revoke(contract, "n8n", lease)
        with self.assertRaises(ValueError):
            self.lifecycle.reconcile_legacy(contract, "n8n", lease, "a" * 64, lambda *_: None)
        self.assertIsNone(self.journal.legacy_cleanup(lease))
        with self.assertRaises(ValueError):
            self.lifecycle.reconcile_legacy(contract, "n8n", lease, "a" * 64, lambda *_: receipt)
        self.assertEqual(self.journal.read(lease)[1], "revocation_pending")
        self.assertEqual(target.read_active(), [])
        denied = True
        outcome = self.lifecycle.reconcile_legacy(contract, "n8n", lease, "a" * 64, lambda *_: None)
        self.assertEqual(outcome["state"], "destroyed")
        self.assertNotIn("contract_hash", self.journal.read(lease)[0])
        self.assertIsNone(delivery.get(receipt["credential_id"]))

    def test_issuance_absence_requires_authoritative_proof(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        def unavailable(*args):
            raise TimeoutError("fixture")
        self.vault.put = unavailable
        operation = "3" * 32
        with self.assertRaises(TimeoutError):
            self.lifecycle.start(contract, "worker", operation_id=operation)
        [(lease, _)] = self.journal.pending()
        with self.assertRaises(ValueError):
            self.lifecycle.reconcile_absent(contract, "worker", lease, lambda _: False)
        self.lifecycle.reconcile_absent(contract, "worker", lease, lambda _: not self.vault.data)
        self.assertEqual(self.journal.pending(), [])
        self.assertEqual(self.journal.read(lease)[1], "issuance_absent")
        self.assertEqual(self.lifecycle.start(contract, "worker", operation_id=operation)["lease_id"], lease)
        with self.assertRaises(ValueError):
            self.lifecycle.deliver(contract, "worker", lease)

    def test_timeout_before_write_cannot_duplicate_after_reopen(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        put = self.vault.put
        operation_id = "1" * 32
        def unavailable(*args):
            raise TimeoutError("fixture")
        self.vault.put = unavailable
        with self.assertRaises(TimeoutError):
            self.lifecycle.start(contract, "worker", operation_id=operation_id)
        [(lease_id, phase)] = self.journal.pending()
        self.assertEqual(phase, "issuing")
        self.lifecycle.journal = CredentialJournal(self.directory)
        self.vault.put = put
        self.assertEqual(self.lifecycle.start(contract, "worker", operation_id=operation_id)["lease_id"], lease_id)
        self.assertEqual(self.vault.data, {})

    def test_scope_is_bound_and_rotation_requires_consumer_confirmation(self):
        delivery = SyntheticDelivery(self.events, {})
        request = Request("service", "worker", "test", 60)
        contract = Contract(request, self.destination, delivery, "worker", ("read",))
        old = self.lifecycle.start(contract, "worker")["lease_id"]
        new = self.lifecycle.start(contract, "worker")["lease_id"]
        changed = Contract(request, self.destination, delivery, "worker", ("write",))
        with self.assertRaises(ValueError):
            self.lifecycle.deliver(changed, "worker", old)
        for lease in (old, new):
            self.lifecycle.deliver(contract, "worker", lease)
        with self.assertRaises(ValueError):
            self.lifecycle.finish_rotation(contract, "worker", old, new, lambda *_: False)
        self.assertIn(old, delivery.storage)
        self.lifecycle.finish_rotation(contract, "worker", old, new, lambda *_: True)
        self.assertEqual(set(delivery.storage), {new})

    def test_pilot_grant_file_contains_only_hash_and_fixed_scope(self):
        portal = PortalGrants(self.directory, "fixture-21",
                              lambda meta: not json.loads(portal.path.read_text())["grants"])
        contract = portal.contract(SimulatedN8n(self.events, {}), 60)
        meta = self.lifecycle.start(contract, "n8n")
        self.lifecycle.deliver(contract, "n8n", meta["lease_id"])
        [grant] = json.loads(portal.path.read_text())["grants"]
        self.assertEqual(grant["tokenHash"], meta["token_hash"])
        self.assertEqual(grant["repositoryId"], "R_kgDOWD-y9Q")
        self.assertEqual(grant["actor"], "homologacao-17")
        self.assertNotIn("token", grant)
        self.lifecycle.revoke(contract, "n8n", meta["lease_id"])
        self.assertEqual(json.loads(portal.path.read_text())["grants"], [])

    def test_concurrent_delivery_records_one_remote_write(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        lease_id = self.lifecycle.start(contract, "worker")["lease_id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.lifecycle.deliver, contract, "worker", lease_id)
            second = pool.submit(self.lifecycle.deliver, contract, "worker", lease_id)
            self.assertEqual(first.result(), second.result())
        self.assertEqual(self.events, ["deliver", "publish"])

    def test_journal_rejects_duplicate_transition_and_extra_fields(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        meta = self.lifecycle.start(contract, "worker")
        other = CredentialJournal(self.directory)
        self.journal.record(meta, "delivery_pending", None)
        with self.assertRaises(ValueError):
            other.record(meta, "delivery_pending", None)
        with self.assertRaises(ValueError):
            other.record(meta, "consumer_created", {"credential_id": meta["lease_id"],
                                                    "unexpected": "synthetic"})
        self.assertEqual(other.read(meta["lease_id"])[1], "delivery_pending")

    def test_publish_timeout_retries_without_new_delivery(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        meta = self.lifecycle.start(contract, "worker")
        lease_id = meta["lease_id"]
        self.destination.publish_failed = True
        with self.assertRaises(TimeoutError):
            self.lifecycle.deliver(contract, "worker", lease_id)
        self.assertEqual(self.journal.read(lease_id)[1], "consumer_created")
        self.destination.publish_failed = False
        self.lifecycle.deliver(contract, "worker", lease_id)
        self.assertEqual(self.events, ["deliver", "publish", "publish"])

    def test_ambiguous_delivery_blocks_automatic_retry(self):
        class AmbiguousDelivery(SyntheticDelivery):
            def provision(self, meta, token):
                super().provision(meta, token)
                raise TimeoutError("synthetic fixture")

        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, AmbiguousDelivery(self.events, {}))
        lease_id = self.lifecycle.start(contract, "worker")["lease_id"]
        with self.assertRaises(TimeoutError):
            self.lifecycle.deliver(contract, "worker", lease_id)
        self.assertEqual(self.journal.read(lease_id)[1], "delivery_pending")
        with self.assertRaises(ValueError):
            self.lifecycle.deliver(contract, "worker", lease_id)
        self.assertEqual(self.events, ["deliver"])

    def test_failed_denial_keeps_credential_and_kv(self):
        contract = Contract(Request("service", "worker", "test", 60),
                            self.destination, SyntheticDelivery(self.events, {}))
        with self.assertRaises(ValueError):
            self.lifecycle.start(contract, "other")
        self.assertEqual(self.vault.data, {})
        meta = self.lifecycle.start(contract, "worker")
        with self.assertRaises(ValueError):
            self.lifecycle.deliver(contract, "other", meta["lease_id"])
        self.lifecycle.deliver(contract, "worker", meta["lease_id"])
        self.destination.denied = False
        with self.assertRaises(ValueError):
            self.lifecycle.revoke(contract, "worker", meta["lease_id"])
        self.assertEqual(self.events, ["deliver", "publish", "deny"])


if __name__ == "__main__":
    unittest.main()
