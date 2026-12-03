"""Consolidated P0 credential flow tests (issuance, n8n delivery, hash-only grant, MCP, revocation, rollback)."""
from __future__ import annotations

import hashlib
import http.server
import json
import re
import secrets
import threading
import unittest
from contextlib import contextmanager

from credential_lifecycle import Lifecycle
from n8n_lifecycle import SecureN8n
from p0_credential_flow import (
    DEFAULT_KANBAN_SCOPE,
    P0CredentialFlow,
    default_kanban_target,
    probe_kanban_denial,
    probe_kanban_mcp,
)
from provision import HEX, digest, kanban_grant


class _MemVault:
    """In-memory OpenBao KV v2 + ACL simulator enforcing CAS=0, issuer-no-read, consumer-read, and revoker-destroy."""

    def __init__(self) -> None:
        self.kv: dict[str, dict] = {}
        self.audit: list[dict] = []
        self.active_readers: set[str] = set()

    def put(self, path: str, identity: str, body: dict) -> dict:
        self.audit.append({"op": "put", "path": path, "identity": identity})
        if path.startswith("provision/metadata/"):
            assert identity == "issuer"
            key = path.removeprefix("provision/metadata/")
            self.kv.setdefault(key, {})["meta"] = body
            return {}
        if path.startswith("provision/data/"):
            assert identity == "issuer"
            key = path.removeprefix("provision/data/")
            entry = self.kv.setdefault(key, {})
            if body.get("options", {}).get("cas") == 0 and "data" in entry:
                raise RuntimeError("CAS_CONFLICT")
            entry["data"] = body["data"]
            return {}
        if path.startswith("provision/destroy/"):
            assert identity == "revoker"
            key = path.removeprefix("provision/destroy/")
            if key in self.kv:
                self.kv[key]["destroyed"] = True
                self.kv[key].pop("data", None)
            return {}
        raise AssertionError(f"unexpected vault put: {path}")

    def request(self, path: str, identity: str) -> dict:
        self.audit.append({"op": "get", "path": path, "identity": identity})
        assert path.startswith("provision/data/")
        key = path.removeprefix("provision/data/")
        assert identity == f"reader:{key.rsplit('/', 1)[-1]}"
        assert identity in self.active_readers
        entry = self.kv.get(key) or {}
        if entry.get("destroyed") or "data" not in entry:
            raise RuntimeError("KV_ABSENT_OR_DESTROYED")
        return {"data": {"data": entry["data"]}}


class _MemJournal:
    def __init__(self) -> None:
        self.rows: dict[str, tuple[dict, str, dict | None]] = {}
        self.ops: dict[tuple[str, str], str] = {}
        self.events: list[dict] = []

    @contextmanager
    def operation(self):
        yield

    def issuance(self, binding: str, operation_id: str) -> str | None:
        return self.ops.get((binding, operation_id))

    def record(self, meta: dict, phase: str, receipt: dict | None, *, operation_id: str | None = None) -> None:
        lid = meta["lease_id"]
        if operation_id is not None:
            self.ops[(meta["contract_hash"], operation_id)] = lid
        self.rows[lid] = (dict(meta), phase, dict(receipt) if receipt else None)
        self.events.append({"lease_id": lid, "phase": phase, "token_hash": meta["token_hash"]})

    def read(self, lease_id: str):
        return self.rows[lease_id]


class _MemGrants:
    def __init__(self, mcp_url: str) -> None:
        self.grants: list[dict] = []
        self.mcp_url = mcp_url
        self.last_token: str | None = None

    def publish(self, meta: dict) -> None:
        grant = kanban_grant(meta, DEFAULT_KANBAN_SCOPE)["grants"][0]
        if not any(g["tokenHash"] == grant["tokenHash"] for g in self.grants):
            self.grants.append(grant)

    def deny(self, meta: dict) -> bool:
        self.grants = [g for g in self.grants if g["tokenHash"] != meta["token_hash"]]
        if self.last_token is not None:
            return probe_kanban_denial(self.mcp_url, self.last_token)
        return True


