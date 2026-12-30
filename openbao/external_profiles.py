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
from shared_credentials import SERVICE as SHARED_SERVICE, SharedCredentials

PROFILE = re.compile(r"[a-f0-9]{32}\Z")
PIN = re.compile(r"[a-f0-9]{64}\Z")
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
SCOPE = re.compile(r"[a-z0-9][a-z0-9:_-]{0,79}\Z")
KANBAN_INVENTORY_PROFILES = {
    "repository_read": ("Central-Kanban-Repo-Read", "kanban-repository-read"),
    "projects": ("Central-Kanban-Projects", "kanban-projects-read"),
}
KANBAN_INVENTORY_AUDIENCE = "central-kanban-read"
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

    def __init__(self, profiles, fingerprint, *, additional_certificate=None, console_profiles=None):
        require(isinstance(fingerprint, str) and PIN.fullmatch(fingerprint))
        self.profiles = profiles
        self.fingerprint = fingerprint
        self.additional_certificate = Path(additional_certificate) if additional_certificate is not None else None
        self.console_profiles = console_profiles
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
        via_central = fingerprint != self.fingerprint
        if via_central:
            require(operation in ("inventory_list", "inventory_register", "inventory_store")
                    or (self.console_profiles is not None and operation in (
                        "access_list", "access_prepare", "access_prepare_pair",
                        "access_store", "access_authorize", "access_suspend",
                        "shared_list", "shared_sources", "shared_link", "shared_register", "shared_rotate", "shared_grant", "shared_revoke")))
        principal = request.get("principal")
        require(isinstance(principal, str) and PROFILE.fullmatch(principal) and self.profiles.owns(principal))
        operation = request.get("operation")
        common = {"principal", "operation"}
        if isinstance(operation, str) and operation.startswith("access_"):
            require(via_central and self.console_profiles is not None)
            return self._console(fingerprint, request, operation, common)
        if isinstance(operation, str) and operation.startswith("shared_"):
            require(via_central and self.console_profiles is not None)
            shared = self.console_profiles.shared
            if operation == "shared_list":
                require(set(request) == common)
                return {"credentials": shared.list(), "source_mapping": True,
                        "writable": self.profiles.inventory._storage_ready()}
            if operation == "shared_sources":
                require(set(request) == common)
                return shared.sources()
            if operation == "shared_link":
                require(set(request) == common | {"source_id", "name", "scope"}
                        and self.profiles.inventory._storage_ready())
                return shared.link(request["source_id"], request["name"], request["scope"])
            if operation == "shared_revoke":
                require(set(request) == common | {"name", "app"})
                return shared.revoke(request["name"], request["app"])
            require(self.profiles.inventory._storage_ready())
            if operation == "shared_register":
                require(set(request) == common | {"contract"})
                return shared.register(request["contract"])
            if operation == "shared_grant":
                require(set(request) == common | {"name", "app", "fingerprint"})
                require(request["fingerprint"] not in (fingerprint, self.fingerprint))
                return shared.grant(request["name"], request["app"], request["fingerprint"])
            require(operation == "shared_rotate" and set(request) == common | {"name", "expected", "value"})
            try:
                return shared.rotate(request["name"], request["expected"], request["value"])
            finally:
                request["value"] = ""
        if operation == "inventory_list":
            require(set(request) == common)
            result = self.profiles.inventory.list()
            if result.get("write_enabled") is True and not self._inventory_ready_logged:
                print("EXTERNAL_PORTAL_ADMIN=READY", flush=True)
                self._inventory_ready_logged = True
            return result
        if operation == "inventory_register":
            require(set(request) == common | {"contract"} and isinstance(request["contract"], dict)
                    and request["contract"].get("service") != SHARED_SERVICE)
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


    def _console(self, fingerprint, request, operation, common):
        profiles = self.console_profiles
        if operation == "access_list":
            require(set(request) == common)
            return {"profiles": profiles.list(include_audience=True), "writable": profiles.inventory._storage_ready()}
        require(profiles.inventory._storage_ready())
        if operation == "access_prepare":
            require(set(request) == common | {"contract"})
            contract = request["contract"]
            require(isinstance(contract, dict) and contract.get("fingerprint") not in (fingerprint, self.fingerprint))
            receipt = profiles.register(contract)
        elif operation == "access_prepare_pair":
            require(set(request) == common | {"binding"})
            binding = request["binding"]
            require(isinstance(binding, dict) and binding.get("fingerprint") not in (fingerprint, self.fingerprint))
            receipt = profiles.prepare_kanban_inventory_pair(binding)
        elif operation == "access_store":
            require(set(request) == common | {"profile", "value"})
            try:
                stored = profiles.submit(request["profile"], request["value"])
                require(stored.get("state") == "stored" and stored.get("version") == 1)
                receipt = {"state": "stored", "version": 1}
            finally:
                request["value"] = ""
        else:
            require(operation in ("access_authorize", "access_suspend") and set(request) == common | {"profile"})
            receipt = profiles.authorization(request["profile"], operation.removeprefix("access_"), owner_console=True)
        print("CENTRAL_ACCESS=" + operation + ":confirmed", flush=True)
        return receipt


