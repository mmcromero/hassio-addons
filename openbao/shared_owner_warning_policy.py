"""Owner-authorized shared credential warning gate, never an authorization layer.

The configured shared-current-memory mode accepts residual swap as a monitored
warning for explicit owner register/link/grant operations. No per-credential
exception or automatic grant; normal resource, principal and ACL checks remain.
"""
import json,math,re,time
from pathlib import Path
from external_intake import private_read
from owner_admin_preflight import OwnerAdminPreflight

ID=re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
PIN=re.compile(r"[a-f0-9]{64}\Z")
SOURCE=re.compile(r"[a-f0-9]{32}\Z")
SCOPE=re.compile(r"[a-z0-9][a-z0-9:_-]{0,79}\Z")
def require(v):
    if not v:raise ValueError("SHARED_OWNER_WARNING_POLICY_INVALID")
def matches(v,p):return isinstance(v,str) and p.fullmatch(v) is not None
class SharedOwnerWarningPolicy:
    def __init__(self,root,entries=None,*,clock=time.time):
        # Legacy option accepted for upgrade compatibility, no longer a policy
        # whitelist or permission source. Owner approval belongs to the domain.
        self.root=Path(root);self.clock=clock
    def allows(self,operation,record,app=None,fingerprint=None):
        if operation not in ("register","link","grant") or not isinstance(record,dict):return False
        if not matches(record.get("name"),ID) or not matches(record.get("provider"),ID):return False
        scope=record.get("scope")
        if not isinstance(scope,list) or not 1<=len(scope)<=8 or not all(matches(x,SCOPE) for x in scope) or scope!=sorted(set(scope)):return False
        if operation=="link" and not matches(record.get("source"),SOURCE):return False
        if operation=="register" and ("source" in record or "source_sha256" in record):return False
        if operation=="grant":
            if not matches(app,ID) or not matches(fingerprint,PIN):return False
        elif app is not None or fingerprint is not None:return False
        # Validate the existing monitored state and exact freshness/incident.
        # No swap => strict ordinary path; actual pressure/OOM/stale => deny.
        state=OwnerAdminPreflight(self.root,clock=self.clock)()
        if state["state"]!="SWAP_DETECTED":return False
        raw=json.loads(private_read(self.root/"memory-status.json",16384))
        require(type(raw["observed_at"]) is int and self.clock()-45<=raw["observed_at"]<=self.clock()+5 and raw["state"]==state["state"]
                and raw["metrics"]["swap_bytes"]==state["swap_bytes"] and raw["metrics"]["bao_swap_bytes"]==state["bao_swap_bytes"])
        metrics=raw["metrics"];events=metrics.get("events");psi=metrics.get("psi_avg10")
        require(isinstance(events,dict) and all(type(events.get(k)) is int and events[k]>=0 for k in ("high","max","oom","oom_kill"))
                and all(events[k]==0 for k in ("oom","oom_kill"))
                and ("oom_group_kill" not in events or type(events["oom_group_kill"]) is int and events["oom_group_kill"]==0))
        require(isinstance(psi,dict) and set(psi)=={"some","full"} and
                all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=100 for v in psi.values())
                and psi["full"]<5 and psi["some"]<10)
        return True
