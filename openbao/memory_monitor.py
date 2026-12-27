"""Read-only memory monitoring for the container. Does not prevent paging."""
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

INTERVAL = 15
HEARTBEAT = 300

def sample(cgroup=Path("/sys/fs/cgroup"), proc=Path("/proc"), pid=None):
    # HAOS container cgroup namespace: require unified root to avoid reading host metrics as app metrics.
    if (proc/"self/cgroup").read_text().strip() != "0::/":
        raise ValueError("not container cgroup root")
    def number(name):
        value=(cgroup/name).read_text().strip()
        if not value.isascii() or not value.isdecimal():
            raise ValueError("non-numeric metric")
        return int(value)
    current=number("memory.swap.current")
    limit=(cgroup/"memory.swap.max").read_text().strip()
    if limit != "max" and (not limit.isascii() or not limit.isdecimal()):
        raise ValueError("invalid swap limit")
    events={}
    for line in (cgroup/"memory.events").read_text().splitlines():
        key,value=line.split()
        if key in ("high","max","oom","oom_kill","oom_group_kill"):
            events[key]=int(value)
    if not {"high","max","oom","oom_kill"}<=set(events) or min(events.values())<0:
        raise ValueError("missing memory events")
    pressure={}
    for line in (cgroup/"memory.pressure").read_text().splitlines():
        key=line.split()[0]
        match=re.search(r"\bavg10=(\d+(?:\.\d+)?)\b",line)
        if key in ("some","full") and match:
            pressure[key]=float(match.group(1))
    if set(pressure)!={"some","full"} or any(not 0<=v<=100 for v in pressure.values()):
        raise ValueError("missing pressure")
    vmswap=None
    if pid is not None:
        m=re.search(r"^VmSwap:\s+(\d+)\s+kB$", (proc/str(pid)/"status").read_text(),re.M)
        if not m: raise ValueError("missing VmSwap")
        vmswap=int(m.group(1))*1024
    return {"swap_bytes":current,"swap_limit":limit,"bao_swap_bytes":vmswap,
            "memory_bytes":number("memory.current"),"events":events,"psi_avg10":pressure}

def classify(value, previous=None):
    if any(value["events"].get(k,0)>0 for k in ("oom","oom_kill","oom_group_kill")):
        return "OOM_RECORDED"
    if value["psi_avg10"]["full"]>=5 or value["psi_avg10"]["some"]>=10:
        return "PRESSURE_HIGH"
    if previous and any(value["events"][k]>previous["events"][k] for k in ("high","max")):
        return "MEMORY_LIMIT_EVENT"
    if value["swap_bytes"]>0 or (value["bao_swap_bytes"] or 0)>0:
        return "SWAP_DETECTED"
    return "NO_SWAP_OBSERVED"

def record(root, status, metrics, now, *, emit=True):
    # Persist only numeric operational metadata. Sticky incident receipt survives a restart.
    state=root/"memory-status.json"
    incident=root/"memory-incident.json"
    def write(path,obj):
        if path.is_symlink(): raise ValueError("unsafe status path")
        import tempfile
        fd,name=tempfile.mkstemp(prefix=".memory-",dir=root)
        try:
            with os.fdopen(fd,"w") as f:
                json.dump(obj,f,sort_keys=True);f.write("\n");f.flush();os.fsync(f.fileno())
            os.replace(name,path)
            directory_fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(directory_fd)
            finally:os.close(directory_fd)
        finally:
            if os.path.exists(name):os.unlink(name)
    obj={"state":status,"observed_at":now,"metrics":metrics,"prevention":False}
    if incident.is_symlink():raise ValueError("unsafe incident path")
    prior=json.loads(incident.read_text()) if incident.exists() else {}
    active_swap=metrics is not None and (metrics.get("swap_bytes",0)>0 or (metrics.get("bao_swap_bytes") or 0)>0)
    obj["swap_ever_observed"]=status=="SWAP_DETECTED" or active_swap or prior.get("swap_ever_observed",False)
    if status not in ("NO_SWAP_OBSERVED","MONITOR_STARTING") and (prior.get("state")!=status or
                                       prior.get("swap_ever_observed")!=obj["swap_ever_observed"] or
                                       not state.exists() or
                                       json.loads(state.read_text()).get("state")!=status):
        write(incident,obj)
    obj["incident_recorded"]=incident.exists()
    write(state,obj)
    if emit:
        print("OPENBAO_MEMORY "+json.dumps(obj,sort_keys=True),flush=True)

def supervise(command,root,*,required_child=None, managed=None):
    # Same uid, no extra capabilities, no write to cgroups or global swap.
    proc=subprocess.Popen(command) if managed is None else managed.start()
    stopping=False
    def forward(signum,frame):
        nonlocal stopping
        stopping=True
        if managed is not None:
            managed.halt(signum)
        elif proc.poll() is None:proc.send_signal(signum)
    old={s:signal.signal(s,forward) for s in (signal.SIGTERM,signal.SIGINT)}
    previous=None;last=None;last_emit=0
    try:
        while True:
            if managed is not None:
                proc, moving = managed.snapshot()
                if moving and not stopping:
                    time.sleep(0.1)
                    continue
            if proc.poll() is not None:
                break
            children=required_child if isinstance(required_child,tuple) else (() if required_child is None else (required_child,))
            if any(child.poll() is not None for child in children) and not stopping:
                print("OPENBAO_CREDENTIAL_ADMIN=UNAVAILABLE", flush=True)
                return 1
            try:
                value=sample(pid=proc.pid)
                status=classify(value,previous)
                previous=value
            except (OSError,ValueError):
                value=None;status="MONITOR_UNAVAILABLE"
            now=time.monotonic()
            emit=status!=last or now-last_emit>=HEARTBEAT
            record(root,status,value,int(time.time()),emit=emit)
            if emit:
                last=status;last_emit=now
            try:proc.wait(timeout=INTERVAL)
            except subprocess.TimeoutExpired:pass
        return proc.returncode if proc.returncode>=0 else 128-proc.returncode
    finally:
        if managed is not None:
            managed.close()
        elif proc.poll() is None:
            proc.terminate()
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        for s,handler in old.items():signal.signal(s,handler)
