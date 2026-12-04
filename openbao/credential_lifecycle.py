"""Coordinate credential lifecycle with trusted destination and delivery adapters."""

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Protocol

from service_identity import service_token
from provision import NAME, Request, check, destroy_after_destination_revoked, prepare_issue, retrieve, store_issue


class Destination(Protocol):
    def publish(self, meta: dict) -> None:
        """Install only hash and allowed metadata and confirm readback."""

    def deny(self, meta: dict) -> bool:
        """Remove the grant and confirm denial, including existing sessions."""


class Delivery(Protocol):
    def provision(self, meta: dict, token: str) -> dict:
        """Store the bearer in the consumer and return a metadata-only receipt."""

    def revoke(self, meta: dict, receipt: dict, destination_denied: bool) -> dict:
        """Confirm removal of the credential described by the receipt."""


@dataclass(frozen=True)
class Contract:
    request: Request
    destination: Destination
    delivery: Delivery
    contract_id: str = "default"
    scope: tuple[str, ...] = ()

    def binding(self):
        self.request.validate()
        check(NAME.fullmatch(self.contract_id))
        check(isinstance(self.scope, tuple) and all(isinstance(value, str) for value in self.scope))
        payload = [self.contract_id, self.request.service, self.request.consumer,
                   self.request.audience, self.request.ttl, self.scope]
        return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode("ascii")).hexdigest()


