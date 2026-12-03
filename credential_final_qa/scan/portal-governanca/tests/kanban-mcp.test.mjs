import {it,expect} from 'vitest';
import {createHash} from 'node:crypto';
import {mkdtemp,readFile,rm,writeFile,chmod} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createKanbanMcpHandler,readKanbanGrants,parseKanbanGrants} from '../server/kanban-mcp.mjs';
import {createAgentJournal} from '../server/kanban-agent.mjs';
it('authenticates grants, isolates sessions, and checks revocation per request',async()=>{
 let now=1000,calls=0;
 const a='a'.repeat(64),b='b'.repeat(64),hash=x=>createHash('sha256').update(x).digest('hex');
 const base={projectId:'demo',repository:'mmcromero/demo',repositoryId:'REPO',expiresAt:2000};
 let grants=[{...base,actor:'writer',tokenHash:hash(a),operations:['get_board','move']},{...base,actor:'reader',tokenHash:hash(b),operations:['get_board']}];
 const handler=createKanbanMcpHandler({now:()=>now,loadGrants:async()=>grants,readJson:async req=>req.body,sendJson:(res,status,body,headers)=>Object.assign(res,{status,body,headers}),domain:{dispatch:async(scope,op,args)=>{calls++;return {status:'confirmed',actor:scope.actor,op};}}});
 let id=0;
 async function send(token,method,params={},sid,extra={},notification=false){
  const res={writeHead(status,headers){Object.assign(this,{status,headers});},end(){}};
  const req={method:'POST',headers:{...(token?{authorization:'Bearer '+token}:{}),...(sid?{'mcp-session-id':sid,'mcp-protocol-version':'2025-11-25'}:{}),...extra},body:{jsonrpc:'2.0',...(notification?{}:{id:++id}),method,params}};
  await handler(req,res);return res;
 }
 const init={protocolVersion:'2025-11-25'};
 expect((await send(null,'initialize',init)).status).toBe(401);
 expect((await send('c'.repeat(64),'initialize',init)).status).toBe(401);
 expect((await send(a,'initialize',init,undefined,{origin:'https://invalid.example'})).status).toBe(403);
 const w=(await send(a,'initialize',init)).headers['Mcp-Session-Id'];
 const r=(await send(b,'initialize',init)).headers['Mcp-Session-Id'];
 expect(w).not.toBe(r);
 expect((await send(a,'tools/list',{},w)).status).toBe(400);
 expect((await send(a,'notifications/initialized',{},w,{},true)).status).toBe(202);
 expect((await send(b,'notifications/initialized',{},r,{},true)).status).toBe(202);
 expect((await send(b,'tools/list',{},w)).status).toBe(403);
 expect((await send(b,'tools/list',{},r)).body.result.tools.map(t=>t.name)).toEqual(['kanban_get_board']);
 expect((await send(b,'tools/call',{name:'kanban_move',arguments:{}},r)).body.error.code).toBe(-32602);
 expect((await send(a,'tools/call',{name:'kanban_graphql',arguments:{}},w)).body.error.code).toBe(-32602);
 expect(calls).toBe(0);
 expect((await send(a,'tools/call',{name:'kanban_get_board',arguments:{}},w)).body.result.isError).toBe(false);
 expect(calls).toBe(1);
 grants=grants.filter(g=>g.actor!=='writer');
 expect((await send(a,'tools/list',{},w)).status).toBe(401);
 now=2001;expect((await send(b,'tools/list',{},r)).status).toBe(401);
});
it('persists intent and rejects concurrent journals; validates grant file permissions',async()=>{
 const dir=await mkdtemp(join(tmpdir(),'kanban-agent-test-'));
 try{
  const journal=createAgentJournal(dir);
  await journal.lock('REPO',async(state,save)=>{
   state.operations.test={fingerprint:'synthetic',receipt:null};await save();
   await expect(journal.lock('REPO',async()=>{})).rejects.toThrow('JOURNAL_LOCKED');
  });
  await createAgentJournal(dir).lock('REPO',async state=>expect(state.operations.test.receipt).toBeNull());
  const file=join(dir,'grants.json');await writeFile(file,JSON.stringify({version:1,grants:[]}),{mode:0o600});expect(await readKanbanGrants(file)).toEqual([]);
  await chmod(file,0o644);await expect(readKanbanGrants(file)).rejects.toThrow('GRANT_FILE_INVALID');
 }finally{await rm(dir,{recursive:true,force:true});}
});

it('accepts only hashed scoped grant settings and rejects bearer material',()=>{
 const g={actor:'synthetic-agent',projectId:'demo',repository:'mmcromero/demo',repositoryId:'REPO',expiresAt:2000,tokenHash:'a'.repeat(64),operations:['get_board']};
 expect(parseKanbanGrants(JSON.stringify({version:1,grants:[g]}))).toEqual([g]);
 expect(()=>parseKanbanGrants(JSON.stringify({version:1,grants:[{...g,token:'synthetic-not-allowed'}]}))).toThrow();
 expect(()=>parseKanbanGrants(JSON.stringify({version:1,grants:[g,g]}))).toThrow();
 expect(()=>parseKanbanGrants(JSON.stringify({version:1,grants:[{...g,operations:['graphql']}]}))).toThrow();
 expect(()=>parseKanbanGrants(" ".repeat(65537))).toThrow();
});

it('applies file-backed grants to an open session without a Portal restart',async()=>{
 const dir=await mkdtemp(join(tmpdir(),'kanban-grants-live-'));
 try{
  const path=join(dir,'kanban-grants.json');
  const bearer='b'.repeat(64);
  const grant={actor:'homologacao-17',projectId:'fixture-21',repository:'mmcromero/poc-kanban-mcp-001',
   repositoryId:'R_kgDOWD-y9Q',expiresAt:2000,tokenHash:createHash('sha256').update(bearer).digest('hex'),
   operations:['discover','get_board','get_card','verify']};
  const setGrants=grants=>writeFile(path,JSON.stringify({version:1,grants}),{mode:0o600});
  const handler=createKanbanMcpHandler({now:()=>1000,loadGrants:()=>readKanbanGrants(path),
   readJson:async req=>req.body,sendJson:(res,status,body,headers)=>Object.assign(res,{status,body,headers}),
   domain:{dispatch:()=>{throw Error('Unexpected upstream call');}}});
  async function initiate(){
   const res={};
   await handler({method:'POST',headers:{authorization:'Bearer '+bearer},
    body:{jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25'}}},res);
   return res;
  }
  await setGrants([]);
  expect((await initiate()).status).toBe(401);
  await setGrants([grant]);
  const initial=await initiate();
  expect(initial.status).toBe(200);
  const session=initial.headers['Mcp-Session-Id'];
  expect(session).toBeTruthy();
  await setGrants([]);
  const denied={};
  await handler({method:'POST',headers:{authorization:'Bearer '+bearer,'mcp-session-id':session,
   'mcp-protocol-version':'2025-11-25'},
   body:{jsonrpc:'2.0',id:2,method:'tools/list',params:{}}},denied);
  expect(denied.status).toBe(401);
 }finally{await rm(dir,{recursive:true,force:true});}
});
