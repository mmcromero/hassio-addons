"""Versioned shared credentials; existing per-consumer profiles are not migrated."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re

from external_credential_store import ExternalProfile, require
from external_intake import configure_identity, identity, private_read
from namespace_admin import session
from owner_recovery import private_dir, save, sync_dir

SERVICE = "central-shared"
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
SOURCE_ID = re.compile(r"[a-f0-9]{32}\Z")
PIN = re.compile(r"[a-f0-9]{64}\Z")
SCOPE = re.compile(r"[a-z0-9][a-z0-9:_-]{0,79}\Z")


def matches(value, pattern):
    return isinstance(value, str) and bool(pattern.fullmatch(value))


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


@dataclass(frozen=True)
class SharedProfile(ExternalProfile):
    def policy(self, role):
        require(role in ("intake", "consumer"))
        return (f'path "{self.path}" {{ capabilities = ["create", "update"] }}\n'
                if role == "intake" else super().policy(role))


@dataclass(frozen=True)
class InventoryAliasProfile(SharedProfile):
    stored_path: str

    @property
    def identity_path(self):
        return super().path

    @property
    def path(self):
        return self.stored_path


class SharedCredentials:
    def __init__(self, profiles, keypair, *, memory_gate=None, consumer_memory_gate=None, owner_warning_policy=None):
        self.profiles = profiles
        self.keypair = keypair
        self.memory_gate = profiles.gate if memory_gate is None else memory_gate
        self.consumer_memory_gate = consumer_memory_gate
        self.owner_warning_policy = owner_warning_policy
        self.root = profiles.directory / "shared-catalog"

    def _path(self, name):
        require(matches(name, ID))
        private_dir(self.root)
        path = self.root / name
        private_dir(path)
        return path

    def _load(self, name):
        path = self._path(name)
        record = json.loads(private_read(path / "contract.json"))
        self.validate(record)
        require(record["name"] == name)
        return path, record, self._profile(record)

    def _profile(self, record):
        if "source" not in record:
            return SharedProfile(SERVICE, "registry", record["name"])
        source_path, source = self.profiles.inventory._load(record["source"])
        require(self.profiles.inventory._prepared(source_path, source)
                and record["provider"] == source["service"]
                and record["source_sha256"] == hashlib.sha256(canonical(source)).hexdigest())
        stored = ExternalProfile(source["service"], source["consumer"], source["credential"])
        return InventoryAliasProfile(SERVICE, "registry", record["name"], stored.path)

    def sources(self):
        listing = self.profiles.inventory.list()
        return {"sources": [{"id": row["id"], "label": row["label"]}
                            for row in listing["credentials"] if row["state"] == "stored"],
                "writable": listing["write_enabled"]}

    def link(self, source_id, name, scope):
        require(matches(source_id, SOURCE_ID) and matches(name, ID))
        source_path, source = self.profiles.inventory._load(source_id)
        require(self.profiles.inventory._prepared(source_path, source))
        record = {"name": name, "label": source["label"][:120], "provider": source["service"],
                  "scope": scope, "source": source_id,
                  "source_sha256": hashlib.sha256(canonical(source)).hexdigest()}
        return self._register(record)

    def _prepared(self, path, record):
        return private_read(path / "prepared.json") == canonical({
            "contract": hashlib.sha256(canonical(record)).hexdigest()
        })

    @staticmethod
    def validate(record):
        fields = {"name", "label", "provider", "scope"}
        require(isinstance(record, dict) and set(record) in (fields, fields | {"source", "source_sha256"}))
        if "source" in record:
            require(matches(record["source"], SOURCE_ID) and matches(record["source_sha256"], PIN))
        require(matches(record["name"], ID) and matches(record["provider"], ID))
        require(isinstance(record["label"], str) and 1 <= len(record["label"]) <= 120
                and record["label"].isprintable())
        scope = record["scope"]
        require(isinstance(scope, list) and 1 <= len(scope) <= 8
                and all(matches(x, SCOPE) for x in scope) and sorted(set(scope)) == scope)

    def _version(self, path, profile):
        endpoint = profile.path.replace("/data/", "/metadata/", 1)
        with identity(self.profiles.client, profile, "intake", path / "intake.pem") as token:
            status, raw = self.profiles.client.request(endpoint, token, expected=(200, 404), with_status=True)
        if status == 404:
            return 0
        data = raw["data"]
        version = data["current_version"]
        state = data["versions"][str(version)]
        require(type(version) is int and version > 0 and not state["destroyed"] and not state["deletion_time"])
        return version

    def _audit(self, operation, *, name=None, app=None, outcome="ok"):
        print("SHARED_CREDENTIAL " + json.dumps({"operation": operation, "credential": name, "app": app,
                                                "outcome": outcome}, ensure_ascii=True), flush=True)

    def list(self):
        out = []
        if not self.root.exists():
            return out
        private_dir(self.root)
        with self.profiles.locked():
            for path in sorted(self.root.iterdir()):
                if not matches(path.name, ID):
                    continue
                # A partially prepared record is never treated as empty/writable.
                path, rec, profile = self._load(path.name)
                grants = [self._read_grant(path, f.stem)
                          for f in sorted(path.glob("grant-*.json")) if matches(f.stem.removeprefix("grant-"), ID)]
                safe = [{"app": x["app"], "active": x["active"]} for x in grants]
                try:
                    prepared = self._prepared(path, rec)
                    version = self._version(path, profile) if prepared else None
                except (KeyError, OSError, ValueError, RuntimeError):
                    version = None
                out.append({**{k: rec[k] for k in ("name","label","provider","scope")},
                            **({"source_id": rec["source"]} if "source" in rec else {}),
                            "version": version, "apps": safe})
        return out

    def register(self, record):
        require(isinstance(record, dict) and "source" not in record and "source_sha256" not in record)
        return self._register(record)

    def _owner_write_gate(self, operation, record, app=None, fingerprint=None):
        if self.owner_warning_policy is not None and self.owner_warning_policy.allows(operation, record, app, fingerprint):
            self._audit('memory_warning', name=record['name'], app=app, outcome='owner_approved_swap_'+operation)
        else:
            self.memory_gate()

    def _register(self, record):
        self.validate(record)
        self._owner_write_gate('link' if 'source' in record else 'register', record)
        with self.profiles.locked():
            if not self.root.exists():
                self.root.mkdir(mode=0o700)
                sync_dir(self.root.parent)
            private_dir(self.root)
            path = self.root / record["name"]
            if "source" in record:
                source_path, source = self.profiles.inventory._load(record["source"])
                require(self.profiles.inventory._prepared(source_path, source)
                        and self.profiles.inventory._state(source_path, source) == "stored")
                for other in self.root.glob("*/contract.json"):
                    if other.parent != path:
                        private_dir(other.parent)
                        require(json.loads(private_read(other)).get("source") != record["source"])
            if not path.exists():
                require(sum(1 for entry in self.root.iterdir() if matches(entry.name, ID)) < 32)
                path.mkdir(mode=0o700)
                sync_dir(self.root)
            private_dir(path)
            contract = path / "contract.json"
            if not contract.exists():
                require(not any(path.iterdir()))
                save(contract, canonical(record))
            require(private_read(contract) == canonical(record))
            profile = self._profile(record)
            if not (path / "prepared.json").exists():
                keys = {role: self.keypair(path / (role + ".pem")) for role in ("intake", "consumer")}
                require(keys["intake"] != keys["consumer"])
                with session(self.profiles.parent, self.profiles.key) as (child, authority):
                    for role, public in keys.items():
                        configure_identity(child, authority, profile, role, public)
                save(path / "prepared.json", canonical({"contract": hashlib.sha256(canonical(record)).hexdigest()}))
            require(self._prepared(path, record))
        self._audit("register", name=record["name"])
        return {"name": record["name"], "state": "prepared"}

    def rotate(self, name, expected, value):
        self.memory_gate()
        require(type(expected) is int and 0 <= expected <= 9007199254740990 and isinstance(value, str)
                and 1 <= len(value.encode()) <= 8192 and all(ord(x) >= 32 and ord(x) != 127 for x in value))
        with self.profiles.locked():
            path, record, profile = self._load(name)
            require(self._prepared(path, record) and self._version(path, profile) == expected)
            with identity(self.profiles.client, profile, "intake", path / "intake.pem") as token:
                receipt = self.profiles.client.put(profile.path, token, {"options": {"cas": expected}, "data": {"value": value}})
                require(receipt["data"]["version"] == expected + 1)
        self._audit("rotate", name=name)
        return {"name": name, "version": expected + 1}

    def _read_grant(self, path, filename):
        app = filename.removeprefix("grant-")
        require(matches(app, ID) and filename == "grant-" + app)
        record = json.loads(private_read(path / (filename + ".json"), 4096))
        require(set(record) == {"app", "fingerprint", "active"} and record["app"] == app
                and type(record["active"]) is bool and matches(record["fingerprint"], PIN))
        return record

    def grant(self, name, app, fingerprint):
        require(matches(app, ID) and matches(fingerprint, PIN))
        with self.profiles.locked():
            path, record, profile = self._load(name)
            self._owner_write_gate('grant', record, app, fingerprint)
            require(self._prepared(path, record) and self._version(path, profile) > 0)
            dest = path / ("grant-" + app + ".json")
            others = [self._read_grant(path, f.stem) for f in path.glob("grant-*.json") if f != dest]
            require(not any(hmac.compare_digest(x["fingerprint"], fingerprint) for x in others))
            require(dest.exists() or len(others) < 32)
            if dest.exists():
                existing = self._read_grant(path, dest.stem)
                require(not existing["active"] or hmac.compare_digest(existing["fingerprint"], fingerprint))
            self._write_grant(path, app, fingerprint, True)
        self._audit("grant", name=name, app=app)
        return {"name": name, "app": app, "active": True}

    @staticmethod
    def _write_grant(path, app, fingerprint, active):
        import secrets
        tmp = path / (".grant-" + secrets.token_hex(12))
        try:
            save(tmp, canonical({"app": app, "fingerprint": fingerprint, "active": active}))
            os.replace(tmp, path / ("grant-" + app + ".json"))
            sync_dir(path)
        finally:
            tmp.unlink(missing_ok=True)

    def revoke(self, name, app):
        require(matches(app, ID))
        with self.profiles.locked():
            path, record, _ = self._load(name)
            require(self._prepared(path, record))
            existing = self._read_grant(path, "grant-" + app)
            self._write_grant(path, app, existing["fingerprint"], False)
        self._audit("revoke", name=name, app=app)
        return {"name": name, "app": app, "active": False}

    def consume(self, fingerprint, name, app):
        # The peer fingerprint is supplied by the verified TLS session, not JSON.
        require(matches(app, ID) and matches(name, ID) and matches(fingerprint, PIN))
        try:
            if self.consumer_memory_gate is None:
                self.memory_gate()
            with self.profiles.locked():
                path, record, profile = self._load(name)
                grant = self._read_grant(path, "grant-" + app)
                require(grant["active"] and hmac.compare_digest(grant["fingerprint"], fingerprint)
                        and self._prepared(path, record))
                if self.consumer_memory_gate is not None:
                    memory = self.consumer_memory_gate()
                    if memory["state"] == "SWAP_DETECTED":
                        self._audit("memory_warning", name=name, app=app, outcome="swap_detected")
                with identity(self.profiles.client, profile, "consumer", path / "consumer.pem") as token:
                    data = self.profiles.client.request(profile.path, token)["data"]
                    meta = data["metadata"]
                    require(type(meta["version"]) is int and meta["version"] > 0 and not meta["destroyed"]
                            and not meta["deletion_time"] and set(data["data"]) == {"value"})
                    value = data["data"]["value"]
                    require(isinstance(value, str) and 1 <= len(value.encode()) <= 8192)
                    result = {"name": name, "version": meta["version"], "value": value}
        except Exception:
            self._audit("read", name=name, app=app, outcome="denied")
            raise ValueError("SHARED_CREDENTIAL_UNAVAILABLE") from None
        self._audit("read", name=name, app=app)
        return result
