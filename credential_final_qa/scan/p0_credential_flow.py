"""Reusable P0 assisted credential provisioning, verification, and rollback flow.

Connects existing OpenBao KV v2 storage, CredentialLifecycle, SecureN8n native
httpHeaderAuth delivery, hash-only PortalGrants, and MCP endpoint verification
without requiring a custom n8n node or a persistent n8n admin API key.
"""
from __future__ import annotations

import http.client
import json
import secrets
import socket
import ssl
import urllib.parse
from dataclasses import dataclass

from credential_lifecycle import Contract, Lifecycle
from provision import HEX, NAME, Request, check


MCP_PROTOCOL = "2025-11-25"
DEFAULT_KANBAN_SCOPE = {
    "actor": "homologacao-17",
    "projectId": "poc-kanban-mcp-001",
    "repository": "mmcromero/poc-kanban-mcp-001",
    "repositoryId": "R_kgDOWD-y9Q",
    "operations": ["discover", "get_board", "get_card", "verify"],
}


@dataclass(frozen=True)
class ConsumerTarget:
    """Explicitly bound target contract for a credential consumer."""
    service: str
    consumer: str
    audience: str
    contract_id: str
    ttl: int
    scope: tuple[str, ...]

    def to_contract(self, destination, delivery) -> Contract:
        req = Request(self.service, self.consumer, self.audience, self.ttl)
        req.validate()
        check(NAME.fullmatch(self.contract_id))
        return Contract(req, destination, delivery, self.contract_id, self.scope)


def default_kanban_target(ttl: int = 900) -> ConsumerTarget:
    """Return the bound P0 target for MCP Kanban Issue #17 (fixture #21)."""
    return ConsumerTarget(
        service="portal-kanban-mcp",
        consumer="n8n",
        audience="portal-governanca",
        contract_id="kanban-fixture-21",
        ttl=ttl,
        scope=(
            DEFAULT_KANBAN_SCOPE["actor"],
            DEFAULT_KANBAN_SCOPE["projectId"],
            DEFAULT_KANBAN_SCOPE["repository"],
            DEFAULT_KANBAN_SCOPE["repositoryId"],
            "/internal/kanban-mcp",
            *DEFAULT_KANBAN_SCOPE["operations"],
        ),
    )


def _mcp_connection(mcp_url: str, *, ca: str | None = None, connect_host: str | None = None):
    parsed = urllib.parse.urlsplit(mcp_url)
    check(parsed.scheme in ("https", "http") and parsed.hostname and parsed.path == "/internal/kanban-mcp")
    check(not (parsed.username or parsed.password or parsed.query or parsed.fragment))
    host = parsed.hostname
    target_host = connect_host or host
    if parsed.scheme == "https":
        port = parsed.port or 443
        ctx = ssl.create_default_context(cafile=ca)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        conn = http.client.HTTPSConnection(host, port, timeout=15, context=ctx)
        conn._create_connection = (
            lambda address, timeout, source_address: socket.create_connection((target_host, port), timeout, source_address)
        )
        return conn, parsed.path
    # Local loopback HTTP is permitted only for isolated laboratory tests on 127.0.0.1/::1.
    check(host in ("127.0.0.1", "localhost", "::1"))
    port = parsed.port or 80
    return http.client.HTTPConnection(target_host, port, timeout=15), parsed.path


def _mcp_post(mcp_url: str, token: str, body: dict, *, ca: str | None = None,
              connect_host: str | None = None, session_id: str | None = None) -> tuple[int, dict, str | None]:
    check(isinstance(token, str) and HEX.fullmatch(token))
    conn, path = _mcp_connection(mcp_url, ca=ca, connect_host=connect_host)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if session_id is not None:
        headers["Mcp-Session-Id"] = session_id
        headers["Mcp-Protocol-Version"] = MCP_PROTOCOL
    try:
        conn.request("POST", path, body=json.dumps(body).encode("utf-8"), headers=headers)
        resp = conn.getresponse()
        sid = resp.getheader("Mcp-Session-Id")
        if resp.status in (202, 204):
            return resp.status, {}, sid
        raw = resp.read(262145)
        check(len(raw) <= 262144)
        parsed = json.loads(raw.decode("utf-8")) if raw else {}
        return resp.status, parsed, sid
    finally:
        conn.close()


