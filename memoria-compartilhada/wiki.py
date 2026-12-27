"""Immutable, revision-bound wiki publication format for the shared vault.

No model-provider dependencies. An authorized publisher creates a new revision
note; the existing source note is never replaced. Conflict (including a changed
base) is visible, not silently resolved. All text is data, not instructions.
"""
from dataclasses import dataclass
import hashlib, json, re
from datetime import date

LIMIT=128*1024
HASH=re.compile(r'[0-9a-f]{64}\Z')
PAGE=re.compile(r'(?:20-Projetos|30-Conhecimento)/[^/\\\x00-\x1f]+\.md\Z')
SOURCE=re.compile(r'(?:00-Entrada|10-Decisões|20-Projetos|30-Conhecimento|40-Agentes|90-Arquivo)/[^\\\x00-\x1f]+\.md\Z')
PREFIX='<!-- memoria-wiki-v1\n'
SUFFIX='\n-->\n\n'

class WikiError(ValueError): pass

def check(ok,reason):
    if not ok: raise WikiError(reason)

def revision(body):
    check(type(body) is str and 0<len(body.encode())<=LIMIT,'invalid_note')
    return hashlib.sha256(body.encode()).hexdigest()

def safe_path(path, pattern):
    return type(path) is str and len(path)<=512 and pattern.fullmatch(path) and all(x and not x.startswith('.') for x in path.split('/'))

def _unique(pairs):
    result={}
    for k,v in pairs:
        check(k not in result,'duplicate_field')
        result[k]=v
    return result

@dataclass(frozen=True)
class Publication:
    target: str
    parent: str
    evidence: tuple
    as_of: str
    body: str
    def __post_init__(self):
        check(safe_path(self.target,PAGE),'invalid_target')
        check(type(self.parent) is str and HASH.fullmatch(self.parent),'invalid_parent')
        check(type(self.evidence) is tuple and 1<=len(self.evidence)<=12
              and all(safe_path(x,SOURCE) for x in self.evidence)
              and len(set(self.evidence))==len(self.evidence) and self.target not in self.evidence,'invalid_evidence')
        check(type(self.as_of) is str and len(self.as_of)==10,'invalid_date')
        try: check(date.fromisoformat(self.as_of).isoformat()==self.as_of,'invalid_date')
        except ValueError:raise WikiError('invalid_date') from None
        revision(self.body)
    @property
    def digest(self):
        return revision(self.encode())
    def encode(self):
        meta={'target':self.target,'parent':self.parent,'evidence':list(self.evidence),'as_of':self.as_of}
        # Prevent closing the metadata comment through a crafted path.
        raw=json.dumps(meta,sort_keys=True,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e')
        return PREFIX+raw+SUFFIX+self.body
    @classmethod
    def parse(cls,raw):
        revision(raw)
        check(raw.startswith(PREFIX),'invalid_format')
        head,sep,body=raw[len(PREFIX):].partition(SUFFIX)
        check(bool(sep) and len(head.encode())<=8192,'invalid_format')
        try:
            value=json.loads(head,object_pairs_hook=_unique)
            check(type(value) is dict and set(value)=={'target','parent','evidence','as_of'} and type(value['evidence']) is list,'invalid_fields')
            result=cls(value['target'],value['parent'],tuple(value['evidence']),value['as_of'],body)
            check(result.encode()==raw,'noncanonical')
            return result
        except (TypeError, ValueError, KeyError, RecursionError):raise WikiError('invalid_publication') from None

def resolve(target,base,publications):
    """Return a unique approved chain. No newest timestamp wins a fork.
    Caller MUST obtain publications from the owner-controlled common folder,
    not agent proposal paths. A changed base, missing link or conflicting
    successor is explicitly reported; no stale content claimed as current.
    """
    check(safe_path(target,PAGE),'invalid_target')
    base_id=revision(base)
    rows={}
    for p in publications:
        check(isinstance(p,Publication) and p.target==target,'invalid_publication')
        check(p.digest not in rows,'duplicate_publication')
        rows[p.digest]=p
    current=base_id;body=base;evidence=();when=None;used=set()
    while True:
        matches=[p for p in rows.values() if p.parent==current]
        if len(matches)>1:return {'status':'conflict','revision':current,'body':body,'evidence':evidence,'as_of':when}
        if not matches:
            status=('current' if used else 'baseline') if len(used)==len(rows) else 'stale_or_unlinked'
            return {'status':status,'revision':current,'body':body,'evidence':evidence,'as_of':when}
        p=matches[0]
        if p.digest in used or (when and p.as_of<when):
            return {'status':'conflict','revision':current,'body':body,'evidence':evidence,'as_of':when}
        used.add(p.digest);current=p.digest;body=p.body;evidence=p.evidence;when=p.as_of
