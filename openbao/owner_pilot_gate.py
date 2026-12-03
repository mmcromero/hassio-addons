"""Owner-approved *synthetic fixture only* gate.
Not an independent review or authorization of real external secrets.
Same fail-closed monitoring and persistent holds as the permanent risk gate.
"""
import hashlib,json,os,secrets,tempfile,time
from provision import check,HEX
from direct_risk_gate import DirectRiskGate,read_private,checked_json,MAX_AGE
from owner_recovery import RecoveryError,save
SCOPE="synthetic-fixture-21"
DECISION="39081caf6bb450b01492564b548ca4452d40475d"
class OwnerPilotGate(DirectRiskGate):
    def __init__(self,root,admin,**kw):
        super().__init__(root,admin,**kw)
        self.approval=self.admin/"owner-pilot-approval.json"
        self.hold=self.admin/"owner-pilot-hold.json"
        self.seed=self.admin/"owner-pilot-seed.json"
    def _read_approval(self):
        raw=read_private(self.approval,True)
        if raw is None:return None
        v=checked_json(raw)
        check(set(v)=={"approved","scope","decision_ref","incident_sha256","hold_id"})
        check(v["approved"] is True and v["scope"]==SCOPE and v["decision_ref"]==DECISION)
        check(v["incident_sha256"]=="none" or HEX.fullmatch(v["incident_sha256"]))
        check(v["hold_id"]=="none" or HEX.fullmatch(v["hold_id"]))
        return v
    def seed_id(self):
        raw=read_private(self.seed,True)
        if raw is None:return None
        v=checked_json(raw);check(set(v)=={"scope","operation_id"} and v["scope"]==SCOPE)
        check(isinstance(v["operation_id"],str) and len(v["operation_id"])==32 and all(x in "0123456789abcdef" for x in v["operation_id"]))
        return v["operation_id"]
    def preflight(self):
        try:
            v=checked_json(read_private(self.root/"memory-status.json"));m=v["metrics"]
            check(type(v["observed_at"]) is int and self.clock()-MAX_AGE<=v["observed_at"]<=self.clock()+5)
            check(v["state"]=="NO_SWAP_OBSERVED" and type(m["swap_bytes"]) is int and m["swap_bytes"]==0 and type(m["bao_swap_bytes"]) is int and m["bao_swap_bytes"]==0)
            raw=read_private(self.root/"memory-incident.json",True)
            check(type(v["incident_recorded"]) is bool and v["incident_recorded"]==(raw is not None))
            check(type(v["swap_ever_observed"]) is bool and (not v["swap_ever_observed"] or raw is not None))
            return hashlib.sha256(raw).hexdigest() if raw is not None else "none"
        except (OSError,ValueError,TypeError,KeyError):
            raise RecoveryError("MEMORY_PREFLIGHT_BLOCKED") from None
    def approve_from_owner_panel(self):
        # Called after explicit owner action and recovery key proof.
        with self.lock:
            incident=self.preflight()
            if self.seed_id() is None:save(self.seed,json.dumps({"scope":SCOPE,"operation_id":secrets.token_hex(16)}).encode("ascii"))
            approval={"approved":True,"scope":SCOPE,"decision_ref":DECISION,"incident_sha256":incident,"hold_id":self._read_hold()}
            with tempfile.TemporaryDirectory(dir=self.admin) as d:
                from pathlib import Path
                p=Path(d)/"approval";save(p,json.dumps(approval).encode("ascii"));os.replace(p,self.approval)
                fd=os.open(self.admin,os.O_RDONLY|os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
            check(self._check())
