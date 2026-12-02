import type {FastifyInstance,FastifyRequest,FastifyReply} from 'fastify';
import type {PilotConfig} from './config.js';
import type {PilotStore,Session} from './store.js';
import {digest,equal} from './store.js';
import {getModuleAccess} from './module-grants.js';
import type {TenantCache} from './tenant-cache.js';
import {McpOAuth,scope,type Principal} from './mcp-oauth.js';
import {McpCatalog,catalogTools,type CatalogPort,type Receipt} from './mcp-catalog.js';

const client={id:'https://chatgpt.com/oauth/client.json',redirect:'https://chatgpt.com/connector_platform_oauth_redirect'};
const protocols=['2025-11-25','2025-06-18','2025-03-26'];
const esc=(v:unknown)=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]!));
const object=(v:unknown):Record<string,unknown>=>{if(!v||typeof v!=='object'||Array.isArray(v))throw Error('invalid_request');return v as Record<string,unknown>;};
const field=(o:Record<string,unknown>,k:string)=>{if(typeof o[k]!=='string')throw Error('invalid_request');return o[k] as string;};
const fields=(o:Record<string,unknown>,allowed:string[])=>{if(Object.keys(o).some(k=>!allowed.includes(k)))throw Error('invalid_request');};
const receipt=(v:unknown):Receipt=>{const r=object(v);if(typeof r.id!=='number'||!Number.isSafeInteger(r.id)||r.id<1||typeof r.updatedAt!=='string')throw Error('Recibo inválido.');return {id:r.id,updatedAt:r.updatedAt};};

type Options={config:PilotConfig;store:PilotStore;tenants:TenantCache;key:string;session:(req:FastifyRequest)=>Session|null;readCookie:(header:string|undefined,name:string)=>string;legalRequired:(user:string)=>boolean};
export function mcpMachineRequest(config:PilotConfig,req:Pick<FastifyRequest,'method'|'url'|'headers'>){
 // Only two exact machine endpoints can omit browser Origin; never relax
 // the existing rule for any browser session or other API.
 return !!config.mcpPocEmail&&config.distribution==='home-assistant'&&req.method==='POST'&&
  [config.prefix+'mcp',config.prefix+'mcp/oauth/token'].includes(req.url)&&
  req.headers.cookie===undefined&&req.headers.origin===undefined;
}

