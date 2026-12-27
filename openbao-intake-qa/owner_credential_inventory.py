"""Owner-only, manual intake of externally issued credentials.

Secrets are written once to exact-path KV v2 records. There is deliberately no
consumer identity, read operation, secret echo, or automatic distribution.
"""
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from external_credential_store import ExternalCredentialStore, ExternalProfile, require
from external_intake import configure_identity, identity, metadata_state, private_read, profile_id, public_key
from namespace_admin import session
from owner_recovery import private_dir, save, sync_dir

PROFILE = re.compile(r"[a-f0-9]{32}\Z")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
MAX_SECRET_BYTES = 8 * 1024
FIELDS = {"service", "consumer", "credential", "label", "purpose", "scope"}


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def keypair(path):
    if not os.path.lexists(path):
        generated = subprocess.run(
            ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20, check=True,
        ).stdout
        save(path, generated)
    return public_key(path)


class OwnerCredentialInventory:
    """Uses the already-qualified owner namespace administrator, but creates only
    one write-only intake identity per record. Owner principal authorization is
    enforced by ExternalProfileAdmin before these methods are called.
    """

    def __init__(self, profiles):
        self.profiles = profiles
        self.directory = Path(profiles.directory) / "owner-inventory"
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        private_dir(self.directory)

    def _vault_ready(self):
        """Require a live, initialized and unsealed OpenBao; swap is not a write gate."""
        try:
            health = self.profiles.parent.request("sys/health", expected=(200,))
            return (isinstance(health, dict) and health.get("initialized") is True
                    and health.get("sealed") is False)
        except Exception:
            return False

    def _vault_state(self):
        # Metadata only, returned via the existing authenticated owner inventory.
        # This state is descriptive and does not grant storage or write access.
        try:
            health = self.profiles.parent.request("sys/seal-status", expected=(200,))
            if isinstance(health, dict):
                if health.get("initialized") is False:
                    return "not_initialized"
                if health.get("initialized") is True:
                    if health.get("sealed") is True:
                        return "locked"
                    if health.get("sealed") is False:
                        return "unlocked"
        except Exception:
            pass
        return "unknown"

    def _storage_ready(self):
        return self.profiles.ready() and self._vault_ready()

    def _risk_state(self):
        """Expose only the monitor classification; it warns but never blocks owner intake."""
        try:
            status = json.loads(private_read(
                self.profiles.directory.parent / "memory-status.json", 16384
            ))
            state = status.get("state")
            observed = status.get("observed_at")
            if not isinstance(state, str) or type(observed) is not int:
                return "MONITOR_UNAVAILABLE"
            now = time.time()
            if now - observed > 45 or observed > now + 5:
                return "MONITOR_STALE"
            return state
        except Exception:
            return "MONITOR_UNAVAILABLE"

    @staticmethod
    def _validate(record):
        require(isinstance(record, dict) and set(record) == FIELDS)
        profile = ExternalProfile(record["service"], record["consumer"], record["credential"])
        for field in ("label", "purpose"):
            value = record[field]
            require(isinstance(value, str) and 1 <= len(value) <= 160 and
                    all(character.isprintable() for character in value))
        scopes = record["scope"]
        require(isinstance(scopes, list) and 1 <= len(scopes) <= 8 and
                all(isinstance(value, str) and IDENTIFIER.fullmatch(value) for value in scopes) and
                sorted(set(scopes)) == scopes)
        return profile

    def ids(self):
        if not self.directory.exists():
            return []
        return sorted(path.name for path in self.directory.iterdir()
                      if path.is_dir() and PROFILE.fullmatch(path.name))

    def _path(self, pid):
        require(isinstance(pid, str) and PROFILE.fullmatch(pid))
        return self.directory / pid

    def _load(self, pid):
        path = self._path(pid)
        require(os.path.isdir(path) and not os.path.islink(path))
        private_dir(path)
        record = json.loads(private_read(path / "contract.json"))
        profile = self._validate(record)
        require(profile_id(profile) == pid)
        return path, record

    @staticmethod
    def _prepared(path, record):
        marker = path / "prepared.json"
        if not os.path.lexists(marker):
            return False
        expected = canonical({"contract_sha256": hashlib.sha256(canonical(record)).hexdigest()})
        require(private_read(marker) == expected)
        return True

    def register(self, record):
        profile = self._validate(record)
        require(self._storage_ready())
        pid = profile_id(profile)
        with self.profiles.locked():
            path = self._path(pid)
            if not os.path.lexists(path):
                require(len(self.ids()) < 64)
                path.mkdir(mode=0o700)
                sync_dir(self.directory)
            private_dir(path)
            contract = path / "contract.json"
            if not os.path.lexists(contract):
                save(contract, canonical(record))
            require(private_read(contract) == canonical(record))
            if not self._prepared(path, record):
                public = keypair(path / "intake.pem")
                with session(self.profiles.parent, self.profiles.key) as (child, token):
                    configure_identity(child, token, profile, "intake", public)
                save(path / "prepared.json", canonical({
                    "contract_sha256": hashlib.sha256(canonical(record)).hexdigest()
                }))
        return {"id": pid, "credential": record["credential"],
                "label": record["label"], "state": "prepared"}

    def _state(self, path, record):
        profile = ExternalProfile(record["service"], record["consumer"], record["credential"])
        with identity(self.profiles.client, profile, "intake", path / "intake.pem") as token:
            return metadata_state(self.profiles.client, profile, token)

    def list(self):
        if not self.profiles.ready() or not self.directory.exists():
            return {"credentials": [], "write_enabled": False,
                    "risk_state": self._risk_state(), "vault_state": self._vault_state()}
        write_enabled = self._vault_ready()
        vault_state = "unlocked" if write_enabled else self._vault_state()
        risk_state = self._risk_state()
        rows = []
        with self.profiles.locked():
            for pid in self.ids():
                label = "Credencial em preparação"
                credential = ""
                try:
                    path, record = self._load(pid)
                    label = record["label"]
                    credential = record["credential"]
                    state = self._state(path, record) if self._prepared(path, record) else "unconfirmed"
                except Exception:
                    state = "unavailable"
                rows.append({"id": pid, "credential": credential, "label": label, "state": state})
        return {"credentials": rows, "write_enabled": write_enabled,
                "risk_state": risk_state, "vault_state": vault_state}

    def store(self, pid, value):
        require(self._storage_ready())
        require(isinstance(value, str) and 1 <= len(value.encode("utf-8")) <= MAX_SECRET_BYTES and
                not any(ord(character) < 32 or ord(character) == 127 for character in value))
        with self.profiles.locked():
            path, record = self._load(pid)
            require(self._prepared(path, record))
            profile = ExternalProfile(record["service"], record["consumer"], record["credential"])
            with identity(self.profiles.client, profile, "intake", path / "intake.pem") as token:
                require(metadata_state(self.profiles.client, profile, token) == "empty")
                receipt = ExternalCredentialStore(self.profiles.client, profile).intake(token, value)
                require(metadata_state(self.profiles.client, profile, token) == "stored")
            return {"id": pid, "credential": record["credential"],
                    "version": receipt["version"], "state": "stored"}
