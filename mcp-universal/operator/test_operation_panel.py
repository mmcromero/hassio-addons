import tempfile,unittest,re
from pathlib import Path
import httpx
from owner_panel import OwnerGrants,make_panel,SUPERVISOR_IP
from owner_operations import OwnerOperations,DecisionError
from operation_coordinator import Coordinator
from test_owner_operations import PROFILE,Source,Recipient,FIXTURE
from test_tailnet_policy import PROFILE as NET,API,POLICY

UID='a'*32
OTHER='b'*32

def admin(uid=UID):return {'X-Remote-User-Id':uid,'X-Remote-User-Groups':'system-admin'}
def form(r):
    return {k:re.search(r'name="'+k+'" value="([^"]+)"',r.text).group(1) for k in ('decision','revision','csrf')}

class TestPanel(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=OwnerOperations(Path(self.tmp.name));self.g=OwnerGrants(self.tmp.name,lambda *_:False)
        self.source=Source();self.recipient=Recipient();self.api=API();self.permitted={'Muse','Claude','Dot','Antigravity'}
        self.ops=Coordinator(self.store,[PROFILE,NET],allowed=lambda agent,*_:agent in self.permitted,source_adapters={PROFILE.source_peer:self.source},recipient_adapters={PROFILE.recipient_peer:self.recipient},network_api=self.api)
        self.app=make_panel(self.g,operations=self.ops)
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app,client=(SUPERVISOR_IP,1)),base_url='http://test')
    async def asyncTearDown(self):await self.client.aclose();self.store.close();self.tmp.cleanup()
    async def test_owner_approval_no_payload_no_execute_then_agent_executes(self):
        r=self.ops.propose('Muse','secret_transfer',PROFILE.name,'initial')['request_id'];self.assertEqual(self.ops.status('Dot',r),'unknown')
        with self.assertRaises(DecisionError):self.ops.execute('Muse',r)
        self.assertEqual(self.source.calls.count('seal'),0)
        self.assertIn('Operações administrativas',(await self.client.get('/',headers=admin())).text)
        self.assertIn(r,(await self.client.get('/operacoes',headers=admin())).text)
        page=await self.client.get('/operacoes/'+r,headers=admin());self.assertEqual(page.status_code,200);self.assertIn('source_token',page.text);self.assertNotIn(FIXTURE.decode(),page.text)
        data=form(page);self.assertEqual(data['decision'],'approve')
        self.assertEqual((await self.client.post('/operacoes/'+r,headers=admin(OTHER),data=data)).status_code,403)
        self.assertEqual((await self.client.post('/operacoes/'+r,headers=admin(),data={**data,'decision':'decline'})).status_code,403)
        ok=await self.client.post('/operacoes/'+r,headers=admin(),data=data);self.assertIn('Ainda não executada',ok.text)
        self.assertEqual(self.source.calls.count('seal'),0)
        with self.assertRaises(DecisionError):self.ops.execute('Dot',r)
        self.assertEqual(self.ops.execute('Muse',r)['status'],'verified');self.assertEqual(self.recipient.options['source_token'],FIXTURE)
        with self.assertRaises(DecisionError):self.ops.execute('Muse',r)
    async def test_admin_peer_required_and_no_operator_link_when_not_configured(self):
        direct=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app,client=('127.0.0.1',1)),base_url='http://test')
        async with direct:
            self.assertEqual((await direct.get('/operacoes',headers={**admin(),'X-Forwarded-For':SUPERVISOR_IP})).status_code,403)
        self.assertEqual((await self.client.get('/operacoes',headers={'X-Remote-User-Id':UID,'X-Remote-User-Groups':'system-users'})).status_code,403)
        legacy=make_panel(self.g)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=legacy,client=(SUPERVISOR_IP,1)),base_url='http://test') as c:
            self.assertNotIn('Operações administrativas',(await c.get('/',headers=admin())).text)
            self.assertEqual((await c.get('/operacoes',headers=admin())).status_code,404)
    async def test_stale_plan_invalidates_review_and_never_applies(self):
        rid=self.ops.propose('Claude','tailnet_add',NET.name)['request_id'];page=await self.client.get('/operacoes/'+rid,headers=admin());data=form(page)
        self.api.etag='"changed"';result=await self.client.post('/operacoes/'+rid,headers=admin(),data=data)
        self.assertIn('Decisão não aplicada',result.text);self.assertEqual(self.ops.status('Claude',rid),'pending');self.assertNotIn('cas',self.api.calls)
        self.assertEqual(self.api.raw,POLICY)
    async def test_mode_revocation_and_decline(self):
        r=self.ops.propose('Muse','secret_transfer',PROFILE.name,'initial')['request_id'];page=await self.client.get('/operacoes/'+r,headers=admin());data=form(page)
        await self.client.post('/operacoes/'+r,headers=admin(),data=data);self.permitted.remove('Muse')
        with self.assertRaises(DecisionError):self.ops.execute('Muse',r)
        self.assertEqual(self.source.calls.count('seal'),0)
        p=await self.client.get('/operacoes/'+r,headers=admin());d=form(p);self.assertEqual(d['decision'],'revoke')
        await self.client.post('/operacoes/'+r,headers=admin(),data=d);self.assertEqual(self.ops.status('Muse',r),'revoked')
    async def test_standing_scope_owner_once_then_reuse_and_revoke(self):
        rid=self.ops.propose('Muse','secret_transfer',PROFILE.name,'rotate')['request_id']
        page=await self.client.get('/operacoes/'+rid,headers=admin())
        forms=re.findall(r'<form.*?</form>',page.text)
        def data_for(form_html):
            return dict(re.findall(r'name="([^"]+)" value="([^"]+)"',form_html))
        data=next(data_for(f) for f in forms if 'value="enable_scope"' in f)
        self.assertEqual((await self.client.post('/operacoes/'+rid,headers=admin(OTHER),data=data)).status_code,403)
        ok=await self.client.post('/operacoes/'+rid,headers=admin(),data=data)
        self.assertIn('Perfil autorizado',ok.text)
        self.assertEqual(self.ops.execute('Muse',rid)['status'],'verified')
        new=self.ops.propose('Muse','secret_transfer',PROFILE.name,'rotate')
        self.assertEqual(new['status'],'approved')
        other=self.ops.propose('Claude','secret_transfer',PROFILE.name,'rotate')
        self.assertEqual(other['status'],'pending')
        other_mode=self.ops.propose('Muse','secret_transfer',PROFILE.name,'initial')
        self.assertEqual(other_mode['status'],'pending')
        listing=await self.client.get('/operacoes',headers=admin())
        f=next(x for x in re.findall(r'<form.*?</form>',listing.text) if 'value="disable_scope"' in x)
        action=re.search(r'action="([^"]+)"',f).group(1)
        disabled=await self.client.post('/'+action,headers=admin(),data=data_for(f))
        self.assertEqual(disabled.status_code,200)
        self.assertEqual(self.ops.status('Muse',new['request_id']),'revoked')
        with self.assertRaises(DecisionError):self.ops.execute('Muse',new['request_id'])
        self.assertEqual(self.source.calls.count('seal'),1)
    async def test_credential_form_owner_only_never_echo_secret(self):
        events=[]
        self.ops.credential_status=lambda:{'status':'configured'}
        self.ops.credential_configure=lambda owner,payload:events.append((owner,payload)) or {'status':'configured','read_verified':True}
        url='/operacoes/credencial-tailscale'
        page=await self.client.get(url,headers=admin())
        self.assertIn('type="password"',page.text)
        csrf=re.search(r'name="csrf" value="([^"]+)"',page.text).group(1)
        data={'csrf':csrf,'tailnet':'example.test','client_id':'fixture-client','client_secret':'synthetic-fixture-test-only'}
        self.assertEqual((await self.client.post(url,headers=admin(OTHER),data=data)).status_code,403)
        self.assertEqual(events,[])
        ok=await self.client.post(url,headers=admin(),data=data)
        self.assertIn('leitura real confirmada',ok.text)
        self.assertNotIn(data['client_secret'],ok.text)
        self.assertEqual(events[0][1]['client_secret'],data['client_secret'])
    async def test_profile_form_owner_only_no_network_apply(self):
        events=[]
        self.ops.profile_list=lambda:[]
        self.ops.profile_configure=lambda owner,payload:events.append((owner,payload)) or {'status':'configured'}
        url='/operacoes/perfis-rede'
        page=await self.client.get(url,headers=admin())
        token=re.search(r'name="csrf" value="([^"]+)"',page.text).group(1)
        data={'csrf':token,'name':'fixture','source':'100.64.0.1','destination':'100.64.0.2','port':'10001','allow_network':'yes','capability':'','parameters_json':''}
        self.assertEqual((await self.client.post(url,headers=admin(OTHER),data=data)).status_code,403)
        ok=await self.client.post(url,headers=admin(),data=data)
        self.assertIn('Nenhuma regra de rede foi alterada',ok.text)
        self.assertEqual(events[0][1]['port'],10001)
        self.assertEqual(self.api.calls,[])
if __name__=='__main__':unittest.main()
