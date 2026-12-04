"""Independent synthetic consumers; real SQLite, lifecycle, local protected delivery."""
import json
import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from credential_admin import CredentialAdmin
from credential_journal import CredentialJournal
from credential_lifecycle import Contract, Lifecycle
from direct_maintenance import DirectMaintenance
from private_lease_delivery import PrivateLeaseDelivery
from provision import Request, digest
from universal_consumer import UniversalCredentialAdmin, UniversalMaintenance, CredentialAdminRouter


class FixtureKV:
    """Synthetic KV with per-lease readers and CAS semantics; not OpenBao."""
    def __init__(self):
        self.data = {}
        self.issued = 0
        self.destroyed = []
    def put(self, path, identity, payload):
        if '/metadata/' in path:
            assert identity == 'issuer'
        elif '/data/' in path:
            assert identity == 'issuer' and payload['options'] == {'cas':0} and path not in self.data
            self.data[path] = dict(payload['data'])
            self.issued += 1
        else:
            assert identity == 'revoker' and payload == {'versions':[1]}
            self.data.pop(path.replace('/destroy/','/data/'),None)
            self.destroyed.append(path.rsplit('/',1)[-1])
    def request(self, path, identity):
        assert identity == 'reader:'+path.rsplit('/',1)[-1]
        return {'data':{'data':dict(self.data[path])}}


class Destination:
    def __init__(self):
        self.grants={}
        self.deny_ok=True
    def publish(self, meta):
        assert 'token' not in meta
        self.grants[meta['lease_id']]=dict(meta)
    def deny(self, meta):
        self.grants.pop(meta['lease_id'],None)
        return self.deny_ok
    def read(self):
        return list(self.grants.values())


class UniversalConsumerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.journal=CredentialJournal(self.root)
        self.vault=FixtureKV()
        self.life=Lifecycle(self.vault,'issuer','revoker',lambda m:'reader:'+m['lease_id'],lambda m:True,self.journal)
        self.contracts={};self.dest={};self.dirs={};self.gates={};self.confirm_ok=True
        self.owner='a'*64;self.maint={'board-fixture':'b'*64,'sample-reader-v1':'c'*64};self.reader={'board-fixture':'d'*64,'sample-reader-v1':'e'*64}
        profiles=[
            ('board-fixture',Request('service-board-fixture','board-reader','audience-board-fixture',300),('cards:read','cards:move')),
            ('sample-reader-v1',Request('sample-service','sample-reader','sample-service',300),('records:read',))
        ]
        for cid, req, scope in profiles:
            d=Destination();self.dest[cid]=d;directory=self.root/cid;directory.mkdir(mode=0o700);self.dirs[cid]=directory
            binding=Contract(req,None,None,cid,scope).binding()
            self.contracts[cid]=Contract(req,d,PrivateLeaseDelivery(directory,binding),cid,scope)
            self.gates[cid]=True
        self.make_admin()
    def make_admin(self):
        roles={self.owner:{cid:'owner' for cid in self.contracts}}
        roles.update({fp:{cid:'maintenance'} for cid,fp in self.maint.items()})
        roles.update({fp:{cid:'destination'} for cid,fp in self.reader.items()})
        self.admin=UniversalCredentialAdmin(self.life,self.contracts,roles,self.confirm,
             projects={cid:'project-'+cid for cid in self.contracts},grant_readers={cid:d.read for cid,d in self.dest.items()},
             gates={cid:lambda cid=cid:self.gates[cid] for cid in self.contracts},
             cleanup_unpublished={cid:c.delivery.cleanup_unpublished for cid,c in self.contracts.items()},restorable=self.contracts)
    def confirm(self,c,m,r):
        p=self.dirs[c.contract_id]/(m['lease_id']+'.json')
        return self.confirm_ok and p.exists() and digest(json.loads(p.read_text())['token'])==m['token_hash'] and any(g['lease_id']==m['lease_id'] for g in self.grants(c.contract_id))
    def ac(self,cid,op,fp=None,**kw):
        return self.admin.execute(fp or self.owner,{'operation':op,'contract':cid,**kw})
    def grants(self,cid):return self.admin.read_grants(self.reader[cid],{})['grants']
    def activate(self,cid,op='1'*32):
        self.ac(cid,'register_consumer',project='project-'+cid)
        self.ac(cid,'authorize_consumer')
        return self.ac(cid,'issue',operation_id=op)
    def scheduler(self,cid,op='1'*32,now=None):
        args={} if now is None else {'now':now}
        return UniversalMaintenance(self.admin,self.maint[cid],self.contracts[cid],self.root,op,**args)
    def file(self,cid,lid):return self.dirs[cid]/(lid+'.json')
    def test_sample_reader_v1_binding_is_stable(self):
        c=self.contracts['sample-reader-v1']
        self.assertEqual((c.request.service,c.request.consumer,c.request.audience,c.request.ttl),
                         ('sample-service','sample-reader','sample-service',300))
        self.assertEqual(c.scope,('records:read',))
        self.assertEqual(c.binding(),'e2140c0adc1ea8c2aaa959c8d063e97f00e1f1cf1b27a62c9135628001109ca5')

    def test_contracts_roles_and_enrollment(self):
        entries=self.admin.execute(self.owner,{'operation':'contracts'})['contracts']
        self.assertEqual({x['id'] for x in entries},set(self.contracts));self.assertEqual(entries[1]['scope'],['records:read'])
        cid='sample-reader-v1';fp=self.maint[cid]
        with self.assertRaises(ValueError):self.ac(cid,'issue',operation_id='1'*32)
        with self.assertRaises(ValueError):self.ac(cid,'register_consumer',project='wrong')
        with self.assertRaises(ValueError):self.ac(cid,'register_consumer',fp=fp,project='project-'+cid)
        self.ac(cid,'register_consumer',project='project-'+cid)
        self.assertEqual(self.grants(cid),[])
        with self.assertRaises(ValueError):self.ac(cid,'issue',operation_id='1'*32)
        self.gates[cid]=False
        with self.assertRaises(ValueError):self.ac(cid,'authorize_consumer')
        self.gates[cid]=True;self.ac(cid,'authorize_consumer')
        with self.assertRaises(ValueError):self.ac(cid,'issue',fp=fp,operation_id='1'*32)
        with self.assertRaises(ValueError):self.admin.execute(self.reader[cid],{'operation':'contracts'})
        self.assertEqual(self.vault.issued,0)
    def test_two_consumers_and_idempotent_issue_no_secret(self):
        a=self.activate('board-fixture');b=self.activate('sample-reader-v1')
        self.assertNotEqual(a['lease_id'],b['lease_id']);self.assertEqual(self.vault.issued,2)
        self.assertEqual(self.ac('sample-reader-v1','issue',operation_id='1'*32),b)
        with self.assertRaises(ValueError):self.ac('sample-reader-v1','issue',operation_id='2'*32)
        self.assertEqual(self.grants('board-fixture')[0]['scope'],['cards:read','cards:move'])
        self.assertEqual(self.grants('sample-reader-v1')[0]['scope'],['records:read'])
        with self.assertRaises(ValueError):self.ac('sample-reader-v1','status',lease_id=a['lease_id'])
        with self.assertRaises(ValueError):self.ac('board-fixture','status',fp=self.maint['sample-reader-v1'],lease_id=a['lease_id'])
        with self.assertRaises(ValueError):self.admin.read_grants(self.maint['sample-reader-v1'],{})
        for cid,r in [('board-fixture',a),('sample-reader-v1',b)]:
            val=json.loads(self.file(cid,r['lease_id']).read_text());self.assertEqual(self.file(cid,r['lease_id']).stat().st_mode&0o777,0o600)
            safe=self.ac(cid,'leases');self.assertEqual(safe['leases'][0]['lease_id'],r['lease_id'])
            self.assertNotIn(val['token'],json.dumps(safe));self.assertNotIn(val['meta']['token_hash'],json.dumps(safe))
            self.assertNotIn(val['token'].encode(),self.journal.path.read_bytes())
    def test_recovery_renewal_rotation_and_suspend_isolated(self):
        a=self.activate('board-fixture');b=self.activate('sample-reader-v1');cid='sample-reader-v1'
        ma=self.scheduler('board-fixture');m=self.scheduler(cid)
        self.assertEqual(ma.tick(),'ACTIVE');self.assertEqual(m.tick(),'ACTIVE')
        self.assertNotEqual(ma.path,m.path)
        self.file(cid,b['lease_id']).unlink();self.assertEqual(m.tick(),'ACTIVE')
        self.assertTrue(self.file(cid,b['lease_id']).exists());self.assertEqual(self.vault.issued,2)
        self.life.journal=CredentialJournal(self.root);self.make_admin()
        m=self.scheduler(cid,now=lambda:b['expires_at']-10000)
        self.assertEqual(m.tick(),'RENEWED');new=m._read()['lease_id']
        self.assertNotEqual(new,b['lease_id']);self.assertEqual(self.ac(cid,'status',lease_id=b['lease_id'])['phase'],'destroyed')
        self.assertFalse(self.file(cid,b['lease_id']).exists());self.assertTrue(self.file(cid,new).exists())
        self.assertEqual(self.grants(cid)[0]['lease_id'],new);self.assertEqual(self.grants('board-fixture')[0]['lease_id'],a['lease_id'])
        with self.assertRaises(ValueError):self.ac(cid,'revoke',lease_id=new)
        self.ac(cid,'suspend_consumer');self.assertEqual(self.grants(cid),[]);self.assertEqual(m.tick(),'INACTIVE')
        with self.assertRaises(ValueError):self.ac(cid,'authorize_consumer')
        self.ac(cid,'revoke',lease_id=new);self.ac(cid,'authorize_consumer')
        self.assertEqual(m.tick(),'STOPPED_REVOKED');self.assertEqual(self.vault.issued,3);self.assertEqual(len(self.grants('board-fixture')),1)
        with self.assertRaises(ValueError):self.ac(cid,'renew',lease_id=new,operation_id='7'*32)
    def test_no_renewal_without_seed_and_gate(self):
        cid='sample-reader-v1';self.assertEqual(self.scheduler(cid).tick(),'INACTIVE')
        self.ac(cid,'register_consumer',project='project-'+cid);self.ac(cid,'authorize_consumer')
        with self.assertRaises(ValueError):self.scheduler(cid).tick()
        self.assertEqual(self.vault.issued,0)
        b=self.ac(cid,'issue',operation_id='1'*32);self.gates[cid]=False
        self.assertEqual(self.grants(cid),[])
        with self.assertRaises(ValueError):self.scheduler(cid,now=lambda:b['expires_at']-1).tick()
        self.assertEqual(self.vault.issued,1)
    def test_lost_rotation_response_retries_same_operation(self):
        cid='sample-reader-v1';b=self.activate(cid);m=self.scheduler(cid,now=lambda:b['expires_at']-10000)
        run=self.admin.execute
        def uncertain(fp,request):
            value=run(fp,request)
            if request['operation']=='renew':raise TimeoutError('synthetic lost response')
            return value
        self.admin.execute=uncertain
        with self.assertRaises(TimeoutError):m.tick()
        self.assertEqual(self.vault.issued,2)
        self.make_admin();m=self.scheduler(cid,now=lambda:b['expires_at']-10000)
        self.assertEqual(m.tick(),'RENEWED');self.assertEqual(self.vault.issued,2)
    def test_replacement_not_proven_and_retry(self):
        cid='sample-reader-v1';b=self.activate(cid);self.confirm_ok=False
        m=self.scheduler(cid,now=lambda:b['expires_at']-10000)
        with self.assertRaises(ValueError):m.tick()
        self.assertEqual(self.vault.issued,2);self.assertTrue(self.file(cid,b['lease_id']).exists())
        self.confirm_ok=True;self.assertEqual(m.tick(),'RENEWED');self.assertEqual(self.vault.issued,2)
    def test_revocation_failure_no_destroy_and_no_reauth(self):
        cid='sample-reader-v1';b=self.activate(cid);self.ac(cid,'suspend_consumer');self.dest[cid].deny_ok=False
        with self.assertRaises(ValueError):self.ac(cid,'revoke',lease_id=b['lease_id'])
        self.assertEqual(self.vault.destroyed,[]);self.assertTrue(self.file(cid,b['lease_id']).exists());self.assertEqual(self.grants(cid),[])
        with self.assertRaises(ValueError):self.ac(cid,'authorize_consumer')
        self.dest[cid].deny_ok=True;self.ac(cid,'revoke',lease_id=b['lease_id']);self.assertEqual(self.vault.destroyed,[b['lease_id']])
    def test_corrupt_grant_reader_and_expiration_fail_closed(self):
        cid='sample-reader-v1';a=self.activate('board-fixture');b=self.activate(cid)
        self.dest[cid].grants[a['lease_id']]=self.dest['board-fixture'].grants[a['lease_id']]
        with self.assertRaises(ValueError):self.grants(cid)
        del self.dest[cid].grants[a['lease_id']]
        with patch('universal_consumer.time.time',return_value=b['expires_at']/1000+1):self.assertEqual(self.grants(cid),[])
    def test_protected_file_and_wrong_ownership(self):
        cid='sample-reader-v1';b=self.activate(cid);p=self.file(cid,b['lease_id']);value=json.loads(p.read_text());adapter=self.contracts[cid].delivery
        self.assertEqual(adapter.provision(value['meta'],value['token']),{'credential_id':b['lease_id']})
        p.chmod(0o644)
        with self.assertRaises(ValueError):adapter.provision(value['meta'],value['token'])
        p.chmod(0o600);p.unlink();outside=self.root/'outside';outside.write_text('untouched');p.symlink_to(outside)
        with self.assertRaises(OSError):adapter.provision(value['meta'],value['token'])
        with self.assertRaises(OSError):adapter.revoke(value['meta'],{'credential_id':b['lease_id']},True)
        self.assertEqual(outside.read_text(),'untouched')
        with self.assertRaises(ValueError):adapter.revoke(value['meta'],{'credential_id':b['lease_id']},False)
    def test_staged_file_crash_recovery_and_cleanup(self):
        cid='sample-reader-v1';b=self.activate(cid);lid=b['lease_id'];p=self.file(cid,lid);value=json.loads(p.read_text());adapter=self.contracts[cid].delivery
        staged=p.parent/('.pending-'+lid);p.rename(staged)
        self.assertEqual(adapter.provision(value['meta'],value['token']),{'credential_id':lid});self.assertTrue(p.exists());self.assertFalse(staged.exists())
        staged.write_text(json.dumps(value));staged.chmod(0o600)
        self.ac(cid,'suspend_consumer');self.ac(cid,'revoke',lease_id=lid)
        self.assertFalse(p.exists());self.assertFalse(staged.exists());self.assertEqual(self.vault.destroyed,[lid])
    def test_malformed_staged_file_does_not_fake_revocation(self):
        cid='sample-reader-v1';b=self.activate(cid);lid=b['lease_id'];p=self.file(cid,lid);staged=p.parent/('.pending-'+lid)
        staged.write_text('{');staged.chmod(0o600)
        self.ac(cid,'suspend_consumer')
        with self.assertRaises(ValueError):self.ac(cid,'revoke',lease_id=lid)
        self.assertEqual(self.journal.read(lid)[1],'destination_denied');self.assertTrue(p.exists());self.assertTrue(staged.exists());self.assertEqual(self.vault.destroyed,[])
    def test_concurrent_maintenance_and_state_file_legacy(self):
        cid='sample-reader-v1';b=self.activate(cid);m=self.scheduler(cid,now=lambda:b['expires_at']-1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes=list(pool.map(lambda _:self.scheduler(cid,now=lambda:b['expires_at']-1).tick(),range(4)))
        self.assertIn('RENEWED',outcomes);self.assertTrue(set(outcomes)<={'RENEWED','ACTIVE','BUSY'});self.assertEqual(self.vault.issued,2)
        with self.assertRaises(ValueError):DirectMaintenance(self.admin,self.maint[cid],self.contracts[cid],self.root,'1'*32)
        with self.assertRaises(ValueError):UniversalMaintenance(self.admin,self.owner,self.contracts[cid],self.root,'1'*32)
    def test_cursor_and_status_metadata(self):
        cid='sample-reader-v1';other=self.activate('board-fixture');b=self.activate(cid)
        self.scheduler(cid,now=lambda:b['expires_at']-1).tick()
        page=self.journal.contract_leases(self.contracts[cid].binding(),limit=1)
        self.assertIsNotNone(page['next_before']);second=self.journal.contract_leases(self.contracts[cid].binding(),limit=1,before=page['next_before'])
        self.assertNotEqual(page['leases'][0]['lease_id'],second['leases'][0]['lease_id']);self.assertIsNone(second['next_before'])
        with self.assertRaises(ValueError):self.ac(cid,'leases',before=other['lease_id'])
    def test_interrupted_delivery_can_be_revoked_while_suspended(self):
        cid='sample-reader-v1';c=self.contracts[cid];self.ac(cid,'register_consumer',project='project-'+cid);self.ac(cid,'authorize_consumer')
        deliver=c.delivery.provision
        def lost(meta,token):
            deliver(meta,token)
            raise TimeoutError('synthetic delivery response lost')
        c.delivery.provision=lost
        with self.assertRaises(TimeoutError):self.ac(cid,'issue',operation_id='1'*32)
        lid=self.journal.issuance(c.binding(),'1'*32)
        self.assertEqual(self.journal.read(lid)[1],'delivery_pending');self.assertTrue(self.file(cid,lid).exists());self.assertEqual(self.grants(cid),[])
        self.ac(cid,'suspend_consumer');self.dest[cid].deny_ok=False
        with self.assertRaises(ValueError):self.ac(cid,'revoke',lease_id=lid)
        self.assertEqual(self.journal.read(lid)[1],'unpublished_revocation_pending');self.assertTrue(self.file(cid,lid).exists());self.assertEqual(self.vault.destroyed,[])
        self.dest[cid].deny_ok=True;self.ac(cid,'revoke',lease_id=lid)
        self.assertEqual(self.journal.read(lid)[1],'unpublished_destroyed');self.assertFalse(self.file(cid,lid).exists());self.assertEqual(self.vault.destroyed,[lid]);self.assertEqual(self.grants(cid),[])
        self.ac(cid,'authorize_consumer');self.assertEqual(self.vault.issued,1)
        c.delivery.provision=deliver
        new=self.ac(cid,'issue',operation_id='2'*32);self.assertNotEqual(new['lease_id'],lid)
    def test_ambiguous_vault_write_reconciles_without_publishing(self):
        cid='sample-reader-v1';c=self.contracts[cid];self.ac(cid,'register_consumer',project='project-'+cid);self.ac(cid,'authorize_consumer')
        put=self.vault.put
        def lost(path,identity,payload):
            put(path,identity,payload)
            if '/data/' in path:raise TimeoutError('synthetic vault write response lost')
        self.vault.put=lost
        with self.assertRaises(TimeoutError):self.ac(cid,'issue',operation_id='1'*32)
        self.vault.put=put;lid=self.journal.issuance(c.binding(),'1'*32)
        self.assertEqual(self.journal.read(lid)[1],'issuing');self.ac(cid,'suspend_consumer');self.ac(cid,'revoke',lease_id=lid)
        self.assertEqual(self.journal.read(lid)[1],'unpublished_destroyed');self.assertEqual(self.grants(cid),[]);self.assertEqual(self.vault.issued,1)
    def test_router_preserves_legacy_protocol_and_rejects_identity_collision(self):
        legacy_contract=Contract(Request('legacy','portal-direct','legacy',300),None,None,'legacy',('legacy:read',))
        legacy=CredentialAdmin(self.life,{'legacy':legacy_contract},{'f'*64:{'legacy'}},lambda *_:True,grant_readers={'legacy':lambda:[]})
        router=CredentialAdminRouter(legacy,self.admin)
        self.assertEqual(router.execute('f'*64,{'operation':'contracts'}),legacy.execute('f'*64,{'operation':'contracts'}))
        self.assertEqual(router.execute(self.owner,{'operation':'contracts'}),self.admin.execute(self.owner,{'operation':'contracts'}))
        with self.assertRaises(ValueError):router.execute('f'*64,{'operation':'status','contract':'sample-reader-v1','lease_id':'1'*32})
        with self.assertRaises(ValueError):router.read_grants(self.owner,{})
        with self.assertRaises(ValueError):CredentialAdminRouter(legacy,legacy)

    def test_real_mtls_admin_roles(self):
        import hashlib, socket, ssl, subprocess, threading
        from http.server import ThreadingHTTPServer
        from credential_admin import create_server
        root=self.root/'tls';root.mkdir(mode=0o700)
        def openssl(*args):
            subprocess.run(['openssl',*args],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
        openssl('req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout','ca.key','-out','ca.pem','-days','1','-subj','/CN=Fixture CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign','-addext','subjectKeyIdentifier=hash')
        def cert(name,server=False):
            openssl('req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',name+'.key','-out',name+'.csr','-subj','/CN='+name)
            (root/'ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n'+('subjectAltName=DNS:localhost\nextendedKeyUsage=serverAuth\n' if server else 'extendedKeyUsage=clientAuth\n'))
            openssl('x509','-req','-in',name+'.csr','-CA','ca.pem','-CAkey','ca.key','-CAcreateserial','-out',name+'.pem','-days','1','-extfile','ext')
            return hashlib.sha256(ssl.PEM_cert_to_DER_cert((root/(name+'.pem')).read_text())).hexdigest()
        cert('server',True);self.owner=cert('owner');self.maint['sample-reader-v1']=cert('maint');self.reader['sample-reader-v1']=cert('reader');cert('unknown')
        self.make_admin();cid='sample-reader-v1';lease=self.activate(cid)
        context=ssl.create_default_context(ssl.Purpose.CLIENT_AUTH);context.verify_mode=ssl.CERT_REQUIRED
        context.load_verify_locations(root/'ca.pem');context.load_cert_chain(root/'server.pem',root/'server.key')
        socket_path=str(root/'admin.sock')
        old_family=ThreadingHTTPServer.address_family
        ThreadingHTTPServer.address_family=socket.AF_UNIX
        try:
            server=create_server(socket_path,context,CredentialAdminRouter(self.admin))
        finally:
            ThreadingHTTPServer.address_family=old_family
        server.address_family=socket.AF_UNIX
        server.handle_error=lambda request,client_address:None
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            def call(name,route,body):
                ctx=ssl.create_default_context(cafile=str(root/'ca.pem'))
                if name:ctx.load_cert_chain(root/(name+'.pem'),root/(name+'.key'))
                raw=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);raw.settimeout(4)
                raw.connect(socket_path);conn=None
                try:
                    conn=ctx.wrap_socket(raw,server_hostname='localhost')
                    payload=json.dumps(body,separators=(',',':')).encode('ascii')
                    request=(f"POST {route} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: {len(payload)}\r\nConnection: close\r\n\r\n").encode('ascii')
                    conn.sendall(request+payload)
                    data=b''
                    while b'\r\n\r\n' not in data:
                        chunk=conn.recv(4096)
                        if not chunk:raise OSError('ADMIN_RESPONSE_TRUNCATED')
                        data+=chunk
                    headers,response=data.split(b'\r\n\r\n',1)
                    header_lines=headers.split(b'\r\n')
                    length=int(next(line.split(b':',1)[1].strip() for line in header_lines if line.lower().startswith(b'content-length:')))
                    while len(response)<length:
                        chunk=conn.recv(4096)
                        if not chunk:raise OSError('ADMIN_RESPONSE_TRUNCATED')
                        response+=chunk
                    status=int(header_lines[0].split()[1])
                    return status,json.loads(response[:length])
                finally:
                    (conn or raw).close()
            self.assertEqual(call('owner','/v1/credentials',{'operation':'contracts'})[0],200)
            self.assertEqual(call('maint','/v1/credentials',{'operation':'status','contract':cid,'lease_id':lease['lease_id']})[0],200)
            self.assertEqual(call('maint','/v1/credentials',{'operation':'issue','contract':cid,'operation_id':'9'*32})[0],409)
            self.assertEqual(call('reader','/v1/credential-grants',{})[1]['grants'][0]['scope'],['records:read'])
            self.assertEqual(call('reader','/v1/credentials',{'operation':'contracts'})[0],409)
            self.assertEqual(call('owner','/v1/credential-grants',{})[0],409)
            self.assertEqual(call('unknown','/v1/credentials',{'operation':'contracts'})[0],403)
            with self.assertRaises((ssl.SSLError,OSError)):call(None,'/v1/credential-grants',{})
        finally:
            server.shutdown();server.server_close();worker.join(5)

    def test_legacy_admin_still_works(self):
        cid='board-fixture';c=self.contracts[cid]
        legacy=CredentialAdmin(self.life,{cid:c},{self.owner:{cid}},self.confirm,projects={cid:'project-'+cid},grant_readers={cid:self.dest[cid].read})
        self.assertEqual(legacy.execute(self.owner,{'operation':'contracts'})['contracts'][0]['id'],cid)
        self.assertEqual(legacy.read_grants(self.owner,{}),{'version':1,'grants':[]})

if __name__=='__main__':unittest.main(verbosity=2)
