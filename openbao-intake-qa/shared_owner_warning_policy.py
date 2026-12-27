"""Explicit owner-approved residual-swap exception for one existing shared credential link/grant.
Not a general gate replacement. No consumer secret read, no issuance, no rotation.
"""
import json,re,time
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
    def __init__(self,root,entries,*,clock=time.time):
        require(isinstance(entries,list) and len(entries)<=16)
        self.root=Path(root);self.clock=clock;self.entries={}
        for e in entries:
            require(isinstance(e,dict) and set(e)=={"name","source","provider","scope","app","fingerprint"})
            require(matches(e["name"],ID) and matches(e["source"],SOURCE) and matches(e["provider"],ID)
                    and matches(e["app"],ID) and matches(e["fingerprint"],PIN))
            scope=e["scope"];require(isinstance(scope,list) and 1<=len(scope)<=8 and all(matches(x,SCOPE) for x in scope) and scope==sorted(set(scope)))
            require(e["name"] not in self.entries and all(e["source"]!=x["source"] and e["fingerprint"]!=x["fingerprint"] for x in self.entries.values()))
            self.entries[e["name"]]={**e,"scope":list(scope)}
    def allows(self,operation,record,app=None,fingerprint=None):
        # Return false for any unmatched operation: caller's strict default remains.
        e=self.entries.get(record.get("name"))
        if not e or operation not in ("link","grant"):return False
        if not all(record.get(k)==e[k] for k in ("source","provider","scope")):return False
        if operation=="grant" and (app!=e["app"] or fingerprint!=e["fingerprint"]):return False
        if operation=="link" and (app is not None or fingerprint is not None):return False
        # OwnerAdminPreflight validates host memory sample: age,
        # consistency, counters, preservation of historical incident.
        state=OwnerAdminPreflight(self.root,clock=self.clock)()
        raw=json.loads(private_read(self.root/"memory-status.json",16384))
        require(type(raw["observed_at"]) is int and self.clock()-45<=raw["observed_at"]<=self.clock()+5 and raw["state"]==state["state"]
                and raw["metrics"]["swap_bytes"]==state["swap_bytes"] and raw["metrics"]["bao_swap_bytes"]==state["bao_swap_bytes"])
        events=raw["metrics"].get("events")
        require(isinstance(events,dict) and all(type(events.get(k)) is int and events[k]==0 for k in ("oom","oom_kill"))
                and ("oom_group_kill" not in events or type(events["oom_group_kill"]) is int and events["oom_group_kill"]==0))
        # No active swap => strict existing path, not a special success.
        return state["state"]=="SWAP_DETECTED"