def probe_kanban_mcp(mcp_url: str, token: str, *, ca: str | None = None,
                     connect_host: str | None = None, expected_tools: list[str] | None = None) -> dict:
    """Verify authenticated MCP handshake, tool scope, and read-only discover/verify."""
    init_req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": MCP_PROTOCOL, "capabilities": {}, "clientInfo": {"name": "p0-probe", "version": "1.0"}},
    }
    status, data, sid = _mcp_post(mcp_url, token, init_req, ca=ca, connect_host=connect_host)
    check(status == 200 and isinstance(sid, str) and len(sid) >= 16)
    check(data.get("result", {}).get("protocolVersion") == MCP_PROTOCOL)

    notif_req = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    n_status, _, _ = _mcp_post(mcp_url, token, notif_req, ca=ca, connect_host=connect_host, session_id=sid)
    check(n_status == 202)

    list_status, list_data, _ = _mcp_post(
        mcp_url, token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ca=ca, connect_host=connect_host, session_id=sid,
    )
    check(list_status == 200)
    tools = [t["name"] for t in (list_data.get("result", {}).get("tools") or [])]
    if expected_tools is not None:
        check(sorted(tools) == sorted(expected_tools))

    disc_status, disc_data, _ = _mcp_post(
        mcp_url, token,
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "kanban_discover", "arguments": {}}},
        ca=ca, connect_host=connect_host, session_id=sid,
    )
    check(disc_status == 200 and not disc_data.get("error"))
    return {"status": "authenticated_ok", "tools": tools, "session_verified": True}


def probe_kanban_denial(mcp_url: str, token: str, *, ca: str | None = None,
                        connect_host: str | None = None) -> bool:
    """Prove that the MCP endpoint rejects the bearer (401/403) after revocation/expiry."""
    init_req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": MCP_PROTOCOL, "capabilities": {}, "clientInfo": {"name": "p0-probe", "version": "1.0"}},
    }
    status, _, _ = _mcp_post(mcp_url, token, init_req, ca=ca, connect_host=connect_host)
    return status in (401, 403)


class P0CredentialFlow:
    """Coordinates P0 issuance, delivery, Portal grant publishing, verification, and rollback."""

    def __init__(self, lifecycle: Lifecycle, contract: Contract):
        self.lifecycle = lifecycle
        self.contract = contract

    def issue_and_deliver(self, *, operation_id: str | None = None) -> dict:
        """Issue in OpenBao, deliver to native consumer, and publish hash-only Portal grant."""
        op_id = operation_id or secrets.token_hex(16)
        consumer = self.contract.request.consumer
        meta = self.lifecycle.start(self.contract, consumer, operation_id=op_id)
        try:
            receipt = self.lifecycle.deliver(self.contract, consumer, meta["lease_id"])
        except Exception:
            self.rollback(meta["lease_id"])
            raise
        return {
            "status": "active",
            "lease_id": meta["lease_id"],
            "token_hash": meta["token_hash"],
            "issued_at": meta["issued_at"],
            "expires_at": meta["expires_at"],
            "contract_hash": meta.get("contract_hash"),
            "credential_id": receipt.get("credential_id"),
            "credential_name": receipt.get("name"),
            "credential_type": receipt.get("type"),
        }

    def revoke_and_cleanup(self, lease_id: str) -> dict:
        """Revoke Portal grant (with denial proof), delete consumer credential, and destroy KV."""
        return self.lifecycle.revoke(self.contract, self.contract.request.consumer, lease_id)

    def rollback(self, lease_id: str, *, prove_owner=None) -> dict:
        """Never manufacture ownership or erase evidence of uncertain delivery.

        A trusted consumer proof is required to recover an unjournaled creation.
        Until then deny the destination and preserve the durable pending phase.
        """
        lifecycle = self.lifecycle
        contract = self.contract
        with lifecycle.journal.operation():
            meta, phase, receipt = lifecycle.journal.read(lease_id)
            lifecycle._authorize(contract, contract.request.consumer, meta)
            if phase == "destroyed":
                return {"lease_id": lease_id, "state": "destroyed", "destination_revocation_confirmed": True}
            if phase in ("consumer_created", "grant_published", "revocation_pending", "destination_denied", "consumer_removed"):
                return lifecycle._revoke(contract, contract.request.consumer, lease_id)
            check(phase in ("issuing", "issued", "delivery_pending"))
            # Ownership proof must be independent of an active destination grant.
            # Deny first; a failed proof must never trigger a consumer DELETE.
            check(contract.destination.deny(meta) is True)
            if phase == "delivery_pending" and prove_owner is not None:
                verified = contract.delivery.prove_ownership(meta, prove_owner)
                lifecycle.journal.record(meta, "consumer_created", verified)
                return lifecycle._revoke(contract, contract.request.consumer, lease_id)
            # An absent GET is not proof that a timed-out POST cannot complete.
            # Keep the journal and KV for authoritative reconciliation.
            return {"lease_id": lease_id, "state": "reconciliation_required",
                    "destination_revocation_confirmed": True}
