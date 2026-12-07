// ChatGPT transport, not a second Kanban implementation. All actual tools go through
// the existing direct consumer. Owner consent is local, never a bearer in the UI.
import http from "node:http";
import {createHash,randomBytes,timingSafeEqual} from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import {createBridge} from "../scripts/direct-kanban-stdio.mjs";
const CLIENT="https://chatgpt.com/oauth/client.json",REDIRECT="https://chatgpt.com/connector_platform_oauth_redirect";
const SCOPE="kanban:manage",PROTOCOL="2025-11-25";
const supportedProtocols=new Set(["2025-03-26","2025-06-18",PROTOCOL]);
const nonce=()=>randomBytes(32).toString("base64url"),hash=s=>createHash("sha256").update(s).digest("hex");
const opaque=/^[A-Za-z0-9_-]{43}$/,hex=/^[a-f0-9]{64}$/;
const require=v=>{if(!v)throw Error("REJECTED")};
const safeEqual=(a,b)=>typeof a==="string"&&typeof b==="string"&&a.length===b.length&&timingSafeEqual(Buffer.from(a),Buffer.from(b));
const escape=s=>String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const allowed=new Set(["kanban_discover","kanban_get_board","kanban_get_card","kanban_verify","kanban_ensure_board","kanban_add_issue","kanban_create_draft","kanban_edit_draft","kanban_move","kanban_reorder","kanban_configure_columns"]);
const readOnly=new Set(["kanban_discover","kanban_get_board","kanban_get_card","kanban_verify"]);
const destructive=new Set(["kanban_edit_draft","kanban_configure_columns"]);
function form(raw){require(raw.length<=8192);const p=new URLSearchParams(raw),v={};for(const [k,x] of p){require(!Object.hasOwn(v,k)&&k!=="__proto__"&&k!=="constructor"&&k!=="prototype");v[k]=x;}return v}
function scope(v){return v===undefined||v===SCOPE||v===SCOPE+" offline_access"||v==="offline_access "+SCOPE;}
export function verifyChatGPTClient({request=fetch,now=Date.now}={}){
 let expires=0,pending;
 return async()=>{
  if(expires>now())return;
  if(!pending)pending=(async()=>{
   const response=await request(CLIENT,{redirect:"error",signal:AbortSignal.timeout(5000),
    headers:{Accept:"application/json"}});
   require(response.ok&&response.headers.get("content-type")?.split(";")[0]==="application/json");
   const chunks=[];let size=0;
   for await(const chunk of response.body){
    size+=chunk.length;require(size<=16384);chunks.push(chunk)
   }
   const value=JSON.parse(Buffer.concat(chunks).toString("utf8"));
   require(value.client_id===CLIENT&&Array.isArray(value.redirect_uris)&&value.redirect_uris.includes(REDIRECT)&&
    value.grant_types?.includes("authorization_code")&&value.grant_types?.includes("refresh_token")&&
    (value.token_endpoint_auth_methods_supported?.includes("none")||value.token_endpoint_auth_method==="none"));
   expires=now()+600000;
  })().finally(()=>{pending=undefined});
  await pending;
 };
}
function atomic(file,value){
 const tmp=file+"."+nonce();const fd=fs.openSync(tmp,"wx",0o600);
 try{fs.writeFileSync(fd,JSON.stringify(value));fs.fsyncSync(fd)}finally{fs.closeSync(fd)}
 try{fs.renameSync(tmp,file);const d=fs.openSync(path.dirname(file),"r");try{fs.fsyncSync(d)}finally{fs.closeSync(d)}}finally{if(fs.existsSync(tmp))fs.unlinkSync(tmp)}
}
export class OwnerOAuth{
 constructor(origin,file,now=Date.now){
  const u=new URL(origin);require(u.protocol==="https:"&&u.origin===origin);
  this.origin=origin;this.resource=origin+"/mcp";this.file=file;this.now=now;
  this.pending=new Map();this.codes=new Map();this.pair=null;
  if(fs.existsSync(file)){
   const s=fs.lstatSync(file);require(s.isFile()&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size<16384);
   this.state=JSON.parse(fs.readFileSync(file,"utf8"));require(this.state.origin===origin&&opaque.test(this.state.profile));
   if(this.state.grant)require(opaque.test(this.state.grant.id)&&hex.test(this.state.grant.access)&&hex.test(this.state.grant.refresh)&&Number.isSafeInteger(this.state.grant.accessUntil)&&Number.isSafeInteger(this.state.grant.until));
  }else{this.state={origin,profile:nonce(),grant:null};atomic(file,this.state)}
 }
 metadata(){return {issuer:this.origin,authorization_response_iss_parameter_supported:true,authorization_endpoint:this.origin+"/oauth/authorize",token_endpoint:this.origin+"/oauth/token",client_id_metadata_document_supported:true,token_endpoint_auth_methods_supported:["none"],response_types_supported:["code"],grant_types_supported:["authorization_code","refresh_token"],code_challenge_methods_supported:["S256"],scopes_supported:[SCOPE,"offline_access"]}}
 resourceMetadata(){return {resource:this.resource,authorization_servers:[this.origin],scopes_supported:[SCOPE,"offline_access"],bearer_methods_supported:["header"]}}
 challenge(){return 'Bearer resource_metadata="'+this.origin+'/.well-known/oauth-protected-resource/mcp", scope="'+SCOPE+'"'}
 prune(){for(const table of [this.pending,this.codes])for(const [k,v] of table)if(v.until<=this.now())table.delete(k)}
 put(table,value){this.prune();require(table.size<32);const k=nonce();table.set(hash(k),value);return k}
 take(table,k){require(opaque.test(k||""));this.prune();const key=hash(k),v=table.get(key);table.delete(key);require(v);return v}
 makePair(){const raw=nonce();this.pair={hash:hash(raw),until:this.now()+600000};return raw}
 revoke(){
  const next={...this.state,grant:null};
  atomic(this.file,next);this.state=next;
  this.pair=null;this.pending.clear();this.codes.clear();
 }
 begin(p){
  require(p.client_id===CLIENT&&p.redirect_uri===REDIRECT&&p.response_type==="code"&&p.resource===this.resource&&scope(p.scope)&&p.code_challenge_method==="S256"&&opaque.test(p.code_challenge||"")&&typeof p.state==="string"&&p.state.length>0&&p.state.length<=1024);
  return this.put(this.pending,{state:p.state,challenge:p.code_challenge,until:this.now()+300000})
 }
 consent(p){
  require(Object.keys(p).sort().join(",")==="action,form,pair");
  const v=this.take(this.pending,p.form),base={state:v.state,iss:this.origin};
  if(p.action==="deny")return REDIRECT+"?"+new URLSearchParams({...base,error:"access_denied"});
  require(p.action==="allow"&&opaque.test(p.pair||"")&&this.pair&&this.pair.until>this.now()&&safeEqual(hash(p.pair),this.pair.hash));
  this.pair=null;
  const code=this.put(this.codes,{challenge:v.challenge,until:this.now()+60000});
  return REDIRECT+"?"+new URLSearchParams({...base,code})
 }
 token(p){
  require(p.client_id===CLIENT&&(p.resource===undefined||p.resource===this.resource)&&scope(p.scope)&&!p.client_secret&&!p.client_assertion);
  let id,until;
  if(p.grant_type==="authorization_code"){
   require(p.redirect_uri===REDIRECT&&/^[A-Za-z0-9._~-]{43,128}$/.test(p.code_verifier||""));
   require(opaque.test(p.code||""));
   this.prune();
   const codeHash=hash(p.code),c=this.codes.get(codeHash);
   require(c);
   require(safeEqual(createHash("sha256").update(p.code_verifier).digest("base64url"),c.challenge));
   this.codes.delete(codeHash);
   id=nonce();until=this.now()+30*86400000;
  }else{
   require(p.grant_type==="refresh_token"&&opaque.test(p.refresh_token||""));
   const g=this.state.grant;require(g&&g.until>this.now()&&safeEqual(hash(p.refresh_token),g.refresh));id=g.id;until=this.now()+30*86400000;
  }
  const access=nonce(),refresh=nonce();
  const next={...this.state,grant:{id,access:hash(access),refresh:hash(refresh),accessUntil:this.now()+3600000,until}};
  atomic(this.file,next);this.state=next;
  return {access_token:access,refresh_token:refresh,token_type:"Bearer",expires_in:3600,scope:SCOPE+" offline_access"}
 }
 resolve(header){
  const m=/^Bearer ([A-Za-z0-9_-]{43})$/i.exec(header||""),g=this.state.grant;
  require(m&&g&&g.accessUntil>this.now()&&g.until>this.now()&&safeEqual(hash(m[1]),g.access));return g.id;
 }
}
const headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'"};
function send(res,status,value,extra={},type="application/json"){const data=type==="application/json"?JSON.stringify(value):String(value);res.writeHead(status,{...headers,"Content-Type":type,"Content-Length":Buffer.byteLength(data),...extra});res.end(data)}
async function body(req,limit=32768){
 const length=req.headers["content-length"],size=length===undefined?null:Number(length);
 require(size===null?req.headers["transfer-encoding"]==="chunked":
  req.headers["transfer-encoding"]===undefined&&Number.isSafeInteger(size)&&size>=0&&size<=limit);
 const parts=[];let n=0;
 for await(const value of req){n+=value.length;require(n<=limit);parts.push(value)}
 require(size===null||n===size);return Buffer.concat(parts).toString("utf8");
}
const rpcError=(id,code,message)=>({jsonrpc:"2.0",id,error:{code,message}});
const page=(title,body)=>'<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'+title+'</title><style>body{font:16px system-ui;margin:24px;max-width:650px}input,button{font:inherit;max-width:100%;padding:10px;margin:8px 0}code{overflow-wrap:anywhere}</style><h1>'+title+'</h1>'+body+'</html>';
export function createPublicGateway(oauth,transport,{now=Date.now,checkClient=verifyChatGPTClient({now}),centralShared=false}={}){
 const available=allowed;
 const consentText=centralShared?"Autorize leitura e escrita no quadro vinculado na Central Kanban.":"Autorize somente o quadro de teste #21.";
 const sessions=new Map();
 const lastTrace=new Map();
 const trace=(event)=>{
  const t=now();if(t-(lastTrace.get(event)??-Infinity)<5000)return;
  lastTrace.set(event,t);console.log("KANBAN_OAUTH="+event);
 };
 const handle=async(req,res)=>{
  const unauthorized=()=>send(res,401,{error:"unauthorized"},{"WWW-Authenticate":oauth.challenge()});
  try{
   require(req.headers.host===new URL(oauth.origin).host||req.headers.host===new URL(oauth.origin).host+":443");
   const u=new URL(req.url,oauth.origin);require(u.origin===oauth.origin&&!u.hash);
   const p=u.pathname;
   if(req.method==="GET"&&["/.well-known/oauth-protected-resource","/.well-known/oauth-protected-resource/mcp"].includes(p))return send(res,200,oauth.resourceMetadata());
   if(req.method==="GET"&&p==="/.well-known/oauth-authorization-server")return send(res,200,oauth.metadata());
   if(req.method==="GET"&&p==="/oauth/authorize"){
    const fields=form(u.search.slice(1));
    require(fields.client_id===CLIENT&&fields.redirect_uri===REDIRECT);
    try{await checkClient()}catch{return send(res,503,{error:"client_metadata_unavailable"})}
    const f=oauth.begin(fields);
    return send(res,200,page("Conectar Kanban ao ChatGPT",'<p>'+escape(consentText)+' Obtenha o código de conexão no painel privado do Home Assistant.</p><form method="post" action="/oauth/authorize"><input type="hidden" name="form" value="'+escape(f)+'"><label>Código de conexão <input type="password" name="pair" autocomplete="off" maxlength="43"></label><br><button name="action" value="allow">Autorizar</button><button name="action" value="deny">Cancelar</button></form>'),{"Referrer-Policy":"origin","Content-Security-Policy":headers["Content-Security-Policy"].replace("form-action 'self'","form-action 'self' "+REDIRECT)},"text/html; charset=utf-8");
   }
   if(req.method==="POST"&&p==="/oauth/authorize"){
    require(req.headers.origin===oauth.origin&&req.headers["content-type"]?.split(";")[0]==="application/x-www-form-urlencoded");
    const loc=oauth.consent(form(await body(req,8192)));
    trace(new URL(loc).searchParams.has("code")?"CONSENT_OK":"CONSENT_DENIED");
    return send(res,303,"",{Location:loc},"text/plain");
   }
   if(req.method==="POST"&&p==="/oauth/token"){
    require(req.headers["content-type"]?.split(";")[0]==="application/x-www-form-urlencoded");
    let fields;
    try{fields=form(await body(req,8192))}catch{return send(res,400,{error:"invalid_request"})}
    if(fields.client_id!==CLIENT||req.headers.authorization||fields.client_secret||fields.client_assertion)
     return send(res,400,{error:"invalid_client"});
    if(!["authorization_code","refresh_token"].includes(fields.grant_type))
     return send(res,400,{error:"unsupported_grant_type"});
    if(!scope(fields.scope))return send(res,400,{error:"invalid_scope"});
    if(fields.resource!==undefined&&fields.resource!==oauth.resource){
     trace("TOKEN_TARGET_REJECTED");return send(res,400,{error:"invalid_target"});
    }
    const kind=fields.grant_type==="refresh_token"?"REFRESH":"EXCHANGE";
    try{const tokens=oauth.token(fields);trace(kind+"_OK");return send(res,200,tokens)}
    catch{trace(kind+"_REJECTED");return send(res,400,{error:"invalid_grant"})}
   }
   if(p!=="/mcp"||u.search)return send(res,404,{error:"not_found"});
   if(req.headers.origin!==undefined&&req.headers.origin!==oauth.origin)return send(res,403,{error:"origin"});
   let owner;try{owner=oauth.resolve(req.headers.authorization)}catch{if(req.headers.authorization)trace("MCP_TOKEN_REJECTED");return unauthorized()}
   for(const [k,v] of sessions)if(v.until<=now()||v.owner!==owner)sessions.delete(k);
   const sid=req.headers["mcp-session-id"];
   if(req.method==="GET")return send(res,405,{error:"stream_not_supported"},{Allow:"POST, DELETE"});
   if(req.method==="DELETE"){const s=sessions.get(sid);if(!s||s.owner!==owner)return send(res,404,{error:"session"});sessions.delete(sid);return send(res,204,"",{},"text/plain")}
   require(req.method==="POST"&&req.headers["content-type"]?.split(";")[0]==="application/json");
   let msg;
   try{msg=JSON.parse(await body(req))}catch{return send(res,400,rpcError(null,-32700,"Parse error"))}
   if(!msg||Array.isArray(msg)||msg.jsonrpc!=="2.0"||typeof msg.method!=="string")
    return send(res,400,rpcError(null,-32600,"Invalid request"));
   const hasId=Object.hasOwn(msg,"id");
   if(hasId&&!Number.isSafeInteger(msg.id)&&!(typeof msg.id==="string"&&msg.id.length<=200))
    return send(res,400,rpcError(null,-32600,"Invalid request id"));
   const authenticated=()=>{try{return oauth.resolve(req.headers.authorization)===owner}catch{return false}};
   if(msg.method==="initialize"){
    require(hasId&&!sid&&typeof msg.params?.protocolVersion==="string"&&sessions.size<32);
    const dispatch=createBridge(transport,now,{strictNotifications:true,beforeCall:()=>require(authenticated())});
    const reply=await dispatch({...msg,params:{...msg.params,protocolVersion:PROTOCOL}});
    if(!authenticated())return unauthorized();
    if(reply.error)return send(res,503,{error:"consumer_unavailable"});
    if(sessions.size>=32)return send(res,503,{error:"session_capacity"});
    const protocol=supportedProtocols.has(msg.params.protocolVersion)?msg.params.protocolVersion:PROTOCOL;
    reply.result={...reply.result,protocolVersion:protocol};
    const k=nonce();sessions.set(k,{owner,protocol,dispatch,until:now()+3600000,ready:false,busy:false});
    return send(res,200,reply,{"Mcp-Session-Id":k});
   }
   const s=sessions.get(sid);if(!s||s.owner!==owner)return send(res,404,{error:"session"});
   const version=req.headers["mcp-protocol-version"];
   if(version!==undefined&&version!==s.protocol)return send(res,400,rpcError(msg.id??null,-32600,"Protocol version mismatch"));
   if(s.busy)return send(res,409,rpcError(msg.id??null,-32000,"Session busy"));
   s.busy=true;
   try{
    if(!hasId){
     if(msg.method==="notifications/initialized"&&!s.ready){
      try{await s.dispatch(msg)}catch{return send(res,503,{error:"consumer_not_ready"})}
      if(!authenticated())return unauthorized();
      s.ready=true;
     }
     return send(res,202,"",{},"text/plain");
    }
    if(!s.ready)return send(res,400,rpcError(msg.id,-32000,"Session initialization pending"));
    if(!["ping","tools/list","tools/call"].includes(msg.method))return send(res,200,rpcError(msg.id,-32601,"Method not found"));
    if(msg.method==="tools/call"&&!available.has(msg.params?.name))return send(res,400,rpcError(msg.id,-32602,"Tool not allowed"));
    const reply=await s.dispatch(msg);
    if(!authenticated())return unauthorized();
    if(reply?.result?.tools){
     reply.result.tools=reply.result.tools.filter(t=>available.has(t.name)).map(t=>({...t,annotations:{readOnlyHint:readOnly.has(t.name),destructiveHint:destructive.has(t.name),openWorldHint:false},securitySchemes:[{type:"oauth2",scopes:[SCOPE]}],_meta:{securitySchemes:[{type:"oauth2",scopes:[SCOPE]}]}}))
    }
    require(reply);return send(res,200,reply);
   }finally{s.busy=false;}
  }catch{return send(res,400,{error:"invalid_request"})}
 };
 return http.createServer((req,res)=>{handle(req,res).catch(()=>{if(!res.headersSent)send(res,503,{error:"unavailable"});else res.destroy()})});
}
export function createOwnerPanel(getOAuth,publicURL,{peer="172.30.32.2",now=Date.now,loginURL=()=>"",tailState=()=>""}={}){
 const nonces=new Map();
 return http.createServer(async(req,res)=>{
  try{
   require(req.socket.remoteAddress?.replace(/^::ffff:/,"")===peer);
   const base=req.headers["x-ingress-path"]?.replace(/\/$/,"");require(/^\/api\/hassio_ingress\/[A-Za-z0-9._~=-]{1,512}$/.test(base||""));
   const u=new URL(req.url,"http://localhost");const route=u.pathname.startsWith(base)?u.pathname.slice(base.length)||"/":u.pathname;
   require(!u.search&&route==="/");
   for(const [k,v] of nonces)if(v<=now())nonces.delete(k);
   const oauth=getOAuth();const make=()=>{require(nonces.size<32);const v=nonce();nonces.set(hash(v),now()+300000);return v};
   let result="";
   if(req.method==="POST"){
    require(oauth&&req.headers["content-type"]?.split(";")[0]==="application/x-www-form-urlencoded");
    const p=form(await body(req,4096));const key=hash(p.csrf||"");require(nonces.has(key));nonces.delete(key);
    if(p.action==="pair")result='<p>Código de conexão (10 minutos, uso único):</p><code>'+escape(oauth.makePair())+'</code>';
    else if(p.action==="revoke"){oauth.revoke();result="<p>Conexão revogada.</p>"}else throw Error("ACTION");
   }else require(req.method==="GET");
   const ui=oauth?'<p>Endereço MCP: <code>'+escape(publicURL())+'</code></p><form method="post" action="'+escape(base)+'/"><input type="hidden" name="csrf" value="'+make()+'"><button name="action" value="pair">Gerar código de conexão</button><button name="action" value="revoke">Revogar conexão</button></form>':(loginURL()?'<p>Autorize somente o nó dedicado do Kanban:</p><p><a rel="noreferrer noopener" target="_blank" href="'+escape(loginURL())+'">Autorizar conexão Tailscale</a></p>':"<p>Entrada remota ainda não ativada.</p>");
   return send(res,200,page("MCP Kanban","<p>"+escape(tailState())+"</p>"+ui+result),{},"text/html; charset=utf-8");
  }catch{return send(res,403,{error:"forbidden"})}
 });
}
