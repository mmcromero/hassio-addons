"""Actual Universal MCP entry point with independent upstream test bearer tokens."""
import copy, hashlib, tempfile, unittest
from pathlib import Path
from contextlib import AsyncExitStack
from unittest.mock import patch
from starlette.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
import httpx, gateway
from manual_access import ManualPolicy, DEFAULTS, READ, WRITE
from gateway import Broker, make_app, MEMORY_LEGACY, MEMORY_PROJECT

class ProjectPolicy(unittest.IsolatedAsyncioTestCase):
    async def test_modes_and_real_mcp_calls(self):
        names=('Dot','Muse','Claude')
        real_client=httpx.AsyncClient
        calls=[]; destinations=[]; private_outage=[False]
        with tempfile.TemporaryDirectory() as td:
            ids={}
            native={}
            for name in names:
                key='test-upstream-'+name+'x'*43
                native[key]=name
                p=Path(td)/name;p.write_text(key)
                ids[name]={'sha256':hashlib.sha256(('gw-'+name+'z'*43).encode()).hexdigest(),
                    'routes':{'memoria':{'url':'https://memoria.invalid/mcp','header':'Authorization','credential_file':str(p),'tools':sorted(MEMORY_LEGACY)}}}
            # An explicit narrower credential route must not be expanded.
            ids['Claude']['routes']['memoria']['tools']=['ler_nota','criar_nota']
            config={'allowed_hosts':['testserver'],'identities':ids}
            options=copy.deepcopy(DEFAULTS);options['dot']['memoria']=WRITE;options['muse']['memoria']=WRITE;options['claude']['memoria']=WRITE
            policy=ManualPolicy(options)
            b=Broker(config,manual_policy=policy)
            server=FastMCP('memoria',stateless_http=True,json_response=True,
                transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,allowed_hosts=['memoria.invalid','127.0.0.1:18789'],allowed_origins=[]))
            from contextvars import ContextVar
            upstream_identity=ContextVar('identity')
            @server.tool()
            def publicar_revisao_projeto(filename:str,reviewed_digest:str)->dict:
                calls.append((upstream_identity.get(),filename,reviewed_digest))
                return {'status':'fixture'}
            @server.tool()
            def previsualizar_revisao_projeto(filename:str)->dict:
                return {'digest':'a'*64}
            @server.tool()
            def consultar_revisao_projeto(path:str)->dict:
                return {"target":path,"revision":"b"*64,"status":"baseline"}
            @server.tool()
            def ler_nota(path:str)->str:return 'base'
            app=server.streamable_http_app()
            async def upstream(scope,receive,send):
                if scope['type']!='http':return await app(scope,receive,send)
                destinations.append(dict(scope['headers']).get(b'host',b'').decode())
                if private_outage[0] and destinations[-1]=='127.0.0.1:18789':
                    return await JSONResponse({'error':'offline'},status_code=503)(scope,receive,send)
                bearer=dict(scope['headers']).get(b'authorization',b'').decode()
                if not bearer.startswith('Bearer ') or bearer[7:] not in native:
                    return await JSONResponse({'error':'unauthorized'},status_code=401)(scope,receive,send)
                t=upstream_identity.set(native[bearer[7:]])
                try:return await app(scope,receive,send)
                finally:upstream_identity.reset(t)
            universal=make_app(config,broker=b)
            async with AsyncExitStack() as stack:
                for a in (app,universal.app):await stack.enter_async_context(a.router.lifespan_context(a))
                c=await stack.enter_async_context(real_client(transport=httpx.ASGITransport(app=universal),base_url='http://testserver'))
                async def rpc(name,tool,args):
                    r=await c.post('/mcp',headers={'Authorization':'Bearer gw-'+name+'z'*43,'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'},
                        json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':tool,'arguments':args}})
                    self.assertEqual(r.status_code,200,r.text);return r.json()['result']
                def client_factory(**kw):return real_client(transport=httpx.ASGITransport(app=upstream),**kw)
                with patch.object(gateway.httpx,'AsyncClient',side_effect=client_factory):
                    for name in ('Dot','Muse'):
                        found=await rpc(name,'localizar_ferramentas',{'query':'memoria @names'})
                        self.assertIn('memoria.publicar_revisao_projeto',str(found))
                        result=await rpc(name,'executar_ferramenta',{'name':'memoria.publicar_revisao_projeto','arguments':{'filename':'p.md','reviewed_digest':'a'*64}})
                        self.assertFalse(result.get('isError'),result)
                    self.assertEqual([x[0] for x in calls],['Dot','Muse'])
                    self.assertTrue(destinations and all(x=='127.0.0.1:18789' for x in destinations),destinations)
                    result=await rpc('Dot','executar_ferramenta',{'name':'memoria.publicar_revisao_projeto','arguments':{'filename':'p.md','reviewed_digest':'a'*64,'agent':'Muse'}})
                    self.assertTrue(result.get('isError'))
                    result=await rpc('Dot','memoria_ler_nota',{'path':'note.md'})
                    self.assertFalse(result.get('isError'));self.assertEqual(destinations[-1],'memoria.invalid')
                    result=await rpc('Claude','executar_ferramenta',{'name':'memoria.publicar_revisao_projeto','arguments':{'filename':'p.md','reviewed_digest':'a'*64}})
                    self.assertTrue(result.get('isError'))
                    options['muse']['memoria']=READ;b.manual_policy=ManualPolicy(options)
                    found=await rpc('Muse','localizar_ferramentas',{'query':'memoria @names'})
                    self.assertNotIn('publicar_revisao_projeto',str(found))
                    self.assertIn('consultar_revisao_projeto',str(found))
                    for name in ('Dot','Muse'):
                        result=await rpc(name,'executar_ferramenta',{'name':'memoria.consultar_revisao_projeto','arguments':{'path':'20-Projetos/Projeto - Real.md'}})
                        self.assertFalse(result.get('isError'),result)
                        self.assertIn('b'*64,str(result));self.assertEqual(destinations[-1],'memoria.invalid')
                    narrow=await rpc('Claude','executar_ferramenta',{'name':'memoria.consultar_revisao_projeto','arguments':{'path':'20-Projetos/Projeto - Real.md'}})
                    self.assertTrue(narrow.get('isError'),narrow)
                    for tool in MEMORY_PROJECT:
                        result=await rpc('Muse','executar_ferramenta',{'name':'memoria.'+tool,'arguments':{'filename':'p.md','reviewed_digest':'a'*64}})
                        self.assertTrue(result.get('isError'),result)
                    self.assertEqual(len(calls),2)
                    private_outage[0]=True;destinations.clear()
                    failed=await rpc('Dot','executar_ferramenta',{'name':'memoria.publicar_revisao_projeto','arguments':{'filename':'p.md','reviewed_digest':'a'*64}})
                    self.assertTrue(failed.get('isError'));self.assertTrue(destinations)
                    self.assertTrue(all(x=='127.0.0.1:18789' for x in destinations))
                    self.assertEqual(len(calls),2)
                    read_meta=await rpc('Muse','executar_ferramenta',{'name':'memoria.consultar_revisao_projeto','arguments':{'path':'20-Projetos/Projeto - Real.md'}})
                    self.assertFalse(read_meta.get('isError'),read_meta)
                    self.assertEqual(destinations[-1],'memoria.invalid')
                    old=await rpc('Dot','memoria_ler_nota',{'path':'note.md'})
                    self.assertFalse(old.get('isError'));self.assertEqual(destinations[-1],'memoria.invalid')

if __name__=='__main__':unittest.main()
