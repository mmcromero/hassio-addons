"""Owner-side offline workflow; never an MCP tool or a network service.

Review the exact proposal, publish a new immutable note, inspect only the
requested project. A human-readable index is generated on demand, not on
every agent tool call. Production invocation is inside the existing add-on.
"""
import argparse
import json
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from server import Vault
from wiki import Publication, WikiError, PAGE, safe_path, resolve, check, revision
from wiki_publisher import load,prefix,publish

REGISTRY=("30-Conhecimento","Wiki Publicada")

@contextmanager
def registry(vault, *, create=False, owner=0, group=10001):
    # Directory is managed only by the owner.  Setgid preserves the MCP
    # reader's group for newly created 0640 immutable revision files.
    parent=vault.directory(REGISTRY[:-1])
    fd=None
    try:
        s=os.fstat(parent)
        check(s.st_uid==owner and not s.st_mode&0o022,'parent_identity_invalid')
        if create:
            try:
                os.mkdir(REGISTRY[-1],0o750,dir_fd=parent)
            except FileExistsError:
                pass
            else:
                child=os.open(REGISTRY[-1],os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
                try:
                    os.fchown(child,owner,group)
                    os.fchmod(child,0o2750)
                    os.fsync(child)
                    os.fsync(parent)
                finally:os.close(child)
        fd=os.open(REGISTRY[-1],os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
        s=os.fstat(fd)
        check(s.st_uid==owner and s.st_gid==group and stat.S_IMODE(s.st_mode)==0o2750,
              'registry_identity_invalid')
        yield fd
    finally:
        if fd is not None:os.close(fd)
        os.close(parent)

def reviewed(vault, proposal_path):
    # Only notes proposed from individual agent folders can enter workflow.
    p=proposal_path.split('/')
    check(len(p)==3 and p[0]=='40-Agentes','invalid_proposal_path')
    return Publication.parse(vault.read(proposal_path))

def inspect(vault, target, *, owner=0,group=10001):
    check(safe_path(target,PAGE),'invalid_target')
    base=vault.read(target)
    try:
        with registry(vault,owner=owner,group=group) as fd:
            state=resolve(target,base,load(fd,target,owner))
    except FileNotFoundError:
        state=resolve(target,base,[])
    missing=[]
    for path in state['evidence']:
        try:revision(vault.read(path))
        except (OSError,UnicodeError,ValueError):missing.append(path)
    result={k:state[k] for k in ('status','revision','as_of','evidence')}
    result['target']=target
    result['missing_evidence']=missing
    if state['as_of']:
        result['publication']='30-Conhecimento/Wiki Publicada/'+prefix(target)+state['revision']+'.md'
    return result

def preview(vault,proposal_path, *, owner=0,group=10001):
    p=reviewed(vault,proposal_path)
    current=inspect(vault,p.target,owner=owner,group=group)
    for evidence in p.evidence:revision(vault.read(evidence))
    check(current['status'] in ('baseline','current') and not current['missing_evidence']
          and current['revision']==p.parent,'publication_conflict')
    return {'proposal':proposal_path,'digest':p.digest,'target':p.target,
            'parent':p.parent,'as_of':p.as_of,'evidence':p.evidence}

def apply(vault,proposal_path,digest, *, owner=0,group=10001):
    check(os.geteuid()==owner,'operator_required')
    p=reviewed(vault,proposal_path)
    check(p.digest==digest,'review_changed')
    with registry(vault,create=True,owner=owner,group=group) as fd:
        result=publish(fd,p,digest,vault.read,owner)
        # Verify exact reader group and mode without reading any unrelated file.
        s=os.stat(result['published'],dir_fd=fd,follow_symlinks=False)
        check(s.st_gid==group and stat.S_IMODE(s.st_mode)==0o640,'reader_group_invalid')
        return result

def index(vault,targets, *, owner=0,group=10001):
    # Explicit list of pages, never all notes nor any unrelated content.
    lines=['# Índice das páginas revisadas','',
           'Fotografia gerada sob demanda: consulte a página pelo MCP para conferir a revisão atual. Fonte original preservada.','']
    check(type(targets) in (list,tuple) and 0<len(targets)<=100 and len(set(targets))==len(targets),'invalid_index_targets')
    for target in targets:
        row=inspect(vault,target,owner=owner,group=group)
        ref=row.get('publication',target)
        status=row['status'] if not row['missing_evidence'] else 'evidência ausente'
        lines.append('- [['+target[:-3]+']] — '+status+
                     ('; [['+ref[:-3]+']]' if ref!=target else ''))
    return '\n'.join(lines)+'\n'

def save_index(vault,targets, *, owner=0,group=10001):
    """Create an immutable, human-navigable snapshot of selected pages.

    This file is not authoritative for resolution; a delayed sync is never
    interpreted as a current index. Same content returns the same snapshot.
    Neither source notes nor old snapshots are overwritten.
    """
    check(os.geteuid()==owner,'operator_required')
    raw=index(vault,targets,owner=owner,group=group)
    digest=revision(raw)
    name='Indice Wiki - '+digest+'.md'
    data=raw.encode()
    with registry(vault,create=True,owner=owner,group=group) as fd:
        def confirmed():
            from wiki_publisher import _read
            existing=_read(fd,name,owner)
            check(existing==raw,'index_identity_invalid')
            s=os.stat(name,dir_fd=fd,follow_symlinks=False)
            check(s.st_gid==group and stat.S_IMODE(s.st_mode)==0o640,'reader_group_invalid')
        try:confirmed()
        except FileNotFoundError:
            temp='.wiki-index-'+os.urandom(16).hex()
            out=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o640,dir_fd=fd)
            try:
                with os.fdopen(out,'wb') as f:
                    f.write(data);f.flush();os.fchmod(f.fileno(),0o640);os.fsync(f.fileno())
                # No replacement, even when a competing snapshot appears.
                try:os.link(temp,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
                except FileExistsError:pass
                os.unlink(temp,dir_fd=fd);os.fsync(fd);confirmed()
            finally:
                try:os.unlink(temp,dir_fd=fd)
                except FileNotFoundError:pass
    return {'status':'snapshot','path':'/'.join((*REGISTRY,name)),'digest':digest,'targets':len(targets)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='cmd',required=True)
    for command in ('preview','publish'):
        p=sub.add_parser(command);p.add_argument('proposal')
        if command=='publish':p.add_argument('reviewed_digest')
    lint=sub.add_parser('lint');lint.add_argument('targets',nargs='+')
    show=sub.add_parser('index');show.add_argument('targets',nargs='+')
    save=sub.add_parser('index-save');save.add_argument('targets',nargs='+')
    args=parser.parse_args()
    check(os.geteuid()==0,'operator_required')
    vault=Vault(Path('/config/bridge/vault'))
    if args.cmd=='preview': print(json.dumps(preview(vault,args.proposal),ensure_ascii=False))
    elif args.cmd=='publish': print(json.dumps(apply(vault,args.proposal,args.reviewed_digest),ensure_ascii=False))
    elif args.cmd=='lint':
        rows=[inspect(vault,x) for x in args.targets]
        print(json.dumps(rows,ensure_ascii=False))
        if any(x['status'] not in ('baseline','current') or x['missing_evidence'] for x in rows):raise SystemExit(1)
    elif args.cmd=='index-save':print(json.dumps(save_index(vault,args.targets),ensure_ascii=False))
    else:print(index(vault,args.targets),end='')

if __name__=='__main__':main()