class _FakeN8nDelivery:
    """In-memory n8n 2.47.3 credential store matching SecureN8n interface."""

    def __init__(self) -> None:
        self.creds: dict[str, dict] = {}
        self.fail_on_provision = False

    def identity(self, meta: dict) -> dict:
        return SecureN8n.identity(meta)

    def get(self, cid: str):
        return self.creds.get(cid)

    def provision(self, meta: dict, token: str) -> dict:
        if self.fail_on_provision:
            raise RuntimeError("N8N_UNAVAILABLE")
        ident = self.identity(meta)
        assert HEX.fullmatch(token) and digest(token) == meta["token_hash"]
        self.creds[ident["id"]] = {
            **ident,
            "isManaged": False,
            "isGlobal": False,
            "data": {"name": "Authorization", "value": f"Bearer {token}"},
        }
        return {"lease_id": meta["lease_id"], "credential_id": ident["id"], "name": ident["name"],
                "type": ident["type"], "state": "consumer_created_verified"}

    def revoke(self, meta: dict, receipt: dict, destination_denied: bool) -> dict:
        assert destination_denied is True
        ident = self.identity(meta)
        self.creds.pop(ident["id"], None)
        return {"credential_id": ident["id"], "state": "consumer_deleted_verified"}


def _make_inprocess_mcp_post(grants_store: _MemGrants):
    sessions: dict[str, str] = {}

    def _post(mcp_url: str, token: str, body: dict, *, ca=None, connect_host=None, session_id=None):
        assert mcp_url.endswith("/internal/kanban-mcp")
        if not isinstance(token, str) or not HEX.fullmatch(token):
            return 401, {"error": "denied"}, None
        th = hashlib.sha256(token.encode("ascii")).hexdigest()
        grant = next((g for g in grants_store.grants if g["tokenHash"] == th), None)
        if grant is None:
            return 401, {"error": "denied"}, None
        method = body.get("method")
        if method == "initialize":
            sid = secrets.token_hex(16)
            sessions[sid] = th
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2025-11-25"}}, sid
        if method == "notifications/initialized":
            return 202, {}, None
        if method == "tools/list":
            tools = [{"name": f"kanban_{op}"} for op in grant["operations"]]
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": tools}}, None
        if method == "tools/call":
            return 200, {"jsonrpc": "2.0", "id": body["id"], "result": {"content": [{"type": "text", "text": "{\"status\":\"confirmed\"}"}]}}, None
        return 400, {"error": "bad_request"}, None

    return _post


