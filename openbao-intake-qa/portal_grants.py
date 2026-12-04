"""Opt-in, multi-target grants adapter for the private Portal grant store."""
import fcntl, json, os, re, stat, tempfile, time
from pathlib import Path
from credential_lifecycle import Contract
from provision import HEX, NAME, Request, check, kanban_grant

ACTOR=re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
PROJECT=re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*\Z")
REPOSITORY=re.compile(r"mmcromero/[A-Za-z0-9_.-]+\Z")
REPOSITORY_ID=re.compile(r"[A-Za-z0-9_+=-]{1,200}\Z")
ENDPOINT=re.compile(r"/[A-Za-z0-9/_-]{1,100}\Z")
ALLOWED_OPERATIONS={"discover","get_board","get_card","verify","ensure_board","add_issue","create_draft","edit_draft","move","reorder","configure_columns"}
TARGET_KEYS={"contract_id","project_id","actor","repository","repository_id","audience","endpoint","operations","ttl"}

class PortalGrants:
    """Publish isolated hash-only grants for one or more registered contracts.
    The default constructor preserves the original #21 contract byte-for-byte.
    """
    def __init__(self,directory,project_id,probe_denial,*,consumer="n8n",fixture_writes=False,targets=None):
        check(consumer in ("n8n","portal-direct"))
        check(callable(probe_denial) and type(fixture_writes) is bool)
        if targets is None:
            if consumer == "n8n":
                check(project_id == "fixture-21")
            else:
                check(project_id == "poc-kanban-mcp-001")
            check(not fixture_writes or consumer=="portal-direct")
            operations=["discover","get_board","get_card","verify"]
            if fixture_writes: operations += ["ensure_board","add_issue","edit_draft","move","reorder","configure_columns"]
            contract_id="kanban-fixture-21" if consumer=="n8n" else "kanban-direct-21"
            target_values=[{"contract_id":contract_id,"project_id":project_id,"actor":"homologacao-17",
                "repository":"mmcromero/poc-kanban-mcp-001","repository_id":"R_kgDOWD-y9Q",
                "audience":"portal-governanca","endpoint":"/internal/kanban-mcp","operations":operations,"ttl":None}]
            self.legacy_target_id=contract_id
        else:
            check(project_id is None and not fixture_writes)
            check(isinstance(targets,list) and 1<=len(targets)<=16)
            target_values=[self._validate_target(value) for value in targets]
            self.legacy_target_id=None
        self.targets={value["contract_id"]:value for value in target_values}
        check(len(self.targets)==len(target_values))
        scopes=[json.dumps(self._scope(value),sort_keys=True) for value in target_values]
        check(len(set(scopes))==len(scopes))
        self.consumer=consumer;self.fixture_writes=fixture_writes;self.probe_denial=probe_denial;self._contracts={}
        self.directory=Path(directory)
        status=self.directory.lstat()
        check(stat.S_ISDIR(status.st_mode) and status.st_uid==os.getuid() and status.st_mode&0o077==0)
        self.path=self.directory/"kanban-grants.json"

    @staticmethod
    def _validate_target(value):
        check(isinstance(value,dict) and set(value)==TARGET_KEYS)
        check(isinstance(value["contract_id"],str) and NAME.fullmatch(value["contract_id"]))
        check(isinstance(value["project_id"],str) and PROJECT.fullmatch(value["project_id"]))
        check(isinstance(value["actor"],str) and ACTOR.fullmatch(value["actor"]))
        check(isinstance(value["repository"],str) and REPOSITORY.fullmatch(value["repository"]))
        check(isinstance(value["repository_id"],str) and REPOSITORY_ID.fullmatch(value["repository_id"]))
        check(isinstance(value["audience"],str) and NAME.fullmatch(value["audience"]))
        endpoint=value["endpoint"]
        check(isinstance(endpoint,str) and ENDPOINT.fullmatch(endpoint) and "//" not in endpoint and "/.." not in endpoint and "?" not in endpoint)
        operations=value["operations"]
        check(isinstance(operations,list) and operations and len(operations)==len(set(operations))
              and all(isinstance(op,str) and op in ALLOWED_OPERATIONS for op in operations))
        ttl=value["ttl"]
        check(type(ttl) is int and 60<=ttl<=900)
        return {**value,"operations":list(operations)}

    def _scope(self,target=None):
        if target is None:
            check(self.legacy_target_id is not None)
            target=self.targets[self.legacy_target_id]
        return {"actor":target["actor"],"projectId":target["project_id"],"repository":target["repository"],
                "repositoryId":target["repository_id"],"operations":list(target["operations"])}

    def contract(self,delivery,ttl=None,*,target_id=None):
        if target_id is None:
            check(len(self.targets)==1);target_id=next(iter(self.targets))
        check(target_id in self.targets)
        target=self.targets[target_id];target_ttl=target["ttl"]
        if target_ttl is None:
            check(type(ttl) is int and 60<=ttl<=900);target_ttl=ttl
        else:check(ttl is None or ttl==target_ttl)
        request=Request("portal-kanban-mcp",self.consumer,target["audience"],target_ttl)
        scope=self._scope(target)
        binding=(scope["actor"],scope["projectId"],scope["repository"],scope["repositoryId"],target["endpoint"],*scope["operations"])
        contract=Contract(request,self,delivery,target_id,binding)
        previous=self._contracts.get(target_id)
        check(previous is None or previous.binding()==contract.binding())
        self._contracts[target_id]=contract
        return contract

    def _contract_target(self,meta):
        binding=meta.get("contract_hash")
        check(isinstance(binding,str) and HEX.fullmatch(binding))
        matches=[target_id for target_id,contract in self._contracts.items() if contract.binding()==binding]
        check(len(matches)==1)
        return self.targets[matches[0]]

    def _grant(self,meta):
        target=self._contract_target(meta)
        return kanban_grant(meta,self._scope(target),audience=target["audience"])["grants"][0]

    def _read(self):
        try:fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:return []
        with os.fdopen(fd,"rb") as source:
            status=os.fstat(source.fileno())
            check(stat.S_ISREG(status.st_mode) and status.st_mode&0o077==0 and status.st_size<=65536)
            value=json.load(source)
        check(set(value)=={"version","grants"} and value["version"]==1)
        grants=value["grants"]
        check(isinstance(grants,list) and len(grants)<=100)
        keys={"actor","projectId","repository","repositoryId","operations","tokenHash","expiresAt"}
        check(all(isinstance(grant,dict) and set(grant)==keys and HEX.fullmatch(grant["tokenHash"])
            and type(grant["expiresAt"]) is int
            and any(all(grant.get(k)==v for k,v in self._scope(target).items()) for target in self.targets.values())
            for grant in grants))
        check(len({grant["tokenHash"] for grant in grants})==len(grants))
        return grants

    def _update(self,grant,publish):
        fd=os.open(self.directory/".grants.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX)
            grants=self._read()
            matches=[value for value in grants if value["tokenHash"]==grant["tokenHash"]]
            check(not matches or matches==[grant])
            if publish==bool(matches):return
            updated=[*grants,grant] if publish else [value for value in grants if value!=grant]
            check(len(updated)<=100)
            with tempfile.TemporaryDirectory(dir=self.directory) as staging:
                temporary=Path(staging)/"grants"
                with temporary.open("wb") as target:
                    os.fchmod(target.fileno(),0o600)
                    target.write(json.dumps({"version":1,"grants":updated}).encode("ascii"))
                    target.flush();os.fsync(target.fileno())
                os.replace(temporary,self.path)
            directory_fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(directory_fd)
            finally:os.close(directory_fd)
            check(self._read()==updated)
        finally:os.close(fd)

    def read_active(self,target_id=None):
        if target_id is not None:
            check(target_id in self.targets);target=self._scope(self.targets[target_id])
            allowed=lambda grant:all(grant.get(k)==v for k,v in target.items())
        else:allowed=lambda grant:True
        now=int(time.time()*1000)
        return [grant for grant in self._read() if grant["expiresAt"]>now and allowed(grant)]

    def publish(self,meta):self._update(self._grant(meta),True)
    def deny(self,meta):
        self._update(self._grant(meta),False)
        return self.probe_denial(meta) is True
    def deny_legacy(self,meta):
        check(self.legacy_target_id is not None and "contract_hash" not in meta)
        original=kanban_grant(meta,self._scope(self.targets[self.legacy_target_id]))["grants"][0]
        self._update(original,False)
        return self.probe_denial(meta) is True
