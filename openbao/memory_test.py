import tempfile
from pathlib import Path
from memory_monitor import sample,classify,record
import json
with tempfile.TemporaryDirectory() as d:
    root=Path(d);cg=root/"cg";pr=root/"proc";cg.mkdir();(pr/"self").mkdir(parents=True);(pr/"7").mkdir()
    (pr/"self/cgroup").write_text("0::/\n")
    (pr/"7/status").write_text("VmSwap:\t0 kB\n")
    values={"memory.swap.current":"0","memory.swap.max":"max","memory.current":"1024","memory.events":"high 0\nmax 0\noom 0\noom_kill 0","memory.pressure":"some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0"}
    for k,v in values.items():(cg/k).write_text(v)
    a=sample(cg,pr,7);assert classify(a)=="NO_SWAP_OBSERVED"
    (cg/"memory.swap.current").write_text("4096")
    assert classify(sample(cg,pr,7))=="SWAP_DETECTED"
    record(root,"SWAP_DETECTED",sample(cg,pr,7),1)
    incident=(root/"memory-incident.json").read_bytes()
    record(root,"SWAP_DETECTED",sample(cg,pr,7),16,emit=False)
    assert json.loads((root/"memory-status.json").read_text())["observed_at"]==16
    assert (root/"memory-incident.json").read_bytes()==incident
    (cg/"memory.swap.current").write_text("0")
    record(root,"NO_SWAP_OBSERVED",sample(cg,pr,7),31)
    assert json.loads((root/"memory-status.json").read_text())["incident_recorded"]
    assert json.loads((root/"memory-status.json").read_text())["swap_ever_observed"]
    record(root,"SWAP_DETECTED",a,46,emit=False)
    assert (root/"memory-incident.json").read_bytes()!=incident
    (cg/"memory.pressure").write_text(values["memory.pressure"].replace("some avg10=0.00","some avg10=10.00"))
    assert classify(sample(cg,pr,7))=="PRESSURE_HIGH"
    (cg/"memory.events").write_text(values["memory.events"].replace("oom_kill 0","oom_kill 1"))
    assert classify(sample(cg,pr,7))=="OOM_RECORDED"
    (cg/"memory.swap.current").write_text("4096")
    assert classify(sample(cg,pr,7))=="OOM_RECORDED"
    (cg/"memory.events").write_text(values["memory.events"])
    assert classify(sample(cg,pr,7))=="PRESSURE_HIGH"
    (cg/"memory.pressure").write_text(values["memory.pressure"])
    old=sample(cg,pr,7)
    (cg/"memory.events").write_text(values["memory.events"].replace("high 0","high 1"))
    assert classify(sample(cg,pr,7),old)=="MEMORY_LIMIT_EVENT"
    record(root,"MEMORY_LIMIT_EVENT",sample(cg,pr,7),61,emit=False)
    assert json.loads((root/"memory-status.json").read_text())["swap_ever_observed"]
    (cg/"memory.swap.current").unlink()
    try:sample(cg,pr,7)
    except OSError:pass
    else:raise AssertionError("missing metric accepted")
print("OPENBAO_MEMORY_CONTRACT=PASS")