export function registerMcpRoutes(app:FastifyInstance,o:Options){
 const {config,store,tenants}=o;
 if(config.distribution!=='home-assistant'||!config.mcpPocEmail)return;
 const root=config.prefix+'mcp',issuer=new URL(root,config.publicUrl).href,resource=issuer;
 const metadata=new URL(root+'/resource-metadata',config.publicUrl).href;
 const eligible=(p:Principal)=>{
  const row=store.db.prepare('SELECT email,tenant_id,disabled FROM pilot_users WHERE id=?').get(p.userId);
  if(!row||row.disabled||row.tenant_id!==p.tenantId||String(row.email).toLowerCase()!==config.mcpPocEmail||o.legalRequired(p.userId))return false;
  const grants=getModuleAccess(store.db,p.userId).enabled;
  // Replace this explicit POC entitlement with a real license check later.
  return grants.includes('catalogo')&&grants.includes('fabricacao');
 };
 const oauth=new McpOAuth(resource,[client],eligible);
 const call=async(p:Principal,path:string,method:'GET'|'POST',payload?:Record<string,unknown>)=>{
  if(!eligible(p))throw Error('Acesso não autorizado.');
  return tenants.use(p.tenantId,async inner=>{
   if(!eligible(p))throw Error('Acesso não autorizado.');
   return inner.inject({method,url:path,headers:{'x-pilot-modules':getModuleAccess(store.db,p.userId).enabled.join(','),'x-internal-mcp-key':o.key},...(payload?{payload:JSON.stringify(payload),headers:{'content-type':'application/json','x-pilot-modules':getModuleAccess(store.db,p.userId).enabled.join(','),'x-internal-mcp-key':o.key}}:{})});
  });
 };
 const read=async(p:Principal,path:string)=>{const r=await call(p,path,'GET');if(r.statusCode!==200)throw Error('Consulta não disponível.');return r.json();};
 const port:CatalogPort={
  products:p=>read(p,'/api/products'),materials:p=>read(p,'/api/materials'),categories:p=>read(p,'/api/categories'),
  async create(p,id,product){const r=await call(p,'/api/internal/mcp/product','POST',{userId:p.userId,requestId:id,product});if(r.statusCode!==200)throw Error('Cadastro não confirmado. Consulte o recibo e revise o rascunho.');return receipt(r.json());},
  async receipt(p,id){const r=await call(p,'/api/internal/mcp/receipt/'+encodeURIComponent(p.userId)+'/'+encodeURIComponent(id),'GET');if(r.statusCode===404)return null;if(r.statusCode!==200)throw Error('Recibo indisponível. Não repita o cadastro.');return receipt(r.json());}
 };
 const catalog=new McpCatalog(port,eligible,new URL(root+'/review/',config.publicUrl).href);
 const resourceDoc=()=>({resource,authorization_servers:[issuer],scopes_supported:[scope],bearer_methods_supported:['header']});
 const authorizationDoc=()=>({issuer,authorization_response_iss_parameter_supported:true,authorization_endpoint:issuer+'/oauth/authorize',token_endpoint:issuer+'/oauth/token',client_id_metadata_document_supported:true,token_endpoint_auth_methods_supported:['none'],response_types_supported:['code'],grant_types_supported:['authorization_code'],code_challenge_methods_supported:['S256'],scopes_supported:[scope]});
 app.get(root+'/resource-metadata',resourceDoc);
 app.get('/.well-known/oauth-protected-resource'+root,resourceDoc);
 app.get('/.well-known/oauth-authorization-server'+root,authorizationDoc);
 app.get(root+'/.well-known/oauth-authorization-server',authorizationDoc);
 app.get(root+'/.well-known/openid-configuration',authorizationDoc);
 function page(reply:FastifyReply,title:string,body:string,status=200){return reply.code(status).header('Referrer-Policy','no-referrer').type('text/html').send('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+'</title><link rel="stylesheet" href="'+esc(config.prefix+'pilot.css')+'"><main class="pilot-auth"><h1>'+esc(title)+'</h1>'+body+'</main></html>');}
 function login(reply:FastifyReply){return page(reply,'Entre no Artesão Digital','<p>Entre na sua conta de teste. Depois, volte ao ChatGPT e repita a conexão ou abra novamente o link de revisão.</p><a href="'+esc(config.prefix+'login')+'">Entrar</a>',401);}
 function account(req:FastifyRequest){const p=o.session(req);return p&&eligible(p)?p:null;}
 function hidden(p:Session,req:FastifyRequest){const csrf=o.readCookie(req.headers.cookie,'__Secure-artesaos_csrf');if(!csrf||!equal(digest(csrf),p.csrfHash))throw Error('Sessão inválida.');return '<input type="hidden" name="csrf" value="'+esc(csrf)+'"><input type="hidden" name="context" value="'+esc(p.userId)+'">';}
 function formAuth(req:FastifyRequest,p:Session){const b=object(req.body);if(field(b,'context')!==p.userId||!equal(digest(field(b,'csrf')),p.csrfHash))throw Error('Sessão inválida.');return b;}
 function callback(reply:FastifyReply,a:{redirect:string;state:string;code?:string;error?:string}){
  const target=new URL(a.redirect);target.searchParams.set('state',a.state);target.searchParams.set('iss',issuer);if(a.code)target.searchParams.set('code',a.code);else target.searchParams.set('error',a.error??'access_denied');return reply.header('Referrer-Policy','no-referrer').redirect(target.href);
 }
 async function verifyClient(){
  // Fixed, approved HTTPS destination only; no dynamic fetch of user URLs.
  const r=await fetch(client.id,{redirect:'error',signal:AbortSignal.timeout(8000),headers:{Accept:'application/json'}});
  if(!r.ok)throw Error('invalid_client');const data=await r.text();if(data.length>16384)throw Error('invalid_client');
  const doc=object(JSON.parse(data));
  if(doc.client_id!==client.id||!Array.isArray(doc.redirect_uris)||!doc.redirect_uris.includes(client.redirect)||!Array.isArray(doc.token_endpoint_auth_methods_supported)||!doc.token_endpoint_auth_methods_supported.includes('none'))throw Error('invalid_client');
 }
 app.get(root+'/oauth/authorize',async(req,reply)=>{
  const p=account(req);if(!p)return login(reply);
  if(store.limited('mcp-authorize:'+p.userId,20))return page(reply,'Aguarde','Muitas tentativas.',429);
  let verifiedReturn:{redirect:string;state:string}|null=null;
  try{const q=object(req.query);fields(q,['client_id','redirect_uri','resource','state','code_challenge','code_challenge_method','response_type','scope']);
   const auth={clientId:field(q,'client_id'),redirect:field(q,'redirect_uri'),resource:field(q,'resource'),state:field(q,'state'),challenge:field(q,'code_challenge'),challengeMethod:field(q,'code_challenge_method'),responseType:field(q,'response_type'),scope:field(q,'scope')};
   if(auth.clientId!==client.id||auth.redirect!==client.redirect)throw Error('invalid_client');await verifyClient();
   if(auth.state&&auth.state.length<=1024)verifiedReturn={redirect:auth.redirect,state:auth.state};
   const form=oauth.begin(auth,p,p.csrfHash);
   return page(reply,'Conectar ChatGPT','<p>Conta: '+esc(p.email)+'</p><p>Permita consultar o catálogo e preparar cadastros privados. Cada gravação requer sua confirmação nesta conta.</p><form method="post" action="'+esc(root+'/oauth/authorize')+'">'+hidden(p,req)+'<input type="hidden" name="form" value="'+esc(form)+'"><button name="decision" value="approve" type="submit">Autorizar conexão</button><button name="decision" value="deny" type="submit">Cancelar</button></form>');
  }catch{if(verifiedReturn)return callback(reply,{...verifiedReturn,error:'invalid_request'});return page(reply,'Conexão não autorizada','Confira a conta, o cliente OAuth e tente novamente.',400);}
 });
 app.post(root+'/oauth/authorize',{bodyLimit:4096},(req,reply)=>{
  const p=account(req);if(!p)return login(reply);
  try{const b=formAuth(req,p);fields(b,['context','csrf','form','decision']);const decision=field(b,'decision');if(decision==='deny')return callback(reply,oauth.decline(field(b,'form'),p,p.csrfHash));if(decision!=='approve')throw Error('invalid_request');return callback(reply,oauth.consent(field(b,'form'),p,p.csrfHash,true));}catch{return page(reply,'Conexão não autorizada','Nenhum acesso foi concedido.',400);}
 });
 app.post(root+'/oauth/token',{bodyLimit:4096},(req,reply)=>{
  if(req.headers.cookie!==undefined||req.headers.origin!==undefined||req.headers.authorization!==undefined)return reply.code(400).send({error:'invalid_request'});
  if(store.limited('mcp-token',60))return reply.code(429).send({error:'temporarily_unavailable'});
  try{const b=object(req.body);fields(b,['grant_type','client_id','code','redirect_uri','resource','code_verifier','scope']);if(field(b,'grant_type')!=='authorization_code'||(b.scope!==undefined&&b.scope!==scope))throw Error('invalid_grant');return oauth.exchange({code:field(b,'code'),clientId:field(b,'client_id'),redirect:field(b,'redirect_uri'),resource:field(b,'resource'),verifier:field(b,'code_verifier')});}catch{return reply.code(400).send({error:'invalid_grant'});}
 });
 const auth=(req:FastifyRequest,reply:FastifyReply):Principal|null=>{
  try{if(req.headers.cookie!==undefined||(req.headers.origin!==undefined&&req.headers.origin!==config.publicUrl.origin))throw Error();const h=req.headers.authorization??'';if(!/^Bearer [A-Za-z0-9_-]{43}$/.test(h))throw Error();return oauth.resolve(h.slice(7));}
  catch{reply.header('WWW-Authenticate','Bearer resource_metadata="'+metadata+'", scope="'+scope+'"').code(401).send({error:'unauthorized'});return null;}
 };
 app.get(root,(req,reply)=>{if(auth(req,reply))return reply.code(405).header('Allow','POST').send();});
 app.post(root,{bodyLimit:65536},async(req,reply)=>{
  const p=auth(req,reply);if(!p)return;
  if(store.limited('mcp-call:'+p.userId,120))return reply.code(429).send({error:'rate_limit'});
  let message:Record<string,unknown>;try{message=object(req.body);}catch{return reply.code(400).send({jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid Request'}});}
  const id=message.id,validId=typeof id==='string'||(typeof id==='number'&&Number.isSafeInteger(id));
  if(message.jsonrpc!=='2.0'||typeof message.method!=='string'||(!validId&&id!==undefined))return reply.code(400).send({jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid Request'}});
  if(id===undefined){if(message.method==='notifications/initialized'||message.method.startsWith('notifications/'))return reply.code(202).send();return reply.code(400).send();}
  const result=(data:unknown)=>({jsonrpc:'2.0',id,result:data});
  const failure=(code:number,message:string)=>({jsonrpc:'2.0',id,error:{code,message}});
  if(message.method==='initialize'){
   const v=message.params&&typeof message.params==='object'?(message.params as Record<string,unknown>).protocolVersion:null;
   return result({protocolVersion:typeof v==='string'&&protocols.includes(v)?v:protocols[0],capabilities:{tools:{}},serverInfo:{name:'artesao-digital-poc',version:'0.1.0'}});
  }
  if(message.method==='ping')return result({});
  if(message.method==='tools/list')return result({tools:catalogTools.map(t=>({...t,_meta:{securitySchemes:[{type:'oauth2',scopes:[scope]}]},securitySchemes:[{type:'oauth2',scopes:[scope]}]}))});
  if(message.method!=='tools/call')return failure(-32601,'Method not found');
  try{const params=object(message.params);fields(params,['name','arguments','_meta']);const data=await catalog.call(p,field(params,'name'),params.arguments);return result({content:[{type:'text',text:JSON.stringify(data)}]});}catch(error){return result({isError:true,content:[{type:'text',text:error instanceof Error?error.message.slice(0,300):'Operação recusada.'}]});}
 });
 app.get(root+'/review/:id',(req,reply)=>{
  const p=account(req);if(!p)return login(reply);
  try{const id=field(object(req.params),'id'),product=catalog.review(p,id);
   return page(reply,'Revisar produto','<p>Conta: '+esc(p.email)+'</p><p>Cadastro privado. Nenhuma alteração no estoque ou divulgação.</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+esc(JSON.stringify(product,null,2))+'</pre><form method="post" action="'+esc(root+'/review/'+id)+'">'+hidden(p,req)+'<button type="submit" name="decision" value="approve">Confirmar cadastro</button><button type="submit" name="decision" value="deny">Cancelar</button></form>');
  }catch{return page(reply,'Rascunho indisponível','Confira a conta ou prepare um novo cadastro somente após verificar o recibo.',404);}
 });
 app.post(root+'/review/:id',{bodyLimit:4096},async(req,reply)=>{
  const p=account(req);if(!p)return login(reply);
  try{const b=formAuth(req,p);fields(b,['csrf','context','decision']);const id=field(object(req.params),'id'),decision=field(b,'decision');
   if(decision==='deny'){catalog.cancel(p,id);return page(reply,'Cadastro cancelado','Nenhum produto foi gravado.');}
   if(decision!=='approve')throw Error();
   const saved=await catalog.confirm(p,id);return page(reply,'Produto cadastrado','<p>Produto ID '+esc(saved.id)+'. Recibo: '+esc(id)+'</p><a href="'+esc(config.prefix+'?view=produtos')+'">Abrir Produtos</a>');
  }catch{return page(reply,'Cadastro não confirmado','Consulte o recibo no ChatGPT antes de tentar de novo.',409);}
 });
 app.get(root+'/connection',(req,reply)=>{const p=account(req);if(!p)return login(reply);try{return page(reply,'Conexão ChatGPT','<p>Conta: '+esc(p.email)+'</p><form method="post" action="'+esc(root+'/revoke')+'">'+hidden(p,req)+'<button type="submit">Revogar acesso MCP</button></form>');}catch{return login(reply);}});
 app.post(root+'/revoke',{bodyLimit:4096},(req,reply)=>{const p=account(req);if(!p)return login(reply);try{fields(formAuth(req,p),['csrf','context']);oauth.revoke(p);catalog.revoke(p);return page(reply,'Conexão revogada','Novas chamadas foram bloqueadas. Produtos já cadastrados foram preservados.');}catch{return page(reply,'Revogação recusada','Confira a sessão.',403);}});
}
