import {createServer} from "node:http";
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {createCredentialCatalog} from "./credential-catalog.mjs";
import {configureExternalProfileAdmin,ownerPrincipal} from "./external-profile-admin.mjs";
import {getIngressBasePath,isIngressPeer,isLoopbackPeer,stripIngressPath} from "./ingress.mjs";
import {storeOwnerCredential} from "./credential-inventory.mjs";
import {inventoryDiagnostic,reconcileVaultState} from "./inventory-read.mjs";
import {verifyOwnerConnection} from "./connection-verification.mjs";
import {initializeAssistedRequests} from "./assisted-initial.mjs";
import {OwnerOAuth,createPublicGateway} from "./metadata-mcp.mjs";
import {createMetadataTunnel} from "./metadata-tunnel.mjs";
import {resolveWritePolicy} from "./write-policy.mjs";
import {ensureCentralClientIdentity,configureOpenBaoConnection} from "./openbao-identity.mjs";

const dist=fileURLToPath(new URL("../dist/",import.meta.url));
const catalog=createCredentialCatalog({filePath:process.env.CENTRAL_CATALOG_PATH||"/data/central/credential-catalog.json"});
const {metadataWritesEnabled,secretWritesEnabled}=resolveWritePolicy(process.env);
const report=record=>console.log("[central-credentials] "+JSON.stringify(record));
let admin=null;
try{admin=await configureExternalProfileAdmin(process.env.CENTRAL_OPENBAO_ADMIN_DIRECTORY);}catch{report({stage:"admin_configuration",code:"OPENBAO_ADMIN_CONFIGURATION_INVALID"});}
let metadataOAuth=null;
const dataDirectory=path.dirname(process.env.CENTRAL_CATALOG_PATH||"/data/central/credential-catalog.json");
if(metadataWritesEnabled)try{await initializeAssistedRequests(catalog,path.join(dataDirectory,"assisted-initial-v1.done"));}catch{report({stage:"assisted_initial",code:"ASSISTED_INITIAL_FAILED"});}
const allowedWrites=new Set(["/api/v1/credentials","/api/v1/credentials/status","/api/v1/credentials/store","/api/v1/openbao/identity","/api/v1/openbao/configure"]);
const headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'"};
function json(res,status,body){res.writeHead(status,{...headers,"Content-Type":"application/json; charset=utf-8"});res.end(JSON.stringify(body));}
function error(res,status,code,message="Operação não confirmada.",stage){json(res,status,{error:{code,message,...(stage?{stage}:{})}});}
function fail(status,code){throw Object.assign(new Error(code),{status,code});}
async function readJson(req,max=20000){
 if(!/^application\/json(?:;|$)/i.test(req.headers["content-type"]||""))fail(415,"INVALID_CONTENT_TYPE");
 const chunks=[];let size=0;for await(const chunk of req){size+=chunk.length;if(size>max)fail(413,"REQUEST_TOO_LARGE");chunks.push(chunk);}
 try{return JSON.parse(Buffer.concat(chunks).toString("utf8"));}catch{fail(400,"INVALID_JSON");}
}
let queue=Promise.resolve();
function serialize(fn){const next=queue.then(fn);queue=next.catch(()=>{});return next;}
const publicOrigin=process.env.CENTRAL_MCP_PUBLIC_ORIGIN||"";
const tunnelMode=process.env.CENTRAL_MCP_TUNNEL_MODE||"disabled";
let metadataServer=null,tunnel=null;
async function deactivateMetadata(){
 metadataOAuth=null;const server=metadataServer;metadataServer=null;
 if(server){server.closeAllConnections();await new Promise(resolve=>server.close(()=>resolve()));}
}
async function activateMetadata(origin,host="127.0.0.1"){
 await deactivateMetadata();
 const oauth=new OwnerOAuth(origin,path.join(dataDirectory,"metadata-oauth.json"));
 const server=createPublicGateway(oauth,{
  prepare:input=>serialize(()=>{if(!metadataWritesEnabled)fail(503,"METADATA_WRITES_DISABLED");return catalog.prepare(input);}),
  status:id=>catalog.requestStatus(id)
 });
 await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(8100,host,resolve);});
 metadataServer=server;metadataOAuth=oauth;
 server.on("error",()=>{void deactivateMetadata();report({stage:"metadata_mcp",code:"MCP_LISTENER_FAILED"});});
 report({stage:"metadata_mcp",code:"MCP_METADATA_READY"});
}
function metadataStatus(){
 const tail=tunnel?.status()||{tunnelState:publicOrigin?"EXTERNAL_PROXY":"disabled",loginURL:""};
 const configured=Boolean(metadataOAuth)&&(!tunnel||tail.tunnelState==="MCP_HTTPS_READY");
 return {configured,connected:configured&&Boolean(metadataOAuth.state.grant&&metadataOAuth.state.grant.until>Date.now()),endpoint:configured?metadataOAuth.resource:null,...tail};
}
if(publicOrigin&&tunnelMode!=="disabled")report({stage:"metadata_mcp",code:"MCP_CONFIGURATION_CONFLICT"});
else if(publicOrigin)try{await activateMetadata(publicOrigin,"0.0.0.0");}catch{report({stage:"metadata_mcp",code:"MCP_CONFIGURATION_INVALID"});}
else if(["prepare","funnel"].includes(tunnelMode)){
 tunnel=createMetadataTunnel({directory:dataDirectory,mode:tunnelMode,activate:activateMetadata,deactivate:deactivateMetadata,report});
 void tunnel.start();
 for(const sig of ["SIGTERM","SIGINT"])process.once(sig,()=>{void tunnel.stop().finally(()=>process.exit(0));});
}
function safeCode(value,fallback){return typeof value==="string"&&/^[A-Z][A-Z0-9_]{1,63}$/.test(value)?value:fallback;}
async function metadataOnly(body){
 if(!body||typeof body!=="object"||Array.isArray(body))fail(400,"INVALID_CREDENTIAL");
 const old=body.id?(await catalog.list()).items.find(row=>row.id===body.id):null;
 if(body.id&&!old)fail(404,"CREDENTIAL_NOT_FOUND");
 const input={...body,vaultItemId:old?.vaultItemId||"",vaultItemName:old?.vaultItemName||"",vaultState:old?.vaultState||"not_stored",vaultVersion:old?.vaultVersion||0};
 return catalog.save(input);
}
async function staticFile(res,pathname,embedded,method){
 let name;try{name=decodeURIComponent(pathname);}catch{return error(res,400,"INVALID_PATH");}
 if(name==="/")name="/index.html";
 if(name!=="/index.html"&&!/^\/assets\/[a-zA-Z0-9._-]+$/.test(name))return error(res,404,"NOT_FOUND");
 const file=path.resolve(dist,"."+name);if(!file.startsWith(path.resolve(dist)+path.sep))return error(res,404,"NOT_FOUND");
 let data;try{data=await readFile(file);}catch{return error(res,404,"NOT_FOUND");}
 if(name==="/index.html"&&embedded)data=Buffer.from(data.toString("utf8").replace("<body>","<body data-portal-embedded=\"1\">"));
 const types={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".svg":"image/svg+xml",".woff2":"font/woff2",".png":"image/png",".ico":"image/x-icon"};
 res.writeHead(200,{...headers,"Content-Type":types[path.extname(name)]||"application/octet-stream"});res.end(method==="HEAD"?undefined:data);
}
createServer(async(req,res)=>{
 let body=null;
 try{
  const url=new URL(req.url,"http://localhost"),peer=req.socket.remoteAddress;
  if(url.pathname==="/healthz"&&req.method==="GET"&&isLoopbackPeer(peer))return json(res,200,{service:"central-de-credenciais",ready:true});
  const base=getIngressBasePath(req.headers["x-ingress-path"]);
  if(!base||!isIngressPeer(peer))return error(res,403,"INGRESS_REQUIRED");
  let pathname=stripIngressPath(url.pathname,base);
  if(pathname===null)return error(res,404,"NOT_FOUND");
  const principal=ownerPrincipal(req,true,{allowMissingOrigin:req.method==="GET"||req.method==="HEAD"});
  if(!principal){report({stage:"owner_session",code:"ADMIN_FORBIDDEN",principalHeaderPresent:Boolean(req.headers["x-remote-user-id"]),originPresent:Boolean(req.headers.origin)});return error(res,403,"ADMIN_FORBIDDEN","Sessão administrativa não autorizada.","owner_session");}
  if(url.pathname===base||pathname==="/embedded"){res.writeHead(308,{...headers,Location:url.pathname+"/"});return res.end();}
  if(pathname==="/embedded/health"&&req.method==="GET")return json(res,200,{service:"central-de-credenciais",contract:"1.0",mode:"embedded",ready:true});
  const embedded=pathname.startsWith("/embedded/");
  if(embedded)pathname=pathname.slice("/embedded".length);
  if(pathname==="/api/v1/metadata-mcp"&&req.method==="GET")return json(res,200,metadataStatus());
  if(pathname==="/api/v1/metadata-mcp"&&req.method==="POST"){
   if(!metadataStatus().configured)return error(res,503,"MCP_NOT_CONFIGURED","Conexão MCP ainda não configurada.");
   const input=await readJson(req,1024);
   if(!input||Object.keys(input).join(",")!=="action"||!["pair","revoke"].includes(input.action))return error(res,400,"MCP_ACTION_INVALID");
   if(input.action==="revoke"){metadataOAuth.revoke();return json(res,200,{connected:false});}
   return json(res,200,{pairingCode:metadataOAuth.makePair(),expiresIn:600});
  }
  if(pathname==="/api/v1/openbao/identity"&&req.method==="POST"){
   const directory=process.env.CENTRAL_OPENBAO_ADMIN_DIRECTORY;
   if(!directory)return error(res,503,"OPENBAO_IDENTITY_DIRECTORY_UNAVAILABLE","A identidade mTLS não está configurada.","openbao_identity");
   const identity=await ensureCentralClientIdentity(directory);
   return json(res,200,{identity});
  }
  if(pathname==="/api/v1/openbao/configure"&&req.method==="POST"){
   const directory=process.env.CENTRAL_OPENBAO_ADMIN_DIRECTORY;
   if(!directory)return error(res,503,"OPENBAO_IDENTITY_DIRECTORY_UNAVAILABLE","A identidade mTLS não está configurada.","openbao_identity");
   const payload=await readJson(req,10000);
   if(!payload||Array.isArray(payload)||Object.keys(payload).sort().join(",")!=="serverCertificate"||typeof payload.serverCertificate!=="string")
    return error(res,400,"OPENBAO_SERVER_CERTIFICATE_INVALID","Informe somente o certificado público do servidor OpenBao.","openbao_configuration");
   return await serialize(async()=>{
    let configured;
    try{configured=await configureOpenBaoConnection(directory,payload.serverCertificate);}
    catch(cause){
     if(cause?.message==="OPENBAO_SERVER_CERTIFICATE_INVALID")
      return error(res,400,cause.message,"Certificado do servidor OpenBao inválido.","openbao_configuration");
     if(cause?.message==="OPENBAO_SERVER_CERTIFICATE_ALREADY_CONFIGURED")
      return error(res,409,cause.message,"Já existe um certificado OpenBao configurado.","openbao_configuration");
     throw cause;
    }
    admin=await configureExternalProfileAdmin(directory);
    if(!admin)return error(res,503,"OPENBAO_ADMIN_CONFIGURATION_INVALID","A configuração mTLS não ficou disponível.","openbao_configuration");
    return json(res,200,{configured:configured.configured,origin:configured.origin,serverFingerprint:configured.fingerprint});
   });
  }
  if(pathname==="/api/v1/credentials"&&req.method==="GET"){
   const projectId=url.searchParams.get("project")||null;
   if(projectId&&!/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId))return error(res,400,"INVALID_PROJECT_FILTER");
   const {live,verification}=await verifyOwnerConnection(process.env.CENTRAL_OPENBAO_ADMIN_DIRECTORY,principal,report);
   const listed=await catalog.list({projectId});
   const items=listed.items.map(item=>{const row=live.items.find(r=>r.id===item.vaultItemId);return {...item,vaultState:reconcileVaultState(item.vaultState,row?.state)};});
   const status={...live.status,write_enabled:secretWritesEnabled&&live.status.write_enabled};
   if(!secretWritesEnabled&&status.state==="ready")status.state="blocked";
   return json(res,200,{...listed,items,centralMetadataWritesEnabled:metadataWritesEnabled,centralSecretWritesEnabled:secretWritesEnabled,openBaoVerification:verification,metadataMcp:metadataStatus(),ownerInventoryStatus:status,ownerInventoryItems:live.items,ownerInventoryEnabled:status.write_enabled});
  }
  if(pathname.startsWith("/api/")){
   if(req.method!=="POST"||!allowedWrites.has(pathname))return error(res,404,"ROUTE_NOT_ALLOWED");
   body=await readJson(req);
   return await serialize(async()=>{
    if(pathname==="/api/v1/credentials/store"){
     if(!secretWritesEnabled)return error(res,503,"SECRET_WRITES_DISABLED","A gravação de segredos ainda não foi liberada.","secret_write_gate");
     if(!body||Object.keys(body).sort().join(",")!=="input,secret")return error(res,400,"CREDENTIAL_STORE_REQUEST_INVALID");
     const result=await storeOwnerCredential({catalog,externalProfileAdmin:admin,principal,input:body.input,secret:body.secret});return json(res,result.action==="created"?201:200,result);
    }
    if(!metadataWritesEnabled)return error(res,503,"METADATA_WRITES_DISABLED","As alterações no catálogo estão pausadas durante a migração.","metadata_write_gate");
    if(pathname==="/api/v1/credentials/status")return json(res,200,await catalog.setStatus(body?.id,body?.status));
    const result=await metadataOnly(body);return json(res,result.action==="created"?201:200,result);
   });
  }
  if(req.method!=="GET"&&req.method!=="HEAD")return error(res,405,"METHOD_NOT_ALLOWED");
  return await staticFile(res,pathname,embedded,req.method);
 }catch(e){
  const status=Number.isInteger(e?.status)&&e.status>=400&&e.status<=599?e.status:503;
  const code=safeCode(e?.code,inventoryDiagnostic(e));
  const stage=typeof e?.stage==="string"&&/^[a-z_]{1,64}$/.test(e.stage)?e.stage:"request";
  report({stage,code,status});
  if(!res.headersSent)error(res,status,code,"Operação não confirmada. Consulte o estado antes de repetir.",stage);else res.end();
 }finally{
  if(body&&typeof body==="object"){if(Object.hasOwn(body,"secret"))body.secret="";if(Object.hasOwn(body,"value"))body.value="";}
 }
}).listen(Number(process.env.PORT||8099),"0.0.0.0",()=>report({stage:"startup",code:"CENTRAL_READY",metadataWritesEnabled,secretWritesEnabled}));
