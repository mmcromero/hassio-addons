"""Private, durable lifecycle records. Store only validated metadata."""

import fcntl
import json
import os
import sqlite3
import stat
import time
from contextlib import contextmanager
from pathlib import Path

from provision import HEX, NAME, check, path_for


PHASES = {
    None: {"issuing", "issued"},
    "issuing": {"issued", "issuance_absent", "unpublished_revocation_pending"},
    "issuance_absent": set(),
    "issued": {"delivery_pending", "unpublished_revocation_pending"},
    "delivery_pending": {"consumer_created", "unpublished_revocation_pending"},
    "consumer_created": {"grant_published", "revocation_pending"},
    "grant_published": {"revocation_pending"},
    "revocation_pending": {"revocation_pending", "destination_denied"},
    "destination_denied": {"revocation_pending", "consumer_removed"},
    "consumer_removed": {"revocation_pending", "destroyed"},
    "unpublished_revocation_pending": {"unpublished_revocation_pending", "unpublished_destroyed"},
    "unpublished_destroyed": set(),
    "destroyed": set(),
}


class CredentialJournal:
    """Transactions serialize phase changes across processes on one host."""

    def __init__(self, directory):
        directory = Path(directory)
        mode = directory.lstat().st_mode
        check(stat.S_ISDIR(mode) and mode & 0o077 == 0 and directory.stat().st_uid == os.getuid())
        self.path = directory / "lifecycle.sqlite3"
        fd = os.open(self.path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        try:
            st = os.fstat(fd)
            check(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077 == 0)
        finally:
            os.close(fd)
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS lease (lease_id TEXT PRIMARY KEY, meta TEXT NOT NULL, "
                       "phase TEXT NOT NULL, receipt TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS issuance (contract_hash TEXT NOT NULL, "
                       "operation_id TEXT NOT NULL, lease_id TEXT NOT NULL UNIQUE, "
                       "PRIMARY KEY (contract_hash, operation_id))")
            db.execute("CREATE TABLE IF NOT EXISTS replacement (lease_id TEXT PRIMARY KEY, "
                       "operation_id TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS lease_event (sequence INTEGER PRIMARY KEY, "
                       "lease_id TEXT NOT NULL, phase TEXT NOT NULL, timestamp_ms INTEGER NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS lease_event_lookup ON lease_event(lease_id, sequence)")
            db.execute("CREATE TABLE IF NOT EXISTS legacy_cleanup ("
                       "lease_id TEXT PRIMARY KEY, destination_binding TEXT NOT NULL, "
                       "fingerprint TEXT NOT NULL, timestamp_ms INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS consumer_enrollment ("
                       "binding TEXT PRIMARY KEY, project TEXT NOT NULL, state TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS consumer_enrollment_event ("
                       "sequence INTEGER PRIMARY KEY, binding TEXT NOT NULL, project TEXT NOT NULL, "
                       "state TEXT NOT NULL, fingerprint TEXT NOT NULL, timestamp_ms INTEGER NOT NULL)")

    def legacy_cleanup(self, lease_id):
        path_for("lease", lease_id)
        with self._connect() as db:
            row = db.execute("SELECT destination_binding FROM legacy_cleanup WHERE lease_id=?",
                             (lease_id,)).fetchone()
        return row[0] if row else None

    def authorize_legacy_cleanup(self, lease_id, binding, fingerprint):
        path_for("lease", lease_id)
        check(HEX.fullmatch(binding) and HEX.fullmatch(fingerprint))
        with self._connect() as db:
            db.execute("INSERT INTO legacy_cleanup VALUES (?,?,?,?)",
                       (lease_id, binding, fingerprint, int(time.time() * 1000)))

    def enrollment(self, binding):
        check(HEX.fullmatch(binding))
        with self._connect() as db:
            row = db.execute("SELECT project,state FROM consumer_enrollment WHERE binding=?",
                             (binding,)).fetchone()
        return {"project": row[0], "state": row[1]} if row else None

    def change_enrollment(self, binding, project, state, fingerprint):
        check(HEX.fullmatch(binding) and HEX.fullmatch(fingerprint) and NAME.fullmatch(project))
        transitions = {
            "pending": (None,),
            "active": ("pending", "suspended"),
            "suspended": ("active",),
        }
        check(state in transitions)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT project,state FROM consumer_enrollment WHERE binding=?",
                             (binding,)).fetchone()
            if row:
                check(row[0] == project)
                if row[1] == state:
                    return {"project": project, "state": state}
            check((row[1] if row else None) in transitions[state])
            db.execute("INSERT INTO consumer_enrollment VALUES (?,?,?) ON CONFLICT(binding) "
                       "DO UPDATE SET state=excluded.state", (binding, project, state))
            db.execute("INSERT INTO consumer_enrollment_event(binding,project,state,fingerprint,timestamp_ms) "
                       "VALUES (?,?,?,?,?)", (binding, project, state, fingerprint, int(time.time() * 1000)))
        return {"project": project, "state": state}

    @contextmanager
    def operation(self):
        """Serialize remote effects for callers sharing the same journal."""
        fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db
        finally:
            db.close()

    def read(self, lease_id):
        path_for("journal", lease_id)
        with self._connect() as db:
            row = db.execute("SELECT meta, phase, receipt FROM lease WHERE lease_id=?", (lease_id,)).fetchone()
        check(row is not None)
        meta, phase, receipt = row
        return json.loads(meta), phase, json.loads(receipt)

    def history(self, lease_id):
        path_for("lease", lease_id)
        with self._connect() as db:
            rows = db.execute("SELECT phase, timestamp_ms FROM lease_event WHERE lease_id=? "
                              "ORDER BY sequence DESC LIMIT 32", (lease_id,)).fetchall()
        return [{"phase": phase, "timestamp_ms": timestamp} for phase, timestamp in reversed(rows)]

    def contract_leases(self, binding, *, before=None, limit=20):
        """Bounded metadata-only list; cursor is the previous page's lease ID."""
        check(HEX.fullmatch(binding) and type(limit) is int and 1 <= limit <= 20)
        if before is not None:
            path_for("lease", before)
            check(self.read(before)[0].get("contract_hash") == binding)
        with self._connect() as db:
            rows = db.execute(
                "SELECT lease_id,phase,json_extract(meta,'$.issued_at'),json_extract(meta,'$.expires_at') "
                "FROM lease WHERE json_extract(meta,'$.contract_hash')=? AND (? IS NULL OR lease_id<?) "
                "ORDER BY lease_id DESC LIMIT ?", (binding,before,before,limit+1)).fetchall()
        return {"leases":[{"lease_id":lid,"phase":phase,"issued_at":issued,"expires_at":expires}
                          for lid,phase,issued,expires in rows[:limit]],
                "next_before":rows[limit-1][0] if len(rows)>limit else None}

    def has_unfinished(self, binding):
        check(HEX.fullmatch(binding))
        with self._connect() as db:
            return db.execute("SELECT 1 FROM lease WHERE json_extract(meta,'$.contract_hash')=? "
                              "AND phase NOT IN ('destroyed','issuance_absent','unpublished_destroyed') LIMIT 1", (binding,)).fetchone() is not None

    def pending(self):
        with self._connect() as db:
            return db.execute(
                "SELECT lease_id, phase FROM lease WHERE phase IN "
                "('issuing','delivery_pending','consumer_created','revocation_pending',"
                "'destination_denied','consumer_removed','unpublished_revocation_pending') ORDER BY lease_id"
            ).fetchall()

    def reserve_replacement(self, lease_id, operation_id):
        path_for("lease", lease_id)
        path_for("operation", operation_id)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO replacement VALUES (?, ?)", (lease_id, operation_id))
            row = db.execute("SELECT operation_id FROM replacement WHERE lease_id=?", (lease_id,)).fetchone()
            check(row[0] == operation_id)

    def issuance(self, contract_hash, operation_id):
        path_for("journal", operation_id)
        with self._connect() as db:
            row = db.execute("SELECT lease_id FROM issuance WHERE contract_hash=? AND operation_id=?",
                             (contract_hash, operation_id)).fetchone()
        return row[0] if row else None

    def record(self, meta, phase, receipt, *, operation_id=None):
        lease_id = meta["lease_id"]
        path_for(meta["service"], lease_id)
        required = {"lease_id", "service", "consumer", "audience", "issued_at",
                    "expires_at", "token_hash", "state"}
        check(required <= set(meta) <= required | {"contract_hash"})
        if "contract_hash" in meta:
            check(HEX.fullmatch(meta["contract_hash"]))
        check(all(isinstance(meta[k], str) and NAME.fullmatch(meta[k])
                  for k in ("consumer", "audience")))
        check(HEX.fullmatch(meta["token_hash"]) and meta["state"] == "issued")
        issued = meta["issued_at"]
        expires = meta["expires_at"]
        check(type(issued) is int and type(expires) is int and 60000 <= expires - issued <= 900000)
        safe_receipt = self._receipt(meta, phase, receipt)
        payload = json.dumps(meta, sort_keys=True)
        proof = json.dumps(safe_receipt, sort_keys=True)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT meta, phase, receipt FROM lease WHERE lease_id=?", (lease_id,)).fetchone()
            previous = current[1] if current else None
            check(phase in PHASES[previous])
            if operation_id is not None:
                check(current is None and phase == "issuing")
                path_for("journal", operation_id)
                db.execute("INSERT INTO issuance VALUES (?, ?, ?)",
                           (meta["contract_hash"], operation_id, lease_id))
            if current is None:
                db.execute("INSERT INTO lease VALUES (?, ?, ?, ?)", (lease_id, payload, phase, proof))
            else:
                check(current[0] == payload and (previous == "delivery_pending" or current[2] == proof))
                db.execute("UPDATE lease SET phase=?, receipt=? WHERE lease_id=?", (phase, proof, lease_id))
            db.execute("INSERT INTO lease_event(lease_id, phase, timestamp_ms) VALUES (?, ?, ?)",
                       (lease_id, phase, int(time.time() * 1000)))

    @staticmethod
    def _receipt(meta, phase, receipt):
        if phase in ("issuing", "issuance_absent", "issued", "delivery_pending",
                     "unpublished_revocation_pending", "unpublished_destroyed"):
            check(receipt is None)
            return None
        check(isinstance(receipt, dict))
        lease = meta["lease_id"]
        if receipt == {"credential_id": lease}:
            return receipt
        if meta["consumer"] == "portal-direct":
            expected = {"lease_id": lease, "credential_id": lease[:16], "state": "direct_consumer_verified"}
            check(receipt == expected)
            return expected
        # n8n receipts bind the deterministic credential ID, name and type to this lease.
        expected = {
            "lease_id": lease,
            "credential_id": lease[:16],
            "name": "OpenBao homologacao " + meta["service"] + " " + lease,
            "type": "httpHeaderAuth",
            "state": "consumer_created_verified",
        }
        check(receipt == expected)
        return expected
