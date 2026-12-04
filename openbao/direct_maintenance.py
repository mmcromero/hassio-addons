"""Optional direct lease renewal: no implicit enrollment or first issuance.
Uses the authenticated administrator's existing lifecycle and journal. A fixed
initial operation ID selects the explicitly issued lease; no bearer is returned.
"""
import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path
from provision import check, path_for


class LeaseMaintenance:
    def __init__(self, admin, fingerprint, contract, directory, initial_operation_id,
                 *, now=lambda: int(time.time()*1000), lead_seconds=240, state_name):
        path_for("operation", initial_operation_id)
        check(type(lead_seconds) is int and 30 <= lead_seconds < contract.request.ttl)
        self.admin, self.fingerprint, self.contract = admin, fingerprint, contract
        self.now, self.lead = now, lead_seconds * 1000
        self.initial = initial_operation_id
        self.directory = Path(directory)
        st = self.directory.lstat()
        check(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077)
        check(isinstance(state_name, str) and Path(state_name).name == state_name and state_name not in (".", ".."))
        self.path = self.directory / state_name

    def _call(self, operation, **args):
        return self.admin.execute(self.fingerprint, {"contract": self.contract.contract_id,
                                                     "operation": operation, **args})

    def _read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, encoding="ascii") as f:
            s = os.fstat(f.fileno())
            check(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077 and s.st_size <= 4096)
            value = json.load(f)
        check(set(value) == {"binding", "initial", "lease_id", "rotation_id"})
        check(value["binding"] == self.contract.binding() and value["initial"] == self.initial)
        path_for("lease", value["lease_id"])
        if value["rotation_id"] is not None:
            path_for("operation", value["rotation_id"])
        return value

    def _save(self, lease_id, rotation_id=None):
        path_for("lease", lease_id)
        if rotation_id is not None:
            path_for("operation", rotation_id)
        value = {"binding": self.contract.binding(), "initial": self.initial,
                 "lease_id": lease_id, "rotation_id": rotation_id}
        with tempfile.TemporaryDirectory(dir=self.directory) as tmp:
            target = Path(tmp) / "state"
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as f:
                json.dump(value, f);f.flush();os.fsync(f.fileno())
            os.replace(target, self.path)
            d = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:os.fsync(d)
            finally:os.close(d)
        return value

    def tick(self):
        # Never issue on its own. Owner must register, authorize and issue the seed.
        enrollment = self.admin.lifecycle.journal.enrollment(self.contract.binding())
        if not enrollment or enrollment["state"] != "active":
            return "INACTIVE"
        state = self._read()
        if state is None:
            first = self._call("lookup", operation_id=self.initial)
            check(first["phase"] == "grant_published")
            state = self._save(first["lease_id"])
        lease = state["lease_id"]
        status = self._call("status", lease_id=lease)
        rotation = state["rotation_id"]
        if status["phase"] == "destroyed" and rotation is None:
            # Explicitly revoked without pending rotation: never revive.
            return "STOPPED_REVOKED"
        if rotation is None:
            check(status["phase"] == "grant_published")
            if status["expires_at"] - self.now() > self.lead:
                try:
                    check(self._call("verify", lease_id=lease)["consumer_confirmed"])
                except Exception:
                    self._call("resume", lease_id=lease)
                    check(self._call("verify", lease_id=lease)["consumer_confirmed"])
                return "ACTIVE"
            rotation = hashlib.sha256(("direct-maintenance-v1:"+self.contract.binding()+":"+lease).encode("ascii")).hexdigest()[:32]
            # Persist before any remote mutation; reuse after timeout or restart.
            self._save(lease, rotation)
        key = hashlib.sha256(("renew"+lease+rotation).encode("ascii")).hexdigest()[:32]
        replacement = self.admin.lifecycle.journal.issuance(self.contract.binding(), key)
        if replacement is not None:
            pending = self._call("status", lease_id=replacement)
            if pending["phase"] == "delivery_pending":
                self._call("resume", lease_id=replacement)
            elif pending["phase"] == "grant_published" and pending["expires_at"] > self.now():
                # After process restart the consumer may have lost its in-memory value.
                try:check(self._call("verify", lease_id=replacement)["consumer_confirmed"])
                except Exception:self._call("resume", lease_id=replacement)
        new = self._call("renew", lease_id=lease, operation_id=rotation)
        check(new["lease_id"] != lease and new["phase"] == "grant_published" and new["expires_at"] > self.now())
        check(self._call("verify", lease_id=new["lease_id"])["consumer_confirmed"])
        check(self._call("status", lease_id=lease)["phase"] == "destroyed")
        self._save(new["lease_id"])
        return "RENEWED"


class DirectMaintenance(LeaseMaintenance):
    """Compatibility path; the installed pilot retains its original state filename."""
    def __init__(self, admin, fingerprint, contract, directory, initial_operation_id,
                 *, now=lambda: int(time.time()*1000), lead_seconds=240):
        check(contract.request.consumer == "portal-direct")
        super().__init__(admin, fingerprint, contract, directory, initial_operation_id,
                         now=now, lead_seconds=lead_seconds, state_name="direct-maintenance.json")
