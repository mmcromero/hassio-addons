#!/usr/bin/env python3
"""Owner-local, atomic configuration migration; never emits credentials."""
import argparse, json, os, stat, tempfile
from pathlib import Path

SERVICES={"ha","atlas","forja","publisher","ssh","n8n","kanban","credenciais","midias","wallet"}
PRIVATE={"atlas_grants","app_lifecycle","registry_grants","admin_grants","event_types","app_protected_grants"}

def migrate(config):
    result=dict(config)
    shared=dict(config.get("shared_routes",{}))
    for service in SERVICES-set(shared):
        candidates=[{k:v for k,v in item["routes"][service].items() if k not in PRIVATE}
                    for item in config["identities"].values() if service in item["routes"]]
        if not candidates:continue
        # All transport credentials must match or the operator must choose.
        transports=[{k:v for k,v in r.items() if k!="tools"} for r in candidates]
        if any(t!=transports[0] for t in transports):
            # Atlas can have distinct identity credentials. Never pick one silently.
            continue
        shared[service]={**transports[0],"tools":sorted(set().union(*(r["tools"] for r in candidates)))}
    result["shared_routes"]=shared
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("config",type=Path)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args(); path=args.config
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_mode&0o022 or not 0<info.st_size<=1048576:
            raise SystemExit("CONFIG_NOT_PROTECTED")
        raw=f.read(1048577)
    data=json.loads(raw); updated=migrate(data)
    print("SHARED_SERVICES="+",".join(sorted(updated["shared_routes"])))
    if not args.apply or updated==data:return
    # Retain exact pre-migration file in adjacent private backup.
    backup=path.with_name(path.name+".before-shared")
    try:
        fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
    except FileExistsError:raise SystemExit("BACKUP_EXISTS; reconcile before retry")
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".shared-")
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),info.st_uid,info.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(info.st_mode))
            f.write((json.dumps(updated,ensure_ascii=False,indent=2)+"\n").encode());f.flush();os.fsync(f.fileno())
        now=path.lstat()
        if (now.st_ino,now.st_dev,now.st_mtime_ns,now.st_size)!=(info.st_ino,info.st_dev,info.st_mtime_ns,info.st_size):
            raise SystemExit("CONFIG_CHANGED")
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
        print("SHARED_ROUTES_MIGRATION=PASS")
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

if __name__=="__main__":main()
