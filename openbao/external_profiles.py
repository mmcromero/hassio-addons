"""Durable, owner-managed profiles for namespace-scoped external credentials."""

import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import ssl
import time
from contextlib import contextmanager
from pathlib import Path

from external_credential_store import ExternalCredentialStore, ExternalProfile, require
from external_intake import configure_identity, identity, metadata_state, private_read, profile_id, public_key
from external_namespace import NAMESPACE, NamespaceClient
from namespace_admin import session
from owner_recovery import private_dir, save, sync_dir
from owner_credential_inventory import OwnerCredentialInventory

PROFILE = re.compile(r"[a-f0-9]{32}\Z")
PIN = re.compile(r"[a-f0-9]{64}\Z")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
SCOPE = re.compile(r"[a-z0-9][a-z0-9:_-]{0,79}\Z")
FIELDS = {"service", "consumer", "credential", "label", "audience", "purpose",
          "scope", "fingerprint", "expires_at"}


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def keypair(path):
    if not os.path.lexists(path):
        generated = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                                    "rsa_keygen_bits:3072"], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, timeout=20, check=True).stdout
        save(path, generated)
    return public_key(path)


def profile_from(record):
    return ExternalProfile(record["service"], record["consumer"], record["credential"])


def validate(record):
    require(isinstance(record, dict) and set(record) == FIELDS)
    profile = profile_from(record)
    for field in ("label", "purpose"):
        value = record[field]
        require(isinstance(value, str) and 1 <= len(value) <= 120 and
                all(character.isprintable() for character in value))
    require(isinstance(record["audience"], str) and IDENTIFIER.fullmatch(record["audience"]))
    require(isinstance(record["fingerprint"], str) and PIN.fullmatch(record["fingerprint"]))
    scopes = record["scope"]
    require(isinstance(scopes, list) and 1 <= len(scopes) <= 8 and
            all(isinstance(value, str) and SCOPE.fullmatch(value) for value in scopes) and
            sorted(set(scopes)) == scopes)
    require(type(record["expires_at"]) is int and 0 < record["expires_at"] <= 253402300799)
    return profile


def record_id(record):
    return profile_id(validate(record))


def namespace_ready(path, key):
    receipt = json.loads(private_read(path))
    require(isinstance(receipt, dict) and set(receipt) == {"schema", "namespace", "namespace_id", "owner_public_sha256", "owner_principal"}
            and receipt["schema"] == 1 and receipt["namespace"] == NAMESPACE
            and isinstance(receipt["namespace_id"], str) and 0 < len(receipt["namespace_id"]) <= 100
            and isinstance(receipt["owner_principal"], str) and PROFILE.fullmatch(receipt["owner_principal"])
            and receipt["owner_public_sha256"] == hashlib.sha256(public_key(key).encode("ascii")).hexdigest())
    return receipt


class ExternalProfileAdmin:
    """Owner operations reachable only by a dedicated Portal service identity."""

    def __init__(self, profiles, fingerprint, *, additional_certificate=None):
        require(isinstance(fingerprint, str) and PIN.fullmatch(fingerprint))
        self.profiles = profiles
        self.fingerprint = fingerprint
        self.additional_certificate = Path(additional_certificate) if additional_certificate is not None else None
        self._inventory_ready_logged = False

    def allows(self, fingerprint):
        if fingerprint == self.fingerprint:
            return True
        if self.additional_certificate is None:
            return False
        try:
            certificate = private_read(self.additional_certificate, 8192).decode("ascii")
            return hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate)).hexdigest() == fingerprint
        except (OSError, ValueError, UnicodeError):
            return False

    def execute(self, fingerprint, request):
        require(self.allows(fingerprint) and isinstance(request, dict))
        operation = request.get("operation")
        if fingerprint != self.fingerprint:
            require(operation in ("inventory_list", "inventory_register", "inventory_store"))
        principal = request.get("principal")
        require(isinstance(principal, str) and PROFILE.fullmatch(principal) and self.profiles.owns(principal))
        operation = request.get("operation")
        common = {"principal", "operation"}
        if operation == "inventory_list":
            require(set(request) == common)
            result = self.profiles.inventory.list()
            if result.get("write_enabled") is True and not self._inventory_ready_logged:
                print("EXTERNAL_PORTAL_ADMIN=READY", flush=True)
                self._inventory_ready_logged = True
            return result
        if operation == "inventory_register":
            require(set(request) == common | {"contract"})
            return self.profiles.inventory.register(request["contract"])
        if operation == "inventory_store":
            require(set(request) == common | {"profile", "value"})
            try:
                return self.profiles.inventory.store(request["profile"], request["value"])
            finally:
                request["value"] = ""
        if operation == "list":
            require(set(request) == common)
            return {"profiles": self.profiles.list()}
        if operation == "register":
            require(set(request) == common | {"contract"})
            contract = request["contract"]
            require(isinstance(contract, dict) and contract.get("fingerprint") != self.fingerprint)
            return self.profiles.register(contract)
        if operation == "store":
            require(set(request) == common | {"profile", "value"})
            return self.profiles.submit(request["profile"], request["value"])
        require(operation in ("authorize", "suspend") and set(request) == common | {"profile"})
        return self.profiles.authorization(request["profile"], operation)


