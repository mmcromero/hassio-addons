"""Fail-closed local guard for permanent direct grants.
Monitoring is not prevention. Never acknowledge an incident or review automatically.
A hold blocks authorization, issuance, use and renewal; revocation stays available.
"""
import hashlib
import json
import os
import secrets
import stat
import tempfile
import threading
import time
from pathlib import Path
from provision import check, HEX

MAX_AGE=45

def read_private(path, optional=False):
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:
        if optional:return None
        raise
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        check(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077 and 0<s.st_size<=16384)
        raw=f.read(16385)
    check(len(raw)<=16384)
    return raw

def checked_json(raw):
    result=json.loads(raw)
    check(isinstance(result,dict))
    return result

class DirectRiskGate:
    def __init__(self, root, admin, *, clock=time.time):
        self.root,self.admin=Path(root),Path(admin)
        for p in (self.root,self.admin):
            s=p.lstat();check(stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and not s.st_mode&0o077)
        self.clock=clock;self.lock=threading.Lock();self.last=None
        self.approval=self.admin/"risk-approval.json"
        self.hold=self.admin/"risk-hold.json"

    def _read_approval(self):
        raw=read_private(self.approval,True)
        if raw is None:return None
        value=checked_json(raw)
        check(set(value)=={"approved","incident_sha256","hold_id","review_ref"})
        check(value["approved"] is True and isinstance(value["review_ref"],str) and
              (len(value["review_ref"])==40 or len(value["review_ref"])==64) and
              all(c in "0123456789abcdef" for c in value["review_ref"]))
        check(value["incident_sha256"]=="none" or HEX.fullmatch(value["incident_sha256"]))
        check(value["hold_id"]=="none" or HEX.fullmatch(value["hold_id"]))
        return value

    def _read_hold(self):
        raw=read_private(self.hold,True)
        if raw is None:return "none"
        value=checked_json(raw)
        check(set(value)=={"id","reason","created_at"} and HEX.fullmatch(value["id"]))
        return value["id"]

    def _latch(self,reason,hold_id,approval):
        # Preserve unresolved holds; a new unsafe event after an explicit
        # acknowledgment requires a new hold even if the old incident was accepted.
        if hold_id!="none" and (not approval or approval["hold_id"]!=hold_id):return
        with tempfile.TemporaryDirectory(dir=self.admin) as tmp:
            p=Path(tmp)/"hold"
            fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"w",encoding="ascii") as f:
                json.dump({"id":secrets.token_hex(32),"reason":reason,"created_at":int(self.clock())},f)
                f.flush();os.fsync(f.fileno())
            os.replace(p,self.hold)
            d=os.open(self.admin,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(d)
            finally:os.close(d)

    def _check(self):
        approval=self._read_approval();hold=self._read_hold()
        try:
            value=checked_json(read_private(self.root/"memory-status.json"))
            observed=value["observed_at"];metrics=value["metrics"]
            check(type(observed) is int and self.clock()-MAX_AGE<=observed<=self.clock()+5)
            if value["state"]=="MONITOR_STARTING" and metrics is None:
                return False
            check(value["state"]=="NO_SWAP_OBSERVED" and isinstance(metrics,dict) and
                  type(metrics["swap_bytes"]) is int and metrics["swap_bytes"]==0 and
                  type(metrics["bao_swap_bytes"]) is int and metrics["bao_swap_bytes"]==0)
            raw=read_private(self.root/"memory-incident.json",True)
            check(type(value["incident_recorded"]) is bool and value["incident_recorded"]==(raw is not None))
            check(type(value["swap_ever_observed"]) is bool and (not value["swap_ever_observed"] or raw is not None))
            incident=hashlib.sha256(raw).hexdigest() if raw is not None else "none"
        except (OSError,ValueError,TypeError,KeyError):
            self._latch("MEMORY_UNSAFE_OR_UNAVAILABLE",hold,approval)
            return False
        if not approval:return False
        if approval["incident_sha256"]!=incident:
            self._latch("UNREVIEWED_MEMORY_INCIDENT",hold,approval)
            return False
        return approval["hold_id"]==hold

    def allowed(self):
        with self.lock:
            try:allowed=self._check() is True
            except (OSError,ValueError,TypeError,KeyError):allowed=False
            if allowed!=self.last:
                print("DIRECT_RISK_GATE="+("OPEN" if allowed else "BLOCKED"),flush=True)
                self.last=allowed
            return allowed