class ExternalProfiles:
    """A protected owner panel writes metadata. A pinned technical peer consumes it.

    Files contain immutable contracts, authorization state and local signing keys.
    Externally issued values are never stored in this directory.
    """

    def __init__(self, client, directory, *, gate, now=time.time, kanban_preflight=None,
                 shared_memory_gate=None, shared_consumer_memory_gate=None, shared_owner_warning_policy=None):
        self.parent = client
        self.client = NamespaceClient(client)
        self.directory = Path(directory)
        self.gate = gate
        self.kanban_preflight = kanban_preflight
        self.now = now
        private_dir(self.directory)
        self.key = self.directory / "owner-signing.pem"
        self.receipt = self.directory / "namespace-ready.json"
        self.inventory = OwnerCredentialInventory(self)
        self.shared = SharedCredentials(self, keypair, memory_gate=shared_memory_gate,
                                        consumer_memory_gate=shared_consumer_memory_gate,
                                        owner_warning_policy=shared_owner_warning_policy)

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
        require(record["audience"] != KANBAN_INVENTORY_AUDIENCE and record["service"] != SHARED_SERVICE)
        require(record["expires_at"] > self.now() and self.ready())
        self.gate()
        pid = profile_id(profile)
        with self.locked():
            # Inventory uses its own intake key at this exact Vault path.
            require(not os.path.lexists(self.inventory._path(pid)))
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

    def _inventory_source(self, path, record):
        marker = path / "inventory-source.json"
        if not os.path.lexists(marker):
            require(record["audience"] != KANBAN_INVENTORY_AUDIENCE)
            return None
        require(record["audience"] == KANBAN_INVENTORY_AUDIENCE)
        source_path, source = self.inventory._load(path.name)
        require(self.inventory._prepared(source_path, source))
        require(profile_from(record) == ExternalProfile(source["service"], source["consumer"], source["credential"]))
        require(private_read(marker) == canonical({
            "profile": path.name, "source_sha256": hashlib.sha256(canonical(source)).hexdigest()
        }))
        return source_path, source

    def kanban_memory_preflight(self):
        if self.kanban_preflight is None:
            self.gate()
            return {}
        sample = self.kanban_preflight()
        require(isinstance(sample, dict) and sample.get("state") in ("NO_SWAP_OBSERVED", "SWAP_DETECTED"))
        require(self.inventory._storage_ready())
        return sample

    def prepare_kanban_inventory_pair(self, request):
        """Prepare two read identities. Explicit owner authorization still required to consume."""
        require(isinstance(request, dict) and set(request) == {"fingerprint", *KANBAN_INVENTORY_PROFILES})
        fingerprint = request["fingerprint"]
        require(isinstance(fingerprint, str) and PIN.fullmatch(fingerprint))
        require(self.ready() and self.inventory._storage_ready())
        self.kanban_memory_preflight()
        with self.locked():
            planned = []
            for slot, (label, scope) in KANBAN_INVENTORY_PROFILES.items():
                entry = request[slot]
                require(isinstance(entry, dict) and set(entry) == {"profile", "expires_at"})
                pid = entry["profile"]
                source_path, source = self.inventory._load(pid)
                require(source["service"] == "github" and source["consumer"] == "owner-inventory"
                        and source["label"] == label and source["scope"] == ["owner-inventory"])
                require(self.inventory._prepared(source_path, source)
                        and self.inventory._state(source_path, source) == "stored")
                now = self.now()
                expires = entry["expires_at"]
                require(type(expires) is int and now < expires <= now + 92 * 86400)
                record = {key: source[key] for key in ("service", "consumer", "credential", "label", "purpose")}
                record.update(audience=KANBAN_INVENTORY_AUDIENCE, fingerprint=fingerprint,
                              expires_at=expires, scope=[scope])
                require(record_id(record) == pid)
                path = self._path(pid)
                marker = canonical({"profile": pid, "source_sha256": hashlib.sha256(canonical(source)).hexdigest()})
                if os.path.lexists(path):
                    private_dir(path)
                    marker_path = path / "inventory-source.json"
                    if not os.path.lexists(marker_path):
                        require(not any(path.iterdir()))
                    else:
                        require(private_read(marker_path) == marker)
                        if os.path.lexists(path / "contract.json"):
                            require(private_read(path / "contract.json") == canonical(record))
                        if os.path.lexists(path / "prepared.json"):
                            require(self._is_prepared(path, record))
                planned.append((path, record, marker))
            require(planned[0][0] != planned[1][0])
            new_count = sum(not os.path.lexists(path) for path, _, _ in planned)
            require(len(self.ids()) + new_count <= 16)

            for path, record, marker in planned:
                if not os.path.lexists(path):
                    path.mkdir(mode=0o700)
                    sync_dir(self.directory)
                private_dir(path)
                marker_path = path / "inventory-source.json"
                if not os.path.lexists(marker_path):
                    save(marker_path, marker)
                if not os.path.lexists(path / "contract.json"):
                    save(path / "contract.json", canonical(record))
                if not self._is_prepared(path, record):
                    # Only the independent consumer role is provisioned. Never touch
                    # the inventory intake identity, the KV value, or authorization.json.
                    public = keypair(path / "consumer.pem")
                    with session(self.parent, self.key) as (child, token):
                        configure_identity(child, token, profile_from(record), "consumer", public)
                    save(path / "prepared.json",
                         canonical({"contract_sha256": hashlib.sha256(canonical(record)).hexdigest()}))
            return {"profiles": [{"id": path.name, "state": self._authorization(path)}
                                 for path, _, _ in planned]}

    def _store_state(self, path, record):
        source = self._inventory_source(path, record)
        if source is not None:
            return self.inventory._state(*source)
        profile = profile_from(record)
        with identity(self.client, profile, "intake", path / "intake.pem") as token:
            return metadata_state(self.client, profile, token)

    def list(self, *, kanban_only=False, include_audience=False):
        if not self.ready():
            return []
        rows = []
        with self.locked():
            for pid in self.ids():
                label = "Perfil em preparação"
                audience = ""
                expires_at = None
                try:
                    path, record = self._load(pid)
                    label = record["label"]
                    audience = record["audience"]
                    expires_at = record["expires_at"]
                    if kanban_only and record["audience"] != KANBAN_INVENTORY_AUDIENCE:
                        continue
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
                    if kanban_only:
                        continue
                    state = "unavailable"
                row = {"id": pid, "label": label, "state": state}
                if include_audience:
                    row.update(audience=audience, expires_at=expires_at)
                rows.append(row)
        return rows

    def submit(self, pid, value):
        require(self.ready())
        self.gate()
        with self.locked():
            path, record = self._load(pid)
            require(self._inventory_source(path, record) is None)
            profile = profile_from(record)
            require(self._is_prepared(path, record) and record["expires_at"] > self.now() and
                    self._authorization(path) == "pending")
            with identity(self.client, profile, "intake", path / "intake.pem") as token:
                require(metadata_state(self.client, profile, token) == "empty")
                receipt = ExternalCredentialStore(self.client, profile).intake(token, value)
                require(metadata_state(self.client, profile, token) == "stored")
            return receipt

    def authorization(self, pid, action, *, kanban_owner=False, owner_console=False):
        require(action in ("authorize", "suspend") and self.ready())
        with self.locked():
            path, record = self._load(pid)
            require(self._is_prepared(path, record))
            current = self._authorization(path)
            if owner_console:
                kanban_owner = record["audience"] == KANBAN_INVENTORY_AUDIENCE
                if not kanban_owner and action == "suspend":
                    self.gate()
            if kanban_owner:
                require(self._inventory_source(path, record) is not None)
            if action == "authorize":
                if kanban_owner:
                    self.kanban_memory_preflight()
                else:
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
        if isinstance(request, dict) and set(request) == {"shared_credential", "app"}:
            return self.shared.consume(fingerprint, request["shared_credential"], request["app"])
        require(isinstance(request, dict) and set(request) == {"profile", "audience"})
        kanban = request["audience"] == KANBAN_INVENTORY_AUDIENCE and self.kanban_preflight is not None
        if not kanban:
            self.gate()
        with self.locked():
            path, record = self._load(request["profile"])
            require(fingerprint == record["fingerprint"] and request["audience"] == record["audience"]
                    and self._authorization(path) == "active" and self._is_prepared(path, record)
                    and record["expires_at"] > self.now())
            source = self._inventory_source(path, record)
            if kanban:
                require(source is not None)
                self.kanban_memory_preflight()
            profile = profile_from(record)
            with identity(self.client, profile, "consumer", path / "consumer.pem") as token:
                value = ExternalCredentialStore(self.client, profile).read_for_consumer(token)
            require(record["expires_at"] > self.now())
            return {"profile": request["profile"], "audience": record["audience"],
                    "scope": record["scope"], "expires_at": record["expires_at"], "value": value}