class Lifecycle:
    """Register contracts in trusted code. The journal persists metadata only.

    A lease with an uncertain delivery requires reconciliation before proceeding.
    The trusted journal must implement record(meta, phase, receipt) and
    read(lease_id), returning the latest tuple. Writes must be durable.
    Its operation context serializes remote effects. Destination publish
    and deny must be safe to retry for the same lease.
    """

    def __init__(self, vault, issuer, revoker, consumer_identity, revoke_consumer_identity, journal, *, retire_reader=None):
        self.vault = vault
        self.issuer = issuer
        self.revoker = revoker
        self.consumer_identity = consumer_identity
        self.revoke_consumer_identity = revoke_consumer_identity
        self.journal = journal
        self.retire_reader = retire_reader

    def start(self, contract, authenticated_consumer, *, operation_id=None):
        request = contract.request
        request.validate()
        check(authenticated_consumer == request.consumer)
        binding = contract.binding()
        with self.journal.operation():
            if operation_id is not None:
                lease_id = self.journal.issuance(binding, operation_id)
                if lease_id is not None:
                    meta, _, _ = self.journal.read(lease_id)
                    return meta
            meta, token = prepare_issue(request, contract_hash=binding)
            self.journal.record(meta, "issuing", None, operation_id=operation_id)
            with service_token(self.issuer) as issuer:
                store_issue(self.vault, issuer, meta, token)
            self.journal.record(meta, "issued", None)
        return meta

    def deliver(self, contract, authenticated_consumer, lease_id):
        with self.journal.operation():
            return self._deliver(contract, authenticated_consumer, lease_id)

    def _deliver(self, contract, authenticated_consumer, lease_id):
        meta, phase, receipt = self.journal.read(lease_id)
        self._authorize(contract, authenticated_consumer, meta)
        if phase == "grant_published":
            return receipt
        if phase == "consumer_created":
            return self._publish(contract, meta, receipt)
        check(phase in ("issuing", "issued"))
        identity = self.consumer_identity(meta)
        try:
            token = retrieve(self.vault, identity, meta, authenticated_consumer)
        finally:
            if self.retire_reader is not None:
                check(self.retire_reader(meta) is True)
        if phase == "issuing":
            self.journal.record(meta, "issued", None)
        self.journal.record(meta, "delivery_pending", None)
        receipt = contract.delivery.provision(meta, token)
        self.journal.record(meta, "consumer_created", receipt)
        return self._publish(contract, meta, receipt)

    def restore_direct_consumer(self, contract, authenticated_consumer, lease_id):
        """Re-deliver the same still-active lease to its pinned consumer after restart.
        Never publish a new grant or revive a revoked lease."""
        check(contract.request.consumer == "portal-direct")
        return self.restore_consumer(contract, authenticated_consumer, lease_id)

    def restore_consumer(self, contract, authenticated_consumer, lease_id):
        """Trusted caller must explicitly enable idempotent delivery for this contract."""
        with self.journal.operation():
            meta, phase, receipt = self.journal.read(lease_id)
            self._authorize(contract, authenticated_consumer, meta)
            check(phase == "grant_published")
            check(meta["expires_at"] > int(time.time() * 1000))
            identity = self.consumer_identity(meta)
            try:
                token = retrieve(self.vault, identity, meta, authenticated_consumer)
                check(contract.delivery.provision(meta, token) == receipt)
            finally:
                if self.retire_reader is not None:
                    check(self.retire_reader(meta) is True)
            return receipt

    def reconcile_absent(self, contract, authenticated_consumer, lease_id, prove_absent):
        """Outside the write path, require authoritative proof that no version exists."""
        with self.journal.operation():
            meta, phase, _ = self.journal.read(lease_id)
            self._authorize(contract, authenticated_consumer, meta)
            check(phase == "issuing")
            check(prove_absent(meta) is True)
            self.journal.record(meta, "issuance_absent", None)

    def reconcile_delivery(self, contract, authenticated_consumer, lease_id, reconcile):
        """Require adapter-backed proof of both ownership and delivery."""
        with self.journal.operation():
            meta, phase, _ = self.journal.read(lease_id)
            self._authorize(contract, authenticated_consumer, meta)
            check(phase == "delivery_pending")
            check(meta["expires_at"] > int(time.time() * 1000))
            receipt = reconcile(contract, meta)
            check(receipt is not None)
            self.journal.record(meta, "consumer_created", receipt)
            return self._publish(contract, meta, receipt)

    def _publish(self, contract, meta, receipt):
        check(meta["expires_at"] > int(time.time() * 1000))
        contract.destination.publish(meta)
        self.journal.record(meta, "grant_published", receipt)
        return receipt

    def finish_rotation(self, contract, authenticated_consumer, old_lease, replacement, confirm):
        """Revoke the old lease only after the consumer proves use of the replacement."""
        check(old_lease != replacement)
        with self.journal.operation():
            old, _, _ = self.journal.read(old_lease)
            new, phase, receipt = self.journal.read(replacement)
            self._authorize(contract, authenticated_consumer, old)
            self._authorize(contract, authenticated_consumer, new)
            check(phase == "grant_published" and new["expires_at"] > int(time.time() * 1000))
            check(confirm(new, receipt) is True)
            return self._revoke(contract, authenticated_consumer, old_lease)

    def revoke(self, contract, authenticated_consumer, lease_id):
        with self.journal.operation():
            return self._revoke(contract, authenticated_consumer, lease_id)

    def revoke_unpublished(self, contract, authenticated_consumer, lease_id, cleanup, prove_absent=None):
        """Cancel an uncertain pre-publication lease without publishing any grant.
        Only a trusted contract adapter may attest exact consumer cleanup.
        The journal stays pending until destination, consumer and KV are reconciled.
        """
        with self.journal.operation():
            meta, phase, receipt = self.journal.read(lease_id)
            self._authorize(contract, authenticated_consumer, meta)
            check(receipt is None)
            if phase in ("unpublished_destroyed", "issuance_absent"):
                return {"lease_id": lease_id, "state": phase}
            check(phase in ("issuing", "issued", "delivery_pending", "unpublished_revocation_pending"))
            self.journal.record(meta, "unpublished_revocation_pending", None)
            check(contract.destination.deny(meta) is True)
            check(cleanup(meta) is True)
            check(self.revoke_consumer_identity(meta) is True)
            if prove_absent is None or prove_absent(meta) is not True:
                with service_token(self.revoker) as revoker:
                    destroy_after_destination_revoked(self.vault, revoker, meta, True)
            self.journal.record(meta, "unpublished_destroyed", None)
            return {"lease_id": lease_id, "state": "unpublished_destroyed"}

    def reconcile_legacy(self, contract, consumer, lease_id, fingerprint, prove_owner):
        """Authorize cleanup only, without rewriting the lease or linking it for future use."""
        with self.journal.operation():
            meta, phase, receipt = self.journal.read(lease_id)
            self._authorize_identity(contract, consumer, meta)
            check("contract_hash" not in meta and isinstance(receipt, dict))
            binding = contract.binding()
            previous = self.journal.legacy_cleanup(lease_id)
            if previous is None:
                check(phase in ("consumer_created", "grant_published"))
                check(prove_owner(contract, meta) == receipt)
                self.journal.authorize_legacy_cleanup(lease_id, binding, fingerprint)
            else:
                check(previous == binding)
            # The destination adapter validates the original grant scope before removal.
            return self._revoke_verified(contract, meta, phase, receipt, contract.destination.deny_legacy)

    def _revoke(self, contract, authenticated_consumer, lease_id):
        meta, phase, receipt = self.journal.read(lease_id)
        self._authorize(contract, authenticated_consumer, meta)
        return self._revoke_verified(contract, meta, phase, receipt, contract.destination.deny)

    def _revoke_verified(self, contract, meta, phase, receipt, deny):
        lease_id = meta["lease_id"]
        check(phase in ("consumer_created", "grant_published", "revocation_pending",
                        "destination_denied", "consumer_removed", "destroyed"))
        if phase == "destroyed":
            return {"lease_id": lease_id, "state": "destroyed", "destination_revocation_confirmed": True}
        self.journal.record(meta, "revocation_pending", receipt)
        check(deny(meta) is True)
        self.journal.record(meta, "destination_denied", receipt)
        result = contract.delivery.revoke(meta, receipt, True)
        check(result["state"] in ("consumer_absent", "consumer_deleted_verified"))
        self.journal.record(meta, "consumer_removed", receipt)
        check(self.revoke_consumer_identity(meta) is True)
        with service_token(self.revoker) as revoker:
            destroyed = destroy_after_destination_revoked(self.vault, revoker, meta, True)
        self.journal.record(meta, "destroyed", receipt)
        return destroyed

    @staticmethod
    def _authorize(contract, authenticated_consumer, meta):
        Lifecycle._authorize_identity(contract, authenticated_consumer, meta)
        check(meta.get("contract_hash") == contract.binding())

    @staticmethod
    def _authorize_identity(contract, authenticated_consumer, meta):
        request = contract.request
        request.validate()
        check(authenticated_consumer == request.consumer == meta["consumer"])
        check(request.service == meta["service"] and request.audience == meta["audience"])
        check(meta["expires_at"] - meta["issued_at"] == request.ttl * 1000)
