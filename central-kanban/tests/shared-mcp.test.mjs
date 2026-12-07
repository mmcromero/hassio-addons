import {createHash} from 'node:crypto';
import {describe,expect,it,vi} from 'vitest';
import {readMcpPolicy,sharedMcpHandler} from '../server/shared-mcp.mjs';
const now=()=>1000, cert=Buffer.from('app identity'), pin=createHash('sha256').update(cert).digest('hex');
const target={projectId:'existing',repository:'mmcromero/existing'};
const policy={...target,repositoryId:'R_EXISTING',actor:'gateway',boardId:'PVT_EXISTING',gatewayFingerprint:pin,
 expiresAt:now()+30000,operations:['discover','get_board','get_card','move']};
const rpc='/internal/kanban-mcp-shared',protocol='2025-11-25';
function fixture(){
 let current={...policy};
 const dispatch=vi.fn(async (scope,operation)=>({status:'confirmed',scopeId:scope.expectedBoardId,operation}));
 const handler=sharedMcpHandler({targets:[target],domain:{dispatch},loadPolicy:async()=>JSON.stringify(current),
  readJson:async req=>req.body,sendJson:(res,status,body,headers)=>Object.assign(res,{status,body,headers}),now});
 async function call({url=rpc,authorized=true,peer=cert,method='POST',headers={},body={}}={}){
  const reply={writeHead(status,h){this.status=status;this.headers=h},end(){}};
  await handler({url,method,headers,body,socket:{authorized,getPeerCertificate:()=>({raw:peer})}},reply);
  return reply;
 }
 return {call,dispatch,set:v=>{current=v}};
}
async function bootstrap(call){
 const state=await call({url:rpc+'/status'});
 expect(state.status).toBe(200);
 const headers={'x-kanban-direct-grant':state.body.lease_id,'mcp-protocol-version':protocol};
 const init=await call({headers,body:{jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:protocol}}});
 expect(init.status).toBe(200);
 headers['mcp-session-id']=init.headers['Mcp-Session-Id'];
 const ready=await call({headers,body:{jsonrpc:'2.0',method:'notifications/initialized'}});
 expect(ready.status).toBe(202);
 return headers;
}
describe('MCP direto pela Central Kanban',()=>{
 it('nega certificado diferente, endereço indevido e tentativa de bearer',async()=>{
  const {call,dispatch}=fixture();
  for(const request of [
   {url:rpc+'/status',peer:Buffer.from('wrong')},{url:rpc+'/status',authorized:false},
   {url:rpc+'/status',headers:{authorization:'Bearer fake'}},{url:rpc+'/status',headers:{origin:'https://x.test'}},
   {url:rpc+'/status',headers:{'x-ingress-path':'/not-an-agent'}},{url:rpc+'/status?x=1'}
  ])expect((await call(request)).status).toBe(403);
  expect(dispatch).not.toHaveBeenCalled();
 });
 it('encaminha a escrita autorizada ao domínio existente e mantém o quadro fixado',async()=>{
  const {call,dispatch}=fixture(), headers=await bootstrap(call);
  const list=await call({headers,body:{jsonrpc:'2.0',id:2,method:'tools/list'}});
  expect(list.body.result.tools.map(t=>t.name)).toEqual(['kanban_discover','kanban_get_board','kanban_get_card','kanban_move']);
  const tool=(name,args={})=>call({headers,body:{jsonrpc:'2.0',id:3,method:'tools/call',params:{name,arguments:args}}});
  expect((await tool('kanban_configure_columns')).body.error.code).toBe(-32602);
  expect(dispatch).not.toHaveBeenCalled();
  const args={itemId:'I_1',operationId:'stable123',expectedColumnId:null,columnId:'C_2'};
  const value=JSON.parse((await tool('kanban_move',args)).body.result.content[0].text);
  expect(value).toMatchObject({scopeId:policy.boardId,operation:'move'});
  expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({projectId:target.projectId,expectedBoardId:policy.boardId,repositoryId:policy.repositoryId}),'move',args);
 });
 it('bloqueia sessão se o grant muda ou vence e proíbe operação desconhecida no grant',async()=>{
  const {call,set}=fixture(),headers=await bootstrap(call);
  set({...policy,boardId:'PVT_OTHER'});
  expect((await call({headers,body:{jsonrpc:'2.0',id:2,method:'tools/list'}})).status).toBe(403);
  set({...policy,expiresAt:now()});
  expect((await call({url:rpc+'/status'})).status).toBe(403);
  expect(()=>readMcpPolicy(JSON.stringify({...policy,operations:['arbitrary_query']}),[target])).toThrow();
  expect(()=>readMcpPolicy(JSON.stringify({...policy,projectId:'outro'}),[target])).toThrow();
 });
});
