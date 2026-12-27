"""Narrow project publication policy. Common rules remain owner-only."""
import re, os, stat
from wiki import HASH, WikiError, check, revision
from wiki_operator import reviewed, preview, apply

PROJECT=re.compile(r'20-Projetos/Projeto - [^/\\\x00-\x1f]+\.md\Z')

class ProjectVault:
    """Root helper cannot inspect files denied to the existing reader UID.
    Verify permission bits and stable descriptor metadata; no ACL escalation.
    The regular authenticated MCP access path retains its original policy.
    """
    def __init__(self,vault,uid,gid):
        self.vault=vault;self.uid=uid;self.gid=gid
    def _allowed(self,st,bit):
        mode=st.st_mode
        if st.st_uid==self.uid:return bool(mode & (bit<<6))
        if st.st_gid==self.gid:return bool(mode & (bit<<3))
        return bool(mode & bit)
    def directory(self,components):
        from server import FLAGS
        fd=os.open(self.vault.root,FLAGS)
        try:
            for part in (*components,None):
                st=os.fstat(fd)
                check(self._allowed(st,1) and 'system.posix_acl_access' not in os.listxattr(fd),'reader_permission_required')
                if part is None:return fd
                new=os.open(part,FLAGS,dir_fd=fd)
                os.close(fd);fd=new
        except BaseException:
            os.close(fd);raise
    def read(self,path):
        from server import parts,MAX_NOTE
        p=parts(path)
        d=self.directory(p[:-1])
        try:
            f=os.open(p[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d)
            with os.fdopen(f,'rb') as stream:
                before=os.fstat(stream.fileno())
                check(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
                      self._allowed(before,4) and 0<before.st_size<=MAX_NOTE,'reader_permission_required')
                # Nontrivial ACL could deny permission despite mode bits.
                try:check('system.posix_acl_access' not in os.listxattr(stream.fileno()),'reader_acl_unverified')
                except OSError:raise WikiError('reader_acl_unverified') from None
                raw=stream.read(MAX_NOTE+1);after=os.fstat(stream.fileno())
                check(len(raw)==before.st_size and before.st_mtime_ns==after.st_mtime_ns and
                      before.st_ctime_ns==after.st_ctime_ns,'note_changed')
                return raw.decode('utf-8')
        finally:os.close(d)

def proposal_path(agent,filename):
    from server import parts
    check(type(agent) is str and type(filename) is str,'invalid_proposal_path')
    path=f'40-Agentes/{agent}/{filename}'
    p=parts(path)
    check(len(p)==3 and p[1]==agent and p[2]==filename
          and filename.casefold()!='agents.md','invalid_proposal_path')
    return path

def operate(vault,agent,filename,digest=None,*,owner=0,group=10001):
    path=proposal_path(agent,filename)
    p=reviewed(vault,path)
    check(PROJECT.fullmatch(p.target) is not None,'project_target_required')
    # At least one distinct existing checkpoint from the authenticated author.
    own=f'40-Agentes/{agent}/'
    check(any(e.startswith(own) and e!=path and e.count('/')==2
              and e.rsplit('/',1)[1].casefold()!='agents.md' for e in p.evidence),
          'own_evidence_required')
    for evidence in p.evidence:
        body=vault.read(evidence)
        check(bool(body.strip()),'empty_evidence');revision(body)
    # Every operation requires a valid predecessor and readable existing base.
    if digest is None:
        result=preview(vault,path,owner=owner,group=group)
        check(result['digest']==p.digest,'review_changed')
        return result
    check(type(digest) is str and HASH.fullmatch(digest) and p.digest==digest,'review_changed')
    # Apply rereads the same exact proposal and rechecks predecessor under lock.
    return apply(vault,path,digest,owner=owner,group=group)
