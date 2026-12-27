"""Unit tests for the owner-only, write-once credential inventory."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import time

from owner_credential_inventory import OwnerCredentialInventory
from owner_recovery import private_dir, save

VAULT = {}
ROLES = []


class FakeBaoClient:
    def __init__(self):
        self.sealed = False

    def request(self, path, expected=(200,)):
        if path == "sys/seal-status":
            if getattr(self, "unreachable", False):
                raise OSError("unreachable")
            return {"initialized": not getattr(self, "not_initialized", False), "sealed": self.sealed}
        assert path == "sys/health"
        if self.sealed:
            raise ValueError("OPENBAO_SEALED")
        return {"initialized": True, "sealed": False}


class FakeProfiles:
    def __init__(self, directory):
        self.directory = Path(directory) / "profiles"
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        private_dir(self.directory)
        self.key = self.directory / "owner-signing.pem"
        save(self.key, b"synthetic-owner-key")
        self.parent = FakeBaoClient()
        self.client = object()
        self.gate_calls = 0

    def ready(self):
        return True

    def gate(self):
        self.gate_calls += 1
        if getattr(self, "blocked", False):
            raise ValueError("SWAP_DETECTED")
        return None

    @contextmanager
    def locked(self):
        yield


@contextmanager
def fake_session(parent, key):
    yield object(), "namespace-admin-token"


@contextmanager
def fake_identity(client, profile, role, key):
    yield "write-only-intake-token"


def fake_keypair(path):
    save(path, b"synthetic-intake-key")
    return "-----BEGIN PUBLIC KEY-----\nSYNTHETIC\n-----END PUBLIC KEY-----"


def fake_configure(client, token, profile, role, public):
    ROLES.append(role)


def fake_metadata_state(client, profile, token):
    return "stored" if profile.path in VAULT else "empty"


class FakeStore:
    def __init__(self, client, profile):
        self.profile = profile

    def intake(self, token, value):
        if self.profile.path in VAULT:
            raise ValueError("CAS")
        VAULT[self.profile.path] = value
        return {"version": 1, "state": "stored"}


CONTRACT = {
    "service": "github",
    "consumer": "kanban-g6",
    "credential": "github-pat-positive",
    "label": "GitHub PAT positivo — Kanban G6",
    "purpose": "Acesso positivo de homologação",
    "scope": ["project", "repo"],
}


def run():
    VAULT.clear()
    ROLES.clear()
    with TemporaryDirectory(prefix="owner-credential-inventory-") as directory:
        profiles = FakeProfiles(directory)
        profiles.blocked = True  # Consumer DirectRiskGate must not block owner-only intake.
        save(Path(directory) / "memory-status.json",
             json.dumps({"state": "SWAP_DETECTED", "observed_at": int(time.time())}).encode("ascii"))
        inventory = OwnerCredentialInventory(profiles)
        with patch("owner_credential_inventory.keypair", fake_keypair), \
             patch("owner_credential_inventory.session", fake_session), \
             patch("owner_credential_inventory.configure_identity", fake_configure), \
             patch("owner_credential_inventory.identity", fake_identity), \
             patch("owner_credential_inventory.metadata_state", fake_metadata_state), \
             patch("owner_credential_inventory.ExternalCredentialStore", FakeStore):
            prepared = inventory.register(CONTRACT)
            assert prepared["state"] == "prepared"
            assert ROLES == ["intake"], "no consumer identity may be provisioned"
            repeated = inventory.register(CONTRACT)
            assert repeated["id"] == prepared["id"]
            assert ROLES == ["intake"], "register must be idempotent"
            receipt = inventory.store(prepared["id"], "synthetic-secret-value")
            assert receipt == {"id": prepared["id"], "credential": "github-pat-positive",
                               "version": 1, "state": "stored"}
            rows = inventory.list()
            assert rows == {"credentials": [{"id": prepared["id"], "credential": "github-pat-positive",
                             "label": CONTRACT["label"], "state": "stored"}],
                            "write_enabled": True, "risk_state": "SWAP_DETECTED", "vault_state": "unlocked"}
            assert profiles.gate_calls == 0, "owner intake must not invoke the consumer risk gate"
            profiles.parent.sealed = True
            locked = inventory.list()
            assert locked["write_enabled"] is False, "sealed OpenBao must disable intake"
            assert locked["vault_state"] == "locked"
            profiles.parent.not_initialized = True
            assert inventory.list()["vault_state"] == "not_initialized"
            profiles.parent.unreachable = True
            assert inventory.list()["vault_state"] == "unknown"
            profiles.parent.sealed = False
            assert "synthetic-secret-value" not in repr(receipt)
            assert "synthetic-secret-value" not in repr(rows)
            try:
                inventory.store(prepared["id"], "different-secret")
                raise AssertionError("write-once intake must reject a second value")
            except ValueError:
                pass
            try:
                inventory.register({**CONTRACT, "unexpected": "field"})
                raise AssertionError("unknown contract fields must be rejected")
            except ValueError:
                pass
    print("OWNER_CREDENTIAL_INVENTORY_TEST=PASS")


if __name__ == "__main__":
    run()