class P0CredentialFlowTests(unittest.TestCase):
    def test_p0_full_lifecycle_issue_deliver_mcp_revoke_and_no_leak(self) -> None:
        from unittest.mock import patch
        import p0_credential_flow as p0_mod

        vault = _MemVault()
        journal = _MemJournal()
        mcp_url = "https://portal.local/internal/kanban-mcp"
        grants_placeholder = _MemGrants(mcp_url)
        self.enterContext(patch.object(p0_mod, "_mcp_post", side_effect=_make_inprocess_mcp_post(grants_placeholder)))

        delivery = _FakeN8nDelivery()
        target = default_kanban_target(ttl=900)
        contract = target.to_contract(grants_placeholder, delivery)

        def reader_id(meta):
            rid = f"reader:{meta['lease_id']}"
            vault.active_readers.add(rid)
            return rid

        def retire_reader(meta):
            vault.active_readers.discard(f"reader:{meta['lease_id']}")
            return True

        def revoke_reader(meta):
            vault.active_readers.discard(f"reader:{meta['lease_id']}")
            return True

        lifecycle = Lifecycle(vault, "issuer", "revoker", reader_id, revoke_reader, journal, retire_reader=retire_reader)
        flow = P0CredentialFlow(lifecycle, contract)

        # 1-4: Issue in OpenBao, deliver to n8n, publish hash-only grant
        receipt = flow.issue_and_deliver(operation_id="op_p0_kanban_001")
        assert receipt["status"] == "active"
        assert HEX.fullmatch(receipt["token_hash"])
        assert len(grants_placeholder.grants) == 1
        assert grants_placeholder.grants[0]["tokenHash"] == receipt["token_hash"]

        # Retrieve raw bearer from n8n native store (simulating n8n runtime) to prove MCP consumption
        cred = delivery.get(receipt["credential_id"])
        assert cred is not None
        raw_bearer = cred["data"]["value"].removeprefix("Bearer ")
        assert HEX.fullmatch(raw_bearer)
        assert hashlib.sha256(raw_bearer.encode("ascii")).hexdigest() == receipt["token_hash"]
        grants_placeholder.last_token = raw_bearer

        # Zero bearer leakage in receipt, journal, grant, or vault audit
        serialized = json.dumps({"receipt": receipt, "grants": grants_placeholder.grants, "events": journal.events, "audit": vault.audit})
        assert raw_bearer not in serialized

        # 5-6: Authenticated MCP consumption passes; wrong bearer is denied
        mcp_res = probe_kanban_mcp(mcp_url, raw_bearer, expected_tools=["kanban_discover", "kanban_get_board", "kanban_get_card", "kanban_verify"])
        assert mcp_res["session_verified"] is True
        assert probe_kanban_denial(mcp_url, "0" * 64) is True

        # 7: Revoke destination-first, then n8n, then OpenBao KV destroy
        rev = flow.revoke_and_cleanup(receipt["lease_id"])
        assert rev["state"] == "destroyed"
        assert rev["destination_revocation_confirmed"] is True
        assert delivery.get(receipt["credential_id"]) is None
        assert probe_kanban_denial(mcp_url, raw_bearer) is True

    def test_uncertain_delivery_never_deletes_unproven_credential(self):
        from unittest.mock import Mock
        from tempfile import TemporaryDirectory
        from credential_journal import CredentialJournal
        with TemporaryDirectory() as directory:
            vault = _MemVault()
            journal = CredentialJournal(directory)
            grants = _MemGrants("http://127.0.0.1:1/internal/kanban-mcp")
            delivery = _FakeN8nDelivery()
            delivery.fail_on_provision = True
            delivery.revoke = Mock(side_effect=AssertionError("unexpected delete"))
            delivery.prove_ownership = Mock(side_effect=RuntimeError("UNPROVEN"))
            contract = default_kanban_target().to_contract(grants, delivery)
            lifecycle = Lifecycle(vault, "issuer", "revoker",
                lambda m: (vault.active_readers.add(f"reader:{m['lease_id']}") or f"reader:{m['lease_id']}"),
                lambda m: True, journal)
            flow = P0CredentialFlow(lifecycle, contract)
            with self.assertRaisesRegex(RuntimeError, "N8N_UNAVAILABLE"):
                flow.issue_and_deliver(operation_id="a" * 32)
            lid, phase = journal.pending()[0]
            assert phase == "delivery_pending"
            meta, _, _ = journal.read(lid)
            identity = delivery.identity(meta)
            delivery.creds[identity["id"]] = {**identity, "isManaged": False, "isGlobal": False}
            assert flow.rollback(lid)["state"] == "reconciliation_required"
            with self.assertRaisesRegex(RuntimeError, "UNPROVEN"):
                flow.rollback(lid, prove_owner=lambda *_: False)
            delivery.revoke.assert_not_called()
            assert journal.read(lid)[1] == "delivery_pending"
            assert grants.grants == []

    def test_p0_rollback_on_uncertain_delivery_preserves_kv_and_leaves_no_grant(self) -> None:
        vault = _MemVault()
        journal = _MemJournal()
        grants = _MemGrants("http://127.0.0.1:1/internal/kanban-mcp")
        delivery = _FakeN8nDelivery()
        delivery.fail_on_provision = True
        contract = default_kanban_target(ttl=900).to_contract(grants, delivery)

        lifecycle = Lifecycle(
            vault, "issuer", "revoker",
            lambda m: (vault.active_readers.add(f"reader:{m['lease_id']}") or f"reader:{m['lease_id']}"),
            lambda m: (vault.active_readers.discard(f"reader:{m['lease_id']}") or True),
            journal,
            retire_reader=lambda m: (vault.active_readers.discard(f"reader:{m['lease_id']}") or True),
        )
        flow = P0CredentialFlow(lifecycle, contract)
        with self.assertRaisesRegex(RuntimeError, "N8N_UNAVAILABLE"):
            flow.issue_and_deliver(operation_id="op_p0_rollback_001")
        assert grants.grants == []
        lid = next(iter(journal.rows))
        _, phase, _ = journal.read(lid)
        assert phase == "delivery_pending"
        assert flow.rollback(lid)["state"] == "reconciliation_required"
