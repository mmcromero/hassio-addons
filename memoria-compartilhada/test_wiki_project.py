import concurrent.futures, hashlib, json, multiprocessing, os, socket, tempfile, time, unittest
from pathlib import Path
from starlette.testclient import TestClient
from server import Vault, make_app
from wiki import Publication, revision
from wiki_ipc import serve, send, receive, handle
from unittest.mock import patch
from wiki_operator import apply

TARGET='20-Projetos/Projeto - Exemplo.md'
COMMON='30-Conhecimento/Regra Geral.md'
BASE='# Base\n'
DAY='2026-12-25'
AGENTS=('SynthA','SynthB')

def helper(path,root,uid,gid,peer):
    serve(path,Vault(root),frozenset(AGENTS),owner=uid,group=gid,peer_uid=peer)

def pair_helper(b,root,uid,gid,peer):
    with b:handle(b,Vault(root),frozenset(AGENTS),owner=uid,group=gid,peer_uid=peer)

class PrivateTransportTest(unittest.TestCase):
    def test_project_listener_cannot_be_public_and_legacy_not_extended(self):
        from server import transport_settings
        env={"MEMORIA_ALLOWED_HOSTS":"old.example","MEMORIA_PUBLISHER_SOCKET":"/run/test/socket"}
        self.assertEqual(transport_settings(env),("127.0.0.1",8789,["old.example"],None))
        self.assertEqual(transport_settings({**env,"MEMORIA_PROJECT_PRIVATE":"1","MEMORIA_HOST":"0.0.0.0","MEMORIA_PORT":"9999"}),
                         ("127.0.0.1",18789,["127.0.0.1:18789"],"/run/test/socket"))
        with self.assertRaises(ValueError):transport_settings({**env,"MEMORIA_PORT":"18789"})

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'vault'
        self.root.mkdir()
        self.uid=os.geteuid();self.gid=os.getegid()
        self.kw={'owner':self.uid,'group':self.gid}
        for path,text in [(TARGET,BASE),(COMMON,'owner rule'),('10-Decisões/Decision.md','Owner'),*[(f'40-Agentes/{a}/Checkpoint.md','evidence '+a) for a in AGENTS]]:
            p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
        self.sockdir=Path(self.tmp.name)/'runtime';self.sockdir.mkdir(mode=0o750);self.sockdir.chmod(0o750)
        self.sock=self.sockdir/'pub.sock'
        self.peer=self.uid
        # Linux sandbox may prohibit creating a bound Unix listener, but a
        # socketpair is real kernel IPC with SO_PEERCRED. Normal Docker builds
        # exercise the filesystem listener and its permissions unconditionally.
        try:
            probe=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);probe.close()
            self.listener=True
        except PermissionError:
            if os.environ.get("WIKI_REQUIRE_BOUND_SOCKET")=="1":raise
            self.listener=False
        if self.listener:self.start_helper(self.uid)
        else:
            self.patcher=patch('wiki_ipc.connect',side_effect=self.connect_pair)
            self.patcher.start();self.addCleanup(self.patcher.stop)
    def connect_pair(self,_):
        a,b=socket.socketpair()
        # Independent process, not a fake socket or in-process transport.
        # SO_PEERCRED on an inherited pair is its creator UID.
        proc=multiprocessing.get_context('spawn').Process(target=pair_helper,args=(b,self.root,self.uid,self.gid,self.peer))
        proc.start();b.close()
        self.addCleanup(proc.join,3)
        return a
    def start_helper(self,peer):
        self.proc=multiprocessing.Process(target=helper,args=(self.sock,self.root,self.uid,self.gid,peer))
        self.proc.start()
        self.addCleanup(self.stop_helper,self.proc)
        for _ in range(100):
            if self.sock.exists() and self.sock.stat().st_mode&0o777==0o660:break
            time.sleep(.01)
        self.assertTrue(self.proc.is_alive());self.assertTrue(self.sock.exists())
    def stop_helper(self,proc):
        proc.terminate();proc.join(3)
        self.sock.unlink(missing_ok=True)
    def proposal(self,a,name='proposal.md',target=TARGET,parent=None,body='next',evidence=None,when=DAY):
        ev=(f'40-Agentes/{a}/Checkpoint.md',) if evidence is None else evidence
        p=Publication(target,parent if parent is not None else revision((self.root/target).read_text()),tuple(ev),when,body)
        (self.root/f'40-Agentes/{a}'/name).write_text(p.encode())
        return p
    def rpc(self,agent,tool,args):
        ids={a:hashlib.sha256(a.encode()).hexdigest() for a in AGENTS}
        with TestClient(make_app(self.root,ids,['testserver'],publisher_uid=self.uid,publisher_socket=self.sock)) as c:
            r=c.post('/mcp',headers={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+agent},
                     json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':tool,'arguments':args}})
            self.assertEqual(r.status_code,200,r.text)
            return r.json()['result']
    def pub(self,a,p,name='proposal.md'):
        return self.rpc(a,'publicar_revisao_projeto',{'filename':name,'reviewed_digest':p.digest})
    def ok(self,r):self.assertFalse(r.get('isError'),r)
    def deny(self,r):self.assertTrue(r.get('isError'),r)
    def test_two_identities_real_mcp_ipc_and_rollback_append(self):
        p=self.proposal('SynthA')
        preview=self.rpc('SynthA','previsualizar_revisao_projeto',{'filename':'proposal.md'})
        self.ok(preview);self.assertIn(p.digest,json.dumps(preview))
        self.ok(self.pub('SynthA',p))
        q=self.proposal('SynthB',parent=p.digest,body='second')
        self.ok(self.pub('SynthB',q))
        result=self.rpc('SynthA','ler_nota',{'path':TARGET})
        self.ok(result);self.assertIn('second',json.dumps(result))
        # Roll back by append, not deletion or modification of old records.
        r=self.proposal('SynthB','rollback.md',parent=q.digest,body=p.body)
        self.ok(self.pub('SynthB',r,'rollback.md'))
        reg=self.root/'30-Conhecimento/Wiki Publicada'
        self.assertEqual(reg.stat().st_mode&0o7777,0o2750)
        self.assertEqual(len(list(reg.glob('*.md'))),3)
        for x in reg.iterdir():
            self.assertEqual(x.stat().st_uid,self.uid)
            self.assertEqual(x.stat().st_mode&0o777,0o640)
        self.assertEqual((self.root/TARGET).read_text(),BASE)
    def test_target_ownership_digest_and_evidence_negative(self):
        p=self.proposal('SynthA')
        self.deny(self.pub('SynthB',p))
        self.deny(self.pub('SynthA',p,'../SynthA/proposal.md'))
        own=self.root/'40-Agentes/SynthA/Checkpoint.md'
        own.chmod(0)
        self.deny(self.pub('SynthA',p))
        own.chmod(0o644)
        (self.root/'40-Agentes/SynthA/link.md').symlink_to('proposal.md')
        self.deny(self.pub('SynthA',p,'link.md'))
        self.deny(self.rpc('SynthA','publicar_revisao_projeto',{'filename':'proposal.md','reviewed_digest':'0'*64}))
        self.deny(self.rpc('SynthB','publicar_revisao_projeto',{'filename':'proposal.md','reviewed_digest':p.digest,'agent':'SynthA'}))
        for name,target,ev in [('common.md',COMMON,None),('foreign.md',TARGET,('40-Agentes/SynthB/Checkpoint.md',)),('self.md',TARGET,('40-Agentes/SynthA/self.md',))]:
            q=self.proposal('SynthA',name,target,evidence=ev)
            self.deny(self.pub('SynthA',q,name))
        # Original owner CLI remains valid for governance pages.
        q=self.proposal('SynthA','owner.md',COMMON)
        result=apply(Vault(self.root),'40-Agentes/SynthA/owner.md',q.digest,**self.kw)
        self.assertEqual(result['status'],'current')
        self.assertEqual((self.root/COMMON).read_text(),'owner rule')
    def test_conflict_changes_and_old_date_no_append(self):
        p=self.proposal('SynthA');q=self.proposal('SynthB')
        self.ok(self.pub('SynthA',p));self.deny(self.pub('SynthB',q))
        q=self.proposal('SynthB',parent=p.digest,when='2026-12-24')
        self.deny(self.pub('SynthB',q))
        q=self.proposal('SynthB',parent=p.digest)
        (self.root/'40-Agentes/SynthB/Checkpoint.md').write_text(' ')
        self.deny(self.pub('SynthB',q))
        self.assertEqual(len(list((self.root/'30-Conhecimento/Wiki Publicada').glob('*.md'))),1)
    def test_wire_rejects_arbitrary_command_agent_and_wrong_peer(self):
        for r in ({'command':'id'}, {'agent':'unknown','filename':'p.md','digest':None}, {'agent':'SynthA','filename':'../../etc/passwd','digest':None}):
            from wiki_ipc import connect
            with connect(self.sock) as s:
                send(s,r);self.assertEqual(receive(s),{'error':'project_revision_denied'})
        if self.listener:
            self.stop_helper(self.proc)
            self.start_helper(self.uid+1)
        else:self.peer=self.uid+1
        p=self.proposal('SynthA')
        self.deny(self.pub('SynthA',p))
        self.assertFalse((self.root/'30-Conhecimento/Wiki Publicada').exists())
    def test_concurrent_real_owner_and_helper_one_successor(self):
        p=self.proposal('SynthA');q=self.proposal('SynthB')
        def owner():
            try:apply(Vault(self.root),'40-Agentes/SynthB/proposal.md',q.digest,**self.kw);return True
            except ValueError:return False
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            a=pool.submit(self.pub,'SynthA',p);b=pool.submit(owner)
            self.assertEqual(int(not a.result().get('isError'))+int(b.result()),1)
        self.assertEqual(len(list((self.root/'30-Conhecimento/Wiki Publicada').glob('*.md'))),1)


@unittest.skipUnless(os.geteuid()==0 and os.environ.get("WIKI_REQUIRE_BOUND_SOCKET")=="1","requires root Docker build and real Unix listener")
class ProductionPermissionFixture(unittest.TestCase):
    def test_distinct_uid_and_filesystem_boundary(self):
        import subprocess, sys
        with tempfile.TemporaryDirectory() as td:
            top=Path(td);top.chmod(0o755)
            root=top/'vault';root.mkdir(mode=0o755)
            pub=Publication(TARGET,revision(BASE),('40-Agentes/SynthA/Checkpoint.md',),DAY,'new')
            for p,body in [(TARGET,BASE),('40-Agentes/SynthA/Checkpoint.md','evidence'),('40-Agentes/SynthA/proposal.md',pub.encode())]:
                q=root/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(body);q.chmod(0o644)
            (root/'30-Conhecimento').mkdir(mode=0o755)
            runtime=top/'runtime';runtime.mkdir();os.chown(runtime,0,10001);runtime.chmod(0o750)
            sock=runtime/'sock'
            proc=multiprocessing.Process(target=helper,args=(sock,root,0,10001,10001));proc.start()
            try:
                for _ in range(100):
                    if sock.exists() and sock.stat().st_mode&0o777==0o660:break
                    time.sleep(.01)
                self.assertTrue(proc.is_alive())
                code="""import os,sys
from pathlib import Path
from wiki_ipc import project_request
path,digest,registry=sys.argv[1:]
assert os.geteuid()==10001 and os.getegid()==10001
r=project_request(path,'SynthA','proposal.md',digest)
assert r['status']=='current'
try: (Path(registry)/'not-allowed.md').write_text('bad')
except PermissionError: print('PUBLICATION_UID_AND_PERMISSION_PASS')
else: raise AssertionError('direct registry write allowed')
"""
                child=subprocess.run(['setpriv','--reuid=10001','--regid=10001','--clear-groups','--no-new-privs',sys.executable,'-c',code,str(sock),pub.digest,str(root/'30-Conhecimento/Wiki Publicada')],capture_output=True,text=True,timeout=15)
                self.assertEqual(child.returncode,0,child.stderr);self.assertIn('PUBLICATION_UID_AND_PERMISSION_PASS',child.stdout)
                self.assertEqual((root/TARGET).read_text(),BASE)
                self.assertEqual(len(list((root/'30-Conhecimento/Wiki Publicada').glob('*.md'))),1)
            finally:proc.terminate();proc.join(3)

if __name__=='__main__':unittest.main()
