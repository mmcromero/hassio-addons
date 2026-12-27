"""Internal, durable one-use owner decisions for typed privileged operations.

This module is not an authorization endpoint. The only caller of approve or
revoke must be the existing authenticated HA owner panel. Revisions and
bindings are computed by the trusted operator, not accepted from MCP clients.
Never put secrets, options, paths, policies or raw errors in this journal.
"""
import hashlib
import fcntl
import json
import os
import re
import secrets
import sqlite3
import stat
import threading
from dataclasses import dataclass, asdict
from pathlib import Path

AGENT = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,63}\Z')
PROFILE = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
HASH = re.compile(r'[a-f0-9]{64}\Z')
RID = re.compile(r'[a-f0-9]{32}\Z')
KINDS = frozenset(('secret_transfer', 'tailnet_add', 'tailnet_remove'))
FINAL = frozenset(('verified', 'uncertain', 'declined', 'revoked'))

class DecisionError(ValueError):
    pass

def require(ok, code):
    if not ok: raise DecisionError(code)

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',', ':'),ensure_ascii=True,allow_nan=False)

def sha(x): return hashlib.sha256(canonical(x).encode()).hexdigest()

@dataclass(frozen=True)
class Binding:
    agent: str
    kind: str
    profile: str
    profile_revision: str
    plan_revision: str
    detail: str = ""
    def __post_init__(self):
        require(isinstance(self.agent,str) and AGENT.fullmatch(self.agent),'agent_invalid')
        require(isinstance(self.kind,str) and self.kind in KINDS,'kind_invalid')
        require(isinstance(self.profile,str) and PROFILE.fullmatch(self.profile),'profile_invalid')
        require(all(isinstance(v,str) and HASH.fullmatch(v) for v in (self.profile_revision,self.plan_revision)),'revision_invalid')
        require(isinstance(self.detail,str) and ((self.kind=='secret_transfer' and self.detail in ('initial','rotate')) or (self.kind=='tailnet_add' and self.detail=='') or (self.kind=='tailnet_remove' and RID.fullmatch(self.detail))),'detail_invalid')
    @property
    def digest(self):return sha(asdict(self))

@dataclass(frozen=True)
class Execution:
    request_id: str
    execution_id: str
    binding: Binding

