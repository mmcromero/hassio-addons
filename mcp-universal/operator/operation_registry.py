"""Read-only protected profile registry for the separate operator process.

The registry is data, not code: no credentials, paths, command templates,
addresses of arbitrary HTTP endpoints, or module names. Adapter instances
and transport identity are supplied separately by the owner-installed
operator. Absent registry means disabled; invalid registry fails closed.
"""
import json, os, stat
from dataclasses import fields
from owner_operations import require, DecisionError
from service_transfer import TransferProfile
from tailnet_policy import Profile as TailnetProfile

FILE='operation-profiles.json'
MAX_BYTES=65536
MAX_PROFILES=128

def _unique(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'registry_invalid')
        result[key]=value
    return result

def read_registry(dir_fd, uid):
    try:
        root=os.fstat(dir_fd)
        require(stat.S_ISDIR(root.st_mode) and root.st_uid==uid and stat.S_IMODE(root.st_mode)==0o700,'registry_directory_invalid')
        try: fd=os.open(FILE,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dir_fd)
        except FileNotFoundError:return ()
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid==uid and info.st_nlink==1
                    and stat.S_IMODE(info.st_mode) in (0o400,0o600)
                    and 0<info.st_size<=MAX_BYTES,'registry_identity_invalid')
            raw=stream.read(MAX_BYTES+1)
            after=os.fstat(stream.fileno())
            require(len(raw)==info.st_size and after.st_size==info.st_size
                    and after.st_mtime_ns==info.st_mtime_ns and after.st_ctime_ns==info.st_ctime_ns,'registry_changed')
        value=json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
        require(type(value) is dict and set(value)=={'version','profiles'}
                and type(value['version']) is int and value['version']==1
                and type(value['profiles']) is list and len(value['profiles'])<=MAX_PROFILES,'registry_invalid')
        registry={}
        for row in value['profiles']:
            require(type(row) is dict and set(row)=={'kind','profile'} and type(row['profile']) is dict,'registry_invalid')
            cls={'secret_transfer':TransferProfile,'tailnet':TailnetProfile}.get(row['kind'])
            require(cls is not None,'registry_invalid')
            obj=row['profile']
            require(set(obj)<=set(f.name for f in fields(cls)),'registry_invalid')
            profile=cls(**obj)
            if cls is TailnetProfile: profile.rule()
            require(profile.name not in registry,'registry_invalid')
            registry[profile.name]=profile
        return tuple(registry.values())
    except Exception:
        raise DecisionError('operator_registry_invalid') from None

def add_profile(dir_fd,uid,profile):
    """Owner-operator only; add a reviewed typed profile, no network change."""
    from dataclasses import asdict
    from owner_operations import canonical
    existing=read_registry(dir_fd,uid)
    require(isinstance(profile,(TransferProfile,TailnetProfile)) and profile.name not in {p.name for p in existing}
            and len(existing)<MAX_PROFILES,'profile_registry_invalid')
    if isinstance(profile,TailnetProfile):profile.rule()
    rows=[{'kind':'tailnet' if isinstance(p,TailnetProfile) else 'secret_transfer','profile':asdict(p)} for p in (*existing,profile)]
    raw=canonical({'version':1,'profiles':rows}).encode()
    require(len(raw)<=MAX_BYTES,'profile_registry_invalid')
    temp='.profiles-'+os.urandom(16).hex()
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=dir_fd)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        # Only the serialized trusted operator writes; verify the base.
        require(read_registry(dir_fd,uid)==existing,'profile_registry_changed')
        os.replace(temp,FILE,src_dir_fd=dir_fd,dst_dir_fd=dir_fd);os.fsync(dir_fd)
        result=read_registry(dir_fd,uid)
        require(result==(*existing,profile),'profile_registry_unconfirmed')
        return result
    finally:
        try:os.unlink(temp,dir_fd=dir_fd)
        except FileNotFoundError:pass