class ExternalProfiles:
    """A protected owner panel writes metadata. A pinned technical peer consumes it.

    Files contain immutable contracts, authorization state and local signing keys.
    Externally issued values are never stored in this directory.
    """

    def __init__(self, client, directory, *, gate, now=time.time):
        self.parent = client
        self.client = NamespaceClient(client)
        self.directory = Path(directory)
        self.gate = gate
        self.now = now
        private_dir(self.directory)
        self.key = self.directory / "owner-signing.pem"
        self.receipt = self.directory / "namespace-ready.json"
        self.inventory = OwnerCredentialInventory(self)

    @contextmanager
    def locked(self):
        lock = self.directory / ".profiles.lock"
        fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            entry = os.fstat(fd)
            require(stat.S_ISREG(entry.st_mode) and entry.st_uid == os.getuid()
                    and not entry.st_mode & 0o077)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def ready(self):
        try:
            namespace_ready(self.receipt, self.key)
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        return True

    def owns(self, principal):
        try:
            return namespace_ready(self.receipt, self.key)["owner_principal"] == principal
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    def ids(self):
        return sorted(path.name for path in self.directory.iterdir() if PROFILE.fullmatch(path.name))

    def _path(self, pid):
        require(isinstance(pid, str) and PROFILE.fullmatch(pid))
        return self.directory / pid

    def _load(self, pid):
        path = self._path(pid)
        private_dir(path)
        record = json.loads(private_read(path / "contract.json"))
        require(record_id(record) == pid)
        return path, record

    @staticmethod
    def _is_prepared(path, record):
        marker = path / "prepared.json"
        if not os.path.lexists(marker):
            return False
        require(private_read(marker) == canonical({"contract_sha256": hashlib.sha256(canonical(record)).hexdigest()}))
        return True

    @staticmethod
    def _authorization(path):
        marker = path / "authorization.json"
        if not os.path.lexists(marker):
            return "pending"
        data = json.loads(private_read(marker))
        require(set(data) == {"state"} and data["state"] in ("active", "suspended"))
        return data["state"]

    def register(self, record):
        profile = validate(record)
        require(record["expires_at"] > self.now() and self.ready())
        self.gate()
        pid = profile_id(profile)
        with self.locked():
            path = self._path(pid)
            if not os.path.lexists(path):
                require(len(self.ids()) < 16)
                path.mkdir(mode=0o700)
                sync_dir(self.directory)
            private_dir(path)
            contract = path / "contract.json"
            if not os.path.lexists(contract):
                save(contract, canonical(record))
            require(private_read(contract) == canonical(record))
            if not self._is_prepared(path, record):
                keys = {role: keypair(path / (role + ".pem")) for role in ("intake", "consumer")}
                require(keys["intake"] != keys["consumer"])
                with session(self.parent, self.key) as (child, token):
                    for role, public in keys.items():
                        configure_identity(child, token, profile, role, public)
                save(path / "prepared.json", canonical({"contract_sha256": hashlib.sha256(canonical(record)).hexdigest()}))
        return {"id": pid, "state": "prepared"}

    def _store_state(self, path, record):
        profile = profile_from(record)
        with identity(self.client, profile, "intake", path / "intake.pem") as token:
            return metadata_state(self.client, profile, token)

    def list(self):
        if not self.ready():
            return []
        rows = []
        with self.locked():
            for pid in self.ids():
                label = "Perfil em preparação"
                try:
                    path, record = self._load(pid)
                    label = record["label"]
                    auth = self._authorization(path)
                    if auth == "suspended":
                        state = "suspended"
                    elif record["expires_at"] <= self.now():
                        state = "expired"
                    elif not self._is_prepared(path, record):
                        state = "unconfirmed"
                    else:
                        state = self._store_state(path, record)
                        if state == "stored" and auth == "active":
                            state = "authorized"
                except Exception:
                    state = "unavailable"
                rows.append({"id": pid, "label": label, "state": state})
        return rows

    def submit(self, pid, value):
        require(self.ready())
        self.gate()
        with self.locked():
            path, record = self._load(pid)
            profile = profile_from(record)
            require(self._is_prepared(path, record) and record["expires_at"] > self.now() and
                    self._authorization(path) == "pending")
            with identity(self.client, profile, "intake", path / "intake.pem") as token:
                require(metadata_state(self.client, profile, token) == "empty")
                receipt = ExternalCredentialStore(self.client, profile).intake(token, value)
                require(metadata_state(self.client, profile, token) == "stored")
            return receipt

    def authorization(self, pid, action):
        require(action in ("authorize", "suspend") and self.ready())
        with self.locked():
            path, record = self._load(pid)
            require(self._is_prepared(path, record))
            current = self._authorization(path)
            if action == "authorize":
                self.gate()
                require(current in ("pending", "active") and record["expires_at"] > self.now()
                        and self._store_state(path, record) == "stored")
            state = "active" if action == "authorize" else "suspended"
            if current != state:
                # Atomic replacement of metadata only. CAS remains the rule for the value.
                staged = path / (".authorization-" + secrets.token_hex(12))
                try:
                    save(staged, canonical({"state": state}))
                    os.replace(staged, path / "authorization.json")
                    sync_dir(path)
                finally:
                    staged.unlink(missing_ok=True)
            return {"id": pid, "state": state}

    def consume(self, fingerprint, request):
        require(self.ready())
        self.gate()
        require(isinstance(request, dict) and set(request) == {"profile", "audience"})
        with self.locked():
            path, record = self._load(request["profile"])
            require(fingerprint == record["fingerprint"] and request["audience"] == record["audience"]
                    and self._authorization(path) == "active" and self._is_prepared(path, record)
                    and record["expires_at"] > self.now())
            profile = profile_from(record)
            with identity(self.client, profile, "consumer", path / "consumer.pem") as token:
                value = ExternalCredentialStore(self.client, profile).read_for_consumer(token)
            require(record["expires_at"] > self.now())
            return {"profile": request["profile"], "audience": record["audience"],
                    "scope": record["scope"], "expires_at": record["expires_at"], "value": value}