class OwnerOperations:
    """Owned by a single service process with private state directory.

    A request is not a grant. Approval can be revoked until claimed. Claim is
    atomic and durable BEFORE any side effect, even if the process subsequently
    crashes. A previously claimed request is never replayed. Startup marks any
    interrupted claim uncertain; remediation requires a new explicit decision.
    """
    def __init__(self,directory):
        directory=Path(directory);info=directory.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid==os.geteuid() and stat.S_IMODE(info.st_mode)==0o700,'private_directory_required')
        self.path=directory/'owner-operations.sqlite3';self.lock=threading.RLock()
        self.lease=self._private_fd(directory/'owner-operations.lock')
        try:
            try:fcntl.flock(self.lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise DecisionError('coordinator_busy') from None
            fd=self._private_fd(self.path);os.close(fd)
            self.db=sqlite3.connect(self.path,timeout=5,isolation_level=None,check_same_thread=False)
            self.db.execute('PRAGMA journal_mode=DELETE');self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY,binding TEXT NOT NULL,digest TEXT NOT NULL,status TEXT NOT NULL, execution TEXT, owner TEXT, receipt TEXT)')
            if 'receipt' not in {r[1] for r in self.db.execute('PRAGMA table_info(requests)')}:self.db.execute('ALTER TABLE requests ADD COLUMN receipt TEXT')
            if 'scope_id' not in {r[1] for r in self.db.execute('PRAGMA table_info(requests)')}:self.db.execute('ALTER TABLE requests ADD COLUMN scope_id TEXT')
            self.db.execute('CREATE TABLE IF NOT EXISTS authorized_scopes (id TEXT PRIMARY KEY, agent TEXT NOT NULL, kind TEXT NOT NULL, profile TEXT NOT NULL, revision TEXT NOT NULL, detail TEXT NOT NULL, owner TEXT NOT NULL, active INTEGER NOT NULL)')
            self.db.execute('CREATE UNIQUE INDEX IF NOT EXISTS active_scope ON authorized_scopes(agent,kind,profile,revision,detail) WHERE active=1')
            self.db.execute('CREATE UNIQUE INDEX IF NOT EXISTS active_binding ON requests(digest) WHERE status IN (\'pending\',\'approved\',\'consumed\')')
            # Only after the exclusive coordinator lease is held: a prior
            # interrupted claim is ambiguous and must never be replayed.
            self.db.execute("UPDATE requests SET status='uncertain' WHERE status='consumed'")
        except Exception:
            if hasattr(self,'db'):self.db.close()
            os.close(self.lease);raise
    @staticmethod
    def _private_fd(path):
        fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            info=os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and info.st_nlink==1 and stat.S_IMODE(info.st_mode)==0o600,'private_file_required')
            return fd
        except Exception:os.close(fd);raise
    def close(self):
        with self.lock:
            try:self.db.close()
            finally:os.close(self.lease)
    def _row(self,rid):
        require(isinstance(rid,str) and RID.fullmatch(rid),'request_invalid')
        r=self.db.execute('SELECT binding,digest,status,execution,owner FROM requests WHERE id=?',(rid,)).fetchone()
        if r is None:return None
        binding=Binding(**json.loads(r[0]));require(binding.digest==r[1],'journal_integrity')
        return binding,*r[1:]
    def propose(self,binding):
        require(isinstance(binding,Binding),'binding_invalid')
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self.db.execute("SELECT id,status FROM requests WHERE digest=? ORDER BY rowid DESC LIMIT 1",(binding.digest,)).fetchone()
                if row:self.db.execute('COMMIT');return row
                # Bound active requests; terminal audit records are kept.
                require(self.db.execute("SELECT count(*) FROM requests WHERE status IN ('pending','approved','consumed')").fetchone()[0]<128,'queue_full')
                rid=secrets.token_hex(16)
                self.db.execute("INSERT INTO requests (id,binding,digest,status,execution,owner) VALUES (?,?,?,'pending',NULL,NULL)",(rid,canonical(asdict(binding)),binding.digest))
                self.db.execute('COMMIT');return rid,'pending'
            except Exception:self.db.execute('ROLLBACK');raise
    def status(self,agent,rid):
        """Only safe own status; no existence oracle for other agents."""
        with self.lock:
            row=self._row(rid)
            return row[2] if row and row[0].agent==agent else 'unknown'
    def owner_requests(self):
        """HA owner panel only: active ops and recent terminal receipts, no secrets."""
        with self.lock:
            ids=[r[0] for r in self.db.execute("SELECT id FROM requests WHERE status IN ('pending','approved','consumed') ORDER BY rowid LIMIT 128")]
            ids.extend(r[0] for r in self.db.execute("SELECT id FROM requests WHERE status NOT IN ('pending','approved','consumed') ORDER BY rowid DESC LIMIT 32"))
            return [(rid,*self.review(rid)) for rid in ids]
    def review(self,rid):
        """Owner UI only. Must reconstruct plan from protected profile and bind digest."""
        with self.lock:
            row=self._row(rid)
            return (row[0],row[2]) if row else None
    def decide(self,rid,owner,decision,reviewed_binding):
        require(isinstance(owner,str) and RID.fullmatch(owner),'owner_identity_invalid')
        require(decision in ('approve','decline','revoke'),'decision_invalid')
        require(isinstance(reviewed_binding,Binding),'review_invalid')
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self._row(rid); require(row is not None and row[0]==reviewed_binding,'review_changed')
                require(row[2]==('approved' if decision=='revoke' else 'pending'),'decision_conflict')
                result={'approve':'approved','decline':'declined','revoke':'revoked'}[decision]
                self.db.execute('UPDATE requests SET status=?,owner=? WHERE id=?',(result,owner,rid))
                self.db.execute('COMMIT');return result
            except Exception:self.db.execute('ROLLBACK');raise
    @staticmethod
    def _scope_key(binding):
        require(isinstance(binding,Binding),'binding_invalid')
        # Removal stays limited to the same registered profile; the exact
        # verified prior add receipt is checked by the coordinator each time.
        return (binding.agent,binding.kind,binding.profile,binding.profile_revision,
                'owned_removal' if binding.kind=='tailnet_remove' else binding.detail)
    def enable_scope(self,owner,binding):
        """Owner panel only: review the exact registered profile once.
        This is a persistent scoped authorization, not an automatic new mode.
        Existing mode and source/recipient constraints are still mandatory.
        """
        require(isinstance(owner,str) and RID.fullmatch(owner),'owner_identity_invalid')
        key=self._scope_key(binding)
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self.db.execute('SELECT id FROM authorized_scopes WHERE agent=? AND kind=? AND profile=? AND revision=? AND detail=? AND active=1',key).fetchone()
                if row:self.db.execute('COMMIT');return row[0]
                sid=secrets.token_hex(16)
                self.db.execute('INSERT INTO authorized_scopes VALUES (?,?,?,?,?,?,?,1)',(sid,*key,owner))
                self.db.execute('COMMIT');return sid
            except Exception:self.db.execute('ROLLBACK');raise
    def owner_scopes(self):
        with self.lock:
            return [{'id':row[0],'agent':row[1],'kind':row[2],'profile':row[3],'revision':row[4],'detail':row[5]}
                    for row in self.db.execute("SELECT id,agent,kind,profile,revision,detail FROM authorized_scopes WHERE active=1 ORDER BY rowid")]
    def disable_scope(self,owner,sid):
        """Owner panel only. Revoke unused receipts from that scope now."""
        require(isinstance(owner,str) and RID.fullmatch(owner) and isinstance(sid,str) and RID.fullmatch(sid),'owner_identity_invalid')
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                require(self.db.execute('UPDATE authorized_scopes SET active=0 WHERE id=? AND active=1',(sid,)).rowcount==1,'scope_unavailable')
                self.db.execute("UPDATE requests SET status='revoked' WHERE scope_id=? AND status='approved'",(sid,))
                self.db.execute('COMMIT')
            except Exception:self.db.execute('ROLLBACK');raise
    def allow_scoped(self,rid,binding):
        """Reuse actual owner decision if any. Never mint one from an agent.
        Every side effect still has an exact, durable one-use execution record.
        """
        key=self._scope_key(binding)
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self._row(rid);require(row is not None and row[0]==binding,'review_changed')
                if row[2]!='pending':self.db.execute('COMMIT');return row[2]
                scope=self.db.execute('SELECT id,owner FROM authorized_scopes WHERE agent=? AND kind=? AND profile=? AND revision=? AND detail=? AND active=1',key).fetchone()
                if scope is None:self.db.execute('COMMIT');return 'pending'
                self.db.execute("UPDATE requests SET status='approved',owner=?,scope_id=? WHERE id=?",(scope[1],scope[0],rid))
                self.db.execute('COMMIT');return 'approved'
            except Exception:self.db.execute('ROLLBACK');raise
    def claim(self,rid,binding):
        require(isinstance(binding,Binding),'binding_invalid')
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self._row(rid)
                require(row is not None and row[0]==binding and row[2]=='approved' and row[4] is not None,'operation_not_approved')
                sid=self.db.execute('SELECT scope_id FROM requests WHERE id=?',(rid,)).fetchone()[0]
                if sid is not None:
                    require(self.db.execute('SELECT active FROM authorized_scopes WHERE id=?',(sid,)).fetchone()==(1,),'scope_revoked')
                eid=secrets.token_hex(16)
                self.db.execute("UPDATE requests SET status='consumed',execution=? WHERE id=?",(eid,rid))
                self.db.execute('COMMIT');return Execution(rid,eid,binding)
            except Exception:self.db.execute('ROLLBACK');raise
    def verified_receipt(self,rid):
        """Trusted coordinator only. A verified add receipt may prove ownership
        of the exact rule for a new owner-reviewed revoke request."""
        with self.lock:
            row=self._row(rid)
            require(row is not None and row[2]=='verified' and row[0].kind=='tailnet_add','verified_add_required')
            value=self.db.execute('SELECT receipt FROM requests WHERE id=?',(rid,)).fetchone()[0]
            require(isinstance(value,str),'verified_receipt_required')
            receipt=json.loads(value);self._receipt(row[0],receipt)
            return receipt
    @staticmethod
    def _receipt(binding,receipt):
        # Store only exact metadata of a verified tailnet addition, never
        # policy content or arbitrary provider errors. Digest must equal the
        # approved plan revision, not merely a caller-supplied claim.
        require(binding.kind=='tailnet_add' and type(receipt) is dict and set(receipt)=={'profile','profile_revision','before_revision','after_revision','etag','operation','changed'},'receipt_invalid')
        require(receipt['profile']==binding.profile and receipt['profile_revision']==binding.profile_revision and receipt['operation']=='add' and type(receipt['changed']) is bool,'receipt_invalid')
        require(all(isinstance(receipt[k],str) and HASH.fullmatch(receipt[k]) for k in ('before_revision','after_revision')),'receipt_invalid')
        require(isinstance(receipt['etag'],str) and re.fullmatch(r'"[A-Za-z0-9:._/-]{1,128}"',receipt['etag']),'receipt_invalid')
        require(sha(receipt)==binding.plan_revision,'receipt_mismatch')
        return canonical(receipt)
    def finish(self,execution,verified,receipt=None):
        require(isinstance(execution,Execution) and type(verified) is bool,'execution_invalid')
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                row=self._row(execution.request_id)
                require(row is not None and row[0]==execution.binding and row[2]=='consumed' and row[3]==execution.execution_id,'execution_conflict')
                status='verified' if verified else 'uncertain'
                require(receipt is None or verified,'receipt_invalid')
                stored=self._receipt(execution.binding,receipt) if receipt is not None else None
                self.db.execute('UPDATE requests SET status=?,receipt=? WHERE id=?',(status,stored,execution.request_id));self.db.execute('COMMIT');return status
            except Exception:self.db.execute('ROLLBACK');raise
