import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {createPilotApp} from '../server/pilot/app.js';
import {PilotStore,digest} from '../server/pilot/store.js';
import {setModuleAccess} from '../server/pilot/module-grants.js';
import {moduleKeys} from '../server/module-access.js';
import type {PilotConfig} from '../server/pilot/config.js';
import type {IdentityProvider} from '../server/pilot/google.js';

const origin='https://pilot.example.test:8443',prefix='/artesaos-piloto/',root=prefix+'mcp',resource=origin+root;
const client='https://chatgpt.com/oauth/client.json',redirect='https://chatgpt.com/connector_platform_oauth_redirect',scope='catalogo:cadastro';
const provider:IdentityProvider={async start(){throw Error('Google não usado nesta suíte');},async complete(){throw Error('Google não usado nesta suíte');}};
const verifier='a'.repeat(43),challenge=createHash('sha256').update(verifier).digest('base64url');
test('MCP POC: OAuth, gateway, confirmação humana, editor e recibo persistente',async t=>{
 const dir=mkdtempSync(join(tmpdir(),'ad-mcp-pilot-'));
 const config:PilotConfig={distribution:'home-assistant',mcpPocEmail:'a@example.test',publicUrl:new URL(origin+prefix),prefix,dataDir:dir,staticDir:resolve('dist'),clientId:'test',clientSecret:'test',sessionHours:8,idleMinutes:30,maxUsers:5};
 // Only the external client metadata document is stubbed; Fastify, SQLite,
 // OAuth grant, tenant resolution, product editor and receipt ledger are real.
 t.mock.method(globalThis,'fetch',async (input:unknown)=>{
  assert.equal(String(input),client);
  return new Response(JSON.stringify({client_id:client,redirect_uris:[redirect],token_endpoint_auth_methods_supported:['none','private_key_jwt']}),{status:200});
 });
 let app=await createPilotApp(config,provider,null);const admin=new PilotStore(dir);
 const req=(path:string,headers:Record<string,string>={},method='GET',payload?:unknown)=>app.inject({url:path,method:method as any,headers:{host:new URL(origin).host,...headers},...(payload===undefined?{}:{payload:payload as any})});
 const form=(path:string,headers:Record<string,string>,data:Record<string,string>)=>req(path,{...headers,'content-type':'application/x-www-form-urlencoded'},'POST',new URLSearchParams(data).toString());
 const api=(path:string,headers:Record<string,string>,method='GET',payload?:unknown)=>req(prefix+'api/'+path,headers,method,payload);
 function register(email:string,subject:string){
  const id=admin.activate({issuer:'https://accounts.google.com',subject,email,verified:true},digest(admin.invite(email)),5);
  setModuleAccess(admin.db,id,moduleKeys,0,'fixture');
  const s=admin.session(id,8);
  const headers={cookie:'__Secure-artesaos_session='+s.value+'; __Secure-artesaos_csrf='+s.csrf,origin,'x-pilot-context':id,'x-pilot-csrf':s.csrf};
  return {id,headers,csrf:s.csrf};
 }
 async function setup(headers:Record<string,string>){
  const legal=await api('legal/status',headers);assert.equal(legal.statusCode,200,legal.body);
  const l=legal.json();assert.equal((await api('legal/accept',headers,'POST',{version:l.version,termsHash:l.termsHash,accepted:true})).statusCode,200);
  assert.equal((await api('company',headers,'PUT',{data:{name:'Ateliê teste',responsible:'Pessoa teste',phone:'11999990000',email:''},expectedRevision:0})).statusCode,200);
  assert.equal((await api('onboarding/complete',headers,'POST')).statusCode,200);
 }
 const authorizePath=root+'/oauth/authorize?'+new URLSearchParams({client_id:client,redirect_uri:redirect,resource,state:'state-test',code_challenge:challenge,code_challenge_method:'S256',response_type:'code',scope});
 async function grant(a:ReturnType<typeof register>){
  const page=await req(authorizePath,a.headers);assert.equal(page.statusCode,200,page.body);
  const f=page.body.match(/name="form" value="([A-Za-z0-9_-]+)"/)?.[1];assert.ok(f);
  const response=await form(root+'/oauth/authorize',a.headers,{context:a.id,csrf:a.csrf,form:f,decision:'approve'});
  assert.equal(response.statusCode,302,response.body);
  const url=new URL(String(response.headers.location));assert.equal(url.origin,'https://chatgpt.com');assert.equal(url.searchParams.get('state'),'state-test');assert.equal(url.searchParams.get('iss'),resource);
  const code=url.searchParams.get('code');assert.ok(code);
  const token=await form(root+'/oauth/token',{}, {grant_type:'authorization_code',client_id:client,code,redirect_uri:redirect,resource,code_verifier:verifier});
  assert.equal(token.statusCode,200,token.body);assert.equal(token.json().scope,scope);
  const replay=await form(root+'/oauth/token',{}, {grant_type:'authorization_code',client_id:client,code,redirect_uri:redirect,resource,code_verifier:verifier});assert.equal(replay.statusCode,400);
  return String(token.json().access_token);
 }
 async function rpc(token:string,method:string,params:unknown={}){
  return req(root,{authorization:'Bearer '+token},'POST',{jsonrpc:'2.0',id:1,method,params});
 }
 const tool=async(token:string,name:string,args:unknown={})=>{
  const response=await rpc(token,'tools/call',{name,arguments:args});assert.equal(response.statusCode,200,response.body);return response.json().result;
 };
 const data=(r:any)=>{assert.notEqual(r.isError,true,JSON.stringify(r));return JSON.parse(r.content[0].text);};
 try{
  const a=register('a@example.test','a'),b=register('b@example.test','b');await setup(a.headers);await setup(b.headers);
  const material=await api('materials',a.headers,'POST',{name:'PLA',mode:'quantity',purchaseQuantity:1,purchasePrice:130,purchaseUnit:'kg',customUnit:''});assert.equal(material.statusCode,200,material.body);
  assert.equal((await api('categories',a.headers,'POST',{path:'Impressão 3D'})).statusCode,200);
  assert.equal((await req(authorizePath,b.headers)).statusCode,401);
  assert.equal((await req(root,{},'POST',{jsonrpc:'2.0',id:1,method:'tools/list'})).statusCode,401);
  assert.equal((await req(root,{'origin':'https://evil.example'},'POST',{jsonrpc:'2.0',id:1,method:'tools/list'})).statusCode,403);
  assert.equal((await req(root+'/resource-metadata')).json().resource,resource);
  const metadata=await req('/.well-known/oauth-authorization-server'+root);assert.equal(metadata.statusCode,200);assert.equal(metadata.json().issuer,resource);
  const declined=await req(authorizePath,a.headers);assert.equal(declined.statusCode,200);
  const formId=declined.body.match(/name="form" value="([A-Za-z0-9_-]+)"/)?.[1];assert.ok(formId);
  const denial=await form(root+'/oauth/authorize',a.headers,{context:a.id,csrf:a.csrf,form:formId,decision:'deny'});
  assert.equal(denial.statusCode,302);const errorUrl=new URL(String(denial.headers.location));assert.equal(errorUrl.searchParams.get('error'),'access_denied');assert.equal(errorUrl.searchParams.get('iss'),resource);assert.equal(errorUrl.searchParams.get('state'),'state-test');assert.equal(errorUrl.searchParams.has('code'),false);
  const rejected=await req(authorizePath.replace(encodeURIComponent(resource),encodeURIComponent('https://invalid.example.test/mcp')),a.headers);assert.equal(rejected.statusCode,302);assert.equal(new URL(String(rejected.headers.location)).searchParams.get('error'),'invalid_request');assert.equal(new URL(String(rejected.headers.location)).searchParams.get('iss'),resource);
  const foreign=await req(authorizePath.replace(encodeURIComponent(redirect),encodeURIComponent('https://invalid.example.test/callback')),a.headers);assert.equal(foreign.statusCode,400);assert.equal(foreign.headers.location,undefined);
  const token=await grant(a);assert.equal((await rpc(token,'initialize',{protocolVersion:'2025-11-25'})).json().result.protocolVersion,'2025-11-25');
  assert.equal((await rpc(token,'tools/list')).json().result.tools.length,5);
  const payload={name:'Suporte POC',sku:'AD-POC-001',category:'Impressão 3D',retailCents:4990,machineSeconds:9600,humanSeconds:600,materials:[{id:material.json().id,quantity:85,unit:'g'}]};
  const p=data(await tool(token,'preparar_cadastro_produto',payload));assert.equal(p.status,'pending_confirmation');
  assert.deepEqual((await api('products',a.headers)).json(),[]);
  assert.equal((await req(root+'/review/'+p.requestId,b.headers)).statusCode,401);
  assert.notEqual((await form(root+'/review/'+p.requestId,b.headers,{context:b.id,csrf:b.csrf,decision:'approve'})).statusCode,200);
  assert.equal((await form(root+'/review/'+p.requestId,a.headers,{context:a.id,csrf:'wrong',decision:'approve'})).statusCode,409);
  assert.equal((await api('internal/mcp/product',a.headers,'POST',{userId:a.id,requestId:p.requestId,product:p.product})).statusCode,403);
  assert.equal((await tool(token,'confirmar_cadastro_produto',{requestId:p.requestId})).isError,true);
  assert.equal((await req(root+'/review/'+p.requestId,a.headers)).statusCode,200);
  const confirmed=await form(root+'/review/'+p.requestId,a.headers,{context:a.id,csrf:a.csrf,decision:'approve'});assert.equal(confirmed.statusCode,200,confirmed.body);
  const saved=data(await tool(token,'consultar_recibo',{requestId:p.requestId}));assert.equal(saved.status,'saved');
  assert.equal((await form(root+'/review/'+p.requestId,a.headers,{context:a.id,csrf:a.csrf,decision:'approve'})).statusCode,200);
  const products=(await api('products',a.headers)).json();assert.equal(products.length,1);assert.equal(products[0].id,saved.id);assert.equal(products[0].prices.retail,4990);assert.equal(products[0].manufacturing.machineSeconds,9600);assert.equal(products[0].manufacturing.materials[0].quantity,85);assert.equal(products[0].weightGrams,null);assert.equal(products[0].publicAllowed,false);assert.deepEqual((await api('products',b.headers)).json(),[]);
  const duplicate=data(await tool(token,'preparar_cadastro_produto',payload));assert.equal((await form(root+'/review/'+duplicate.requestId,a.headers,{context:a.id,csrf:a.csrf,decision:'approve'})).statusCode,409);
  assert.equal((await api('products',a.headers)).json().length,1);
  const cancel=data(await tool(token,'preparar_cadastro_produto',{...payload,name:'Cancelado',sku:'CANCEL'}));assert.equal((await form(root+'/review/'+cancel.requestId,a.headers,{context:a.id,csrf:a.csrf,decision:'deny'})).statusCode,200);assert.equal((await api('products',a.headers)).json().length,1);
  assert.equal((await form(root+'/revoke',a.headers,{context:a.id,csrf:a.csrf})).statusCode,200);
  assert.equal((await rpc(token,'tools/list')).statusCode,401);
  await app.close();app=await createPilotApp(config,provider,null);
  const renewed=await grant(a);assert.equal(data(await tool(renewed,'consultar_recibo',{requestId:p.requestId})).id,saved.id);assert.equal((await api('products',a.headers)).json().length,1);
 }finally{await app.close();admin.close();rmSync(dir,{recursive:true,force:true});}
});
