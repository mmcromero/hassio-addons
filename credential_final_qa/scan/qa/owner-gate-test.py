import tempfile,time,json,os,hashlib
from pathlib import Path
from owner_pilot_gate import OwnerPilotGate
os.umask(0o077)
with tempfile.TemporaryDirectory() as d:
 p=Path(d);a=p/"admin";a.mkdir(mode=0o700)
 m={"swap_bytes":0,"bao_swap_bytes":0};now=int(time.time())
 state={"state":"NO_SWAP_OBSERVED","observed_at":now,"metrics":m,"incident_recorded":False,"swap_ever_observed":False}
 def put(): (p/"memory-status.json").write_text(json.dumps(state))
 put();g=OwnerPilotGate(p,a,clock=lambda:now);assert not g.allowed()
 g.approve_from_owner_panel();assert g.allowed();seed=g.seed_id();assert seed
 assert not (a/"risk-approval.json").exists()
 m["swap_bytes"]=1;state["state"]="SWAP_DETECTED";put();assert not g.allowed()
 try:g.approve_from_owner_panel()
 except ValueError:pass
 else:raise AssertionError("unsafe approved")
 m["swap_bytes"]=0;state["state"]="NO_SWAP_OBSERVED";put();assert not g.allowed()
 g.approve_from_owner_panel();assert g.allowed() and g.seed_id()==seed
print("OWNER_PILOT_GATE_RESULT=PASS")
