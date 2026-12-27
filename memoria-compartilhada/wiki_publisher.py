"""Owner/operator-side publication of immutable wiki revisions.

Not an MCP tool. The administrator must review a full proposal and provide
its exact digest. This mechanism never edits or deletes the source or an old
version. Concurrent branches are explicit conflicts, not last-write-wins.
The common publication directory must be protected from agent writes.
"""
import hashlib, os, stat, tempfile, fcntl, time
from wiki import Publication, WikiError, check, resolve, LIMIT, revision

def prefix(target):
    return hashlib.sha256(target.encode()).hexdigest()[:24]+'-'

def _read(fd,name,owner_uid):
    f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    with os.fdopen(f,'rb') as stream:
        s=os.fstat(stream.fileno())
        check(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==owner_uid and not s.st_mode&0o022 and 0<s.st_size<=LIMIT,'publication_identity_invalid')
        raw=stream.read(LIMIT+1)
        a=os.fstat(stream.fileno())
        check(len(raw)==s.st_size and a.st_mtime_ns==s.st_mtime_ns and a.st_ctime_ns==s.st_ctime_ns,'publication_changed')
    return raw.decode('utf-8')

def load(fd,target,owner_uid=None):
    """Read only this canonical page's revision records (not the whole vault)."""
    owner_uid=os.fstat(fd).st_uid if owner_uid is None else owner_uid
    directory=os.fstat(fd)
    check(stat.S_ISDIR(directory.st_mode) and directory.st_uid==owner_uid and not directory.st_mode&0o022,'publication_directory_invalid')
    names=[n for n in os.listdir(fd) if n.startswith(prefix(target))]
    check(len(names)<=256,'too_many_revisions')
    rows=[]
    for name in names:
        check(name.endswith('.md'),'publication_identity_invalid')
        p=Publication.parse(_read(fd,name,owner_uid))
        check(p.target==target and name==prefix(target)+p.digest+'.md','publication_identity_invalid')
        rows.append(p)
    return rows

def publish(fd,proposal,reviewed_digest,read_note,owner_uid):
    # Serializes both owner CLI and automatic publisher in this registry.
    # LiveSync is not a lock participant; forks/base changes remain visible.
    deadline=time.monotonic()+3
    while True:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
        except BlockingIOError:
            check(time.monotonic()<deadline,'publication_busy')
            time.sleep(.025)
    try:
        return _publish_locked(fd,proposal,reviewed_digest,read_note,owner_uid)
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN)

def _publish_locked(fd,proposal,reviewed_digest,read_note,owner_uid):
    """Caller establishes owner authorization outside this function.
    read_note is the trusted vault reader. A narrowly scoped admin writer
    can call this after reviewing the exact proposal, never via agent MCP.
    """
    check(isinstance(proposal,Publication) and proposal.digest==reviewed_digest,'review_changed')
    s=os.fstat(fd)
    check(stat.S_ISDIR(s.st_mode) and s.st_uid==owner_uid and not s.st_mode&0o022 and owner_uid==os.geteuid(),'publisher_directory_invalid')
    # Evidence existence/readability is checked without copying content.
    for path in proposal.evidence:
        evidence=read_note(path); check(bool(evidence.strip()),"empty_evidence"); revision(evidence)
    base=read_note(proposal.target)
    rows=load(fd,proposal.target,owner_uid)
    state=resolve(proposal.target,base,rows)
    check(state['status'] in ('baseline','current') and state['revision']==proposal.parent,'publication_conflict')
    for path in state['evidence']:
        evidence=read_note(path); check(bool(evidence.strip()),"empty_evidence"); revision(evidence)
    next_state=resolve(proposal.target,base,[*rows,proposal])
    check(next_state['status']=='current' and next_state['revision']==proposal.digest,'publication_conflict')
    raw=proposal.encode().encode()
    check(len(raw)<=LIMIT,'invalid_note')
    name=prefix(proposal.target)+proposal.digest+'.md'
    temp='.wiki-'+os.urandom(16).hex()
    f=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o640,dir_fd=fd)
    try:
        with os.fdopen(f,'wb') as stream:
            stream.write(raw);stream.flush();os.fchmod(stream.fileno(),0o640);os.fsync(stream.fileno())
        # Never replaces an already published revision.
        os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
        os.unlink(temp,dir_fd=fd);os.fsync(fd)
        result=resolve(proposal.target,read_note(proposal.target),load(fd,proposal.target))
        return {'status':result['status'],'revision':result['revision'],'published':name}
    finally:
        try:os.unlink(temp,dir_fd=fd)
        except FileNotFoundError:pass
