import {createServer} from "node:http";
import {deniedIngressDocument} from "./ingress-feedback.mjs";
import {randomBytes} from "node:crypto";
import {readFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import path from "node:path";
import {createCredentialCatalog} from "./credential-catalog.mjs";
import {buildIssuanceGuidance} from "./issuance-guidance.mjs";
import {configureExternalProfileAdmin,ownerPrincipal} from "./external-profile-admin.mjs";
import {sharedRequest,sharedReceipt} from "./shared-credentials.mjs";
import {consumerAccessRequest,consumerAccessReceipt} from "./consumer-access.mjs";
import {getIngressBasePath,isIngressPeer,isLoopbackPeer,stripIngressPath} from "./ingress.mjs";
import {storeOwnerCredential} from "./credential-inventory.mjs";
import {inventoryDiagnostic,reconcileVaultState} from "./inventory-read.mjs";
import {verifyOwnerConnection} from "./connection-verification.mjs";
import {initializeAssistedRequests} from "./assisted-initial.mjs";
import {createMetadataDispatch} from "./metadata-tools.mjs";
import {createMetadataInternalServer} from "./metadata-mcp-internal.mjs";
import {openNativeTransport} from "./metadata-mcp-native.mjs";
import {createMetadataStdioTunnel} from "./metadata-stdio-tunnel.mjs";
import {resolveWritePolicy} from "./write-policy.mjs";
import {ensureCentralClientIdentity,configureOpenBaoConnection} from "./openbao-identity.mjs";
import {createCredentialDelivery,loadDeliveryTransport} from "./credential-delivery.mjs";
import {createAccessRequests,loadVaultFingerprints} from "./access-requests.mjs";
import {httpsPanelUrl,withHttpsAction} from "./access-notice.mjs";

const dist=fileURLToPath(new URL("../dist/",import.meta.url));
const catalog=createCredentialCatalog({filePath:process.env.CENTRAL_CATALOG_PATH||"/data/central/credential-catalog.json"});
const {metadataWritesEnabled,secretWritesEnabled}=resolveWritePolicy(process.env);
const panelUrl=httpsPanelUrl(process.env.CENTRAL_HTTPS_URL);
const report=record=>console.log("[central-credentials] "+JSON.stringify(record));
let admin=null;
try{admin=await configureExternalProfileAdmin(process.env.CENTRAL_OPENBAO_ADMIN_DIRECTORY);}catch{report({stage:"admin_configuration",code:"OPENBAO_ADMIN_CONFIGURATION_INVALID"});}
const dataDirectory=path.dirname(process.env.CENTRAL_CATALOG_PATH||"/data/central/credential-catalog.json");
if(metadataWritesEnabled)try{await initializeAssistedRequests(catalog,path.join(dataDirectory,"assisted-initial-v1.done"));}catch{report({stage:"assisted_initial",code:"ASSISTED_INITIAL_FAILED"});}
const allowedWrites=new Set(["/api/v1/credentials","/api/v1/credentials/status","/api/v1/credentials/delete","/api/v1/credentials/store","/api/v1/openbao/identity","/api/v1/openbao/configure"]);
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
const transportMode=process.env.CENTRAL_MCP_TRANSPORT_MODE||"qualification";
const tunnelId=process.env.CENTRAL_MCP_TUNNEL_ID||"";
const tunnelKeyFile=process.env.CENTRAL_MCP_TUNNEL_API_KEY_FILE||"";
const tunnelKeyState=process.env.CENTRAL_MCP_TUNNEL_KEY_STATE||"missing";
const internalToken=randomBytes(32).toString("base64url");
let accessRequests=null;
const metadataOperations={
 prepare:input=>serialize(async()=>{if(!metadataWritesEnabled)fail(503,"METADATA_WRITES_DISABLED");return catalog.prepare(input);}),
 status:async id=>accessRequests?.status(id)??catalog.requestStatus(id),
 edit:(id,patch)=>serialize(async()=>{if(!metadataWritesEnabled)fail(503,"METADATA_WRITES_DISABLED");return catalog.changeRequest(id,patch);}),
 remove:id=>serialize(async()=>{if(!metadataWritesEnabled)fail(503,"METADATA_WRITES_DISABLED");return await accessRequests?.cancel(id)??catalog.removeEmpty(id,"mcp-metadata");})
};
const metadataDispatch=createMetadataDispatch(metadataOperations);
const nativeDispatch=createMetadataDispatch({...metadataOperations,inventory:()=>catalog.list(),capabilities:()=>({metadataWritesEnabled})});
let delivery, deliveryTransport;
const accessOperations={prepare:(access,metadata)=>serialize(async()=>{if(!metadataWritesEnabled)fail(503,"METADATA_WRITES_DISABLED");return accessRequests.prepare(access,metadata);})};
if(process.env.CENTRAL_DELIVERY_ENABLED==="true"&&process.env.CENTRAL_NATIVE_MCP_ENABLED==="true"){
 try{
  const transport=await loadDeliveryTransport(path.join(dataDirectory,"delivery-transport"));
  delivery=await createCredentialDelivery({
   journal:path.join(dataDirectory,"delivery.sqlite"),...transport,admin:()=>admin,report
  });
  try{accessRequests=await createAccessRequests({
   journal:path.join(dataDirectory,"access-requests.sqlite"),catalog,delivery,admin:()=>admin,report,guidance:buildIssuanceGuidance,
   fingerprints:await loadVaultFingerprints(path.join(dataDirectory,"delivery-transport"),transport.targets.keys()),
   store:({principal,input,secret})=>storeOwnerCredential({catalog,externalProfileAdmin:admin,principal,input,secret})
  });}catch{report({stage:"access_request",code:"ACCESS_REQUESTS_UNAVAILABLE"});}
  const dispatch=createMetadataDispatch({...metadataOperations,...(accessRequests?{access:accessOperations}:{}),inventory:()=>catalog.list(),capabilities:()=>({metadataWritesEnabled}),delivery:{
   use:(actor,args)=>serialize(()=>delivery.use(actor,args)),status:delivery.status
  }});
  deliveryTransport=openNativeTransport({dispatch,tls:{...transport.identity,...transport.gateway},mode:"universal",
   tokenFile:path.join(dataDirectory,"native-mcp-token"),
   credentialState:process.env.CENTRAL_NATIVE_MCP_KEY_STATE||"missing",report});
  void deliveryTransport.start();
 }catch{report({stage:"credential_delivery",code:"DELIVERY_CONFIGURATION_UNAVAILABLE"});}
}
const metadataInternalServer=createMetadataInternalServer({dispatch:metadataDispatch,token:internalToken});
await new Promise((resolve,reject)=>{metadataInternalServer.once("error",reject);metadataInternalServer.listen(18100,"127.0.0.1",resolve);});
const tunnel=createMetadataStdioTunnel({mode:transportMode,tunnelId,keyFile:tunnelKeyFile,keyState:tunnelKeyState,internalToken,report});
void tunnel.start();
const nativeTransport=openNativeTransport({dispatch:nativeDispatch,mode:process.env.CENTRAL_NATIVE_MCP_ENABLED==="true"?"universal":"qualification",
 tokenFile:path.join(dataDirectory,"native-mcp-token"),credentialState:process.env.CENTRAL_NATIVE_MCP_KEY_STATE||"missing",report});
void nativeTransport.start();
function metadataStatus(){return {...tunnel.status(),universal:nativeTransport.status()};}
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
 if(name==="/index.html")data=Buffer.from(withHttpsAction(data.toString("utf8"),panelUrl));
 if(name==="/index.html"&&embedded)data=Buffer.from(data.toString("utf8").replace("<body","<body data-portal-embedded=\"1\""));
 const types={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".svg":"image/svg+xml",".woff2":"font/woff2",".png":"image/png",".ico":"image/x-icon"};
 res.writeHead(200,{...headers,"Content-Type":types[path.extname(name)]||"application/octet-stream"});res.end(method==="HEAD"?undefined:data);
}
const httpServer=createServer(async(req,res)=>{
 let body=null;
 try{
  const url=new URL(req.url,"http://localhost"),peer=req.socket.remoteAddress;
  if(url.pathname==="/healthz"&&req.method==="GET"&&isLoopbackPeer(peer))return json(res,200,{service:"central-de-credenciais",ready:true});
  const base=getIngressBasePath(req.headers["x-ingress-path"]);
  if(!base||!isIngressPeer(peer))return error(res,403,"INGRESS_REQUIRED");
  let pathname=stripIngressPath(url.pathname,base);
  if(pathname===null)return error(res,404,"NOT_FOUND");
  const principal=ownerPrincipal(req,true,{allowMissingOrigin:req.method==="GET"||req.method==="HEAD"});
  if(!principal){
   report({stage:"owner_session",code:"ADMIN_FORBIDDEN",principalHeaderPresent:Boolean(req.headers["x-remote-user-id"]),originPresent:Boolean(req.headers.origin)});
   const document=deniedIngressDocument(req,pathname,panelUrl);
   if(document!==null){
    res.writeHead(403,{...headers,"Content-Type":"text/html; charset=utf-8"});
    return res.end(req.method==="HEAD"?undefined:document);
   }
   return error(res,403,"ADMIN_FORBIDDEN","Sessão administrativa não autorizada.","owner_session");
  }
  if(url.pathname===base||pathname==="/embedded"){res.writeHead(308,{...headers,Location:url.pathname+"/"});return res.end();}
  if(pathname==="/embedded/health"&&req.method==="GET")return json(res,200,{service:"central-de-credenciais",contract:"1.0",mode:"embedded",ready:true});
  const embedded=pathname.startsWith("/embedded/");
  if(embedded)pathname=pathname.slice("/embedded".length);
  if(pathname==="/api/v1/metadata-mcp"&&req.method==="GET")return json(res,200,metadataStatus());
  if(pathname==="/api/v1/metadata-mcp"&&req.method==="POST")return error(res,405,"METHOD_NOT_ALLOWED");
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
  if(pathname==="/api/v1/shared-credentials"){
   if(req.method!=="POST")return error(res,405,"METHOD_NOT_ALLOWED");
   body=await readJson(req,16384);
   const operation=sharedRequest(body,principal);
   if(!operation)return error(res,400,"SHARED_REQUEST_INVALID","Confira os campos da credencial compartilhada.");
   try{
    if(typeof admin?.sharedCredentials!=="function")return error(res,503,"SHARED_UNAVAILABLE","O cofre não está disponível.");
    if(!["shared_list","shared_sources","shared_revoke"].includes(operation.operation)&&!metadataWritesEnabled)
     return error(res,503,"METADATA_WRITES_DISABLED","As alterações estão pausadas.");
    if(operation.operation==="shared_rotate"&&!secretWritesEnabled)
     return error(res,503,"SECRET_WRITES_DISABLED","A gravação de segredos está pausada.");
    const run=async()=>{
     const reply=await admin.sharedCredentials(operation);
     if(reply.status!==200)return error(res,reply.status===409?409:503,"SHARED_NOT_CONFIRMED","O cofre não confirmou. Atualize a lista antes de repetir.");
     return json(res,200,sharedReceipt(operation,reply.data));
    };
    // OpenBao takes a non-blocking lock even for listing shared grants.
    return await serialize(run);
   }finally{if(Object.hasOwn(operation,"value"))operation.value="";}
  }
  if(pathname==="/api/v1/access-requests"){
   if(req.method!=="POST")return error(res,405,"METHOD_NOT_ALLOWED");
   if(!accessRequests)return error(res,503,"ACCESS_REQUESTS_UNAVAILABLE","Os pedidos dos agentes não estão disponíveis.");
   body=await readJson(req);
   if(!metadataWritesEnabled||body?.secret&&!secretWritesEnabled)return error(res,503,"WRITES_DISABLED","As alterações estão pausadas na Central.");
   return await serialize(async()=>{
    try{return json(res,200,await accessRequests.manage(principal,body));}
    catch(cause){
     // Mensagens próprias da Central; nada da resposta do cofre chega à tela.
     if(cause?.stage!=="access_request")throw cause;
     report({stage:cause.stage,code:cause.code,status:cause.status});
     return error(res,cause.status,cause.code,cause.message,cause.stage);
    }
   });
  }
  if(pathname==="/api/v1/credential-delivery"){
   if(req.method!=="POST")return error(res,405,"METHOD_NOT_ALLOWED");
   if(!delivery)return error(res,503,"DELIVERY_UNAVAILABLE","O consumo integrado ainda não foi configurado.");
   body=await readJson(req,4096);
   return await serialize(async()=>json(res,200,{
    ...await delivery.manage(principal,body,metadataWritesEnabled),
    ready:deliveryTransport?.status().ready===true
   }));
  }
  if(pathname==="/api/v1/consumer-access"){
   if(req.method!=="POST")return error(res,405,"METHOD_NOT_ALLOWED");
   body=await readJson(req,16384);
   const operation=consumerAccessRequest(body,principal);
   if(!operation)return error(res,400,"CONSUMER_ACCESS_REQUEST_INVALID","Revise os campos do vínculo.");
   try{
    if(typeof admin?.consumerAccess!=="function")return error(res,503,"CONSUMER_ACCESS_UNAVAILABLE","O acesso administrativo ao cofre ainda não está disponível.");
    if(operation.operation!=="access_list"&&!metadataWritesEnabled)return error(res,503,"METADATA_WRITES_DISABLED","As alterações estão pausadas na Central.");
    if(operation.operation==="access_store"&&!secretWritesEnabled)return error(res,503,"SECRET_WRITES_DISABLED","O cadastro de segredos está pausado na Central.");
    const run=async()=>{
     const reply=await admin.consumerAccess(operation);
     if(reply.status!==200)return error(res,reply.status===409?409:503,"CONSUMER_ACCESS_NOT_CONFIRMED","O cofre não confirmou a operação. Consulte o estado antes de tentar de novo.");
     return json(res,200,consumerAccessReceipt(operation.operation,reply.data,operation));
    };
    return await (operation.operation==="access_list"?run():serialize(run));
   }finally{if(Object.hasOwn(operation,"value"))operation.value="";}
  }
  if(pathname==="/api/v1/credentials"&&req.method==="GET"){
   const projectId=url.searchParams.get("project")||null;
   if(projectId&&!/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId))return error(res,400,"INVALID_PROJECT_FILTER");
   // O cofre usa trava sem espera: a leitura da página entra na mesma fila dos pedidos dos agentes.
   const {live,verification}=await serialize(()=>verifyOwnerConnection(process.env.CENTRAL_OPENBAO_ADMIN_DIRECTORY,principal,report));
   const listed=await catalog.list({projectId});
   const items=listed.items.map(item=>{const row=live.items.find(r=>r.id===item.vaultItemId);return {...item,vaultState:reconcileVaultState(item.vaultState,row?.state),issuanceGuidance:buildIssuanceGuidance(item)};});
   const status={...live.status,write_enabled:secretWritesEnabled&&live.status.write_enabled};
   if(!secretWritesEnabled&&status.state==="ready")status.state="blocked";
   return json(res,200,{...listed,items,centralMetadataWritesEnabled:metadataWritesEnabled,centralSecretWritesEnabled:secretWritesEnabled,openBaoVerification:verification,metadataMcp:metadataStatus(),accessRequests:await accessRequests?.list()??[],ownerInventoryStatus:status,ownerInventoryItems:live.items,ownerInventoryEnabled:status.write_enabled});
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
    if(pathname==="/api/v1/credentials/delete"){if(!body||Object.keys(body).join(",")!=="id")fail(400,"INVALID_CREDENTIAL");return json(res,200,await catalog.removeEmpty(body.id));}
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
});
httpServer.listen(Number(process.env.PORT||8099),"0.0.0.0",()=>report({stage:"startup",code:"CENTRAL_READY",metadataWritesEnabled,secretWritesEnabled}));
for(const sig of ["SIGTERM","SIGINT"])process.once(sig,()=>{void Promise.allSettled([tunnel.stop(),nativeTransport.stop(),deliveryTransport?.stop()]).finally(()=>{metadataInternalServer.close();httpServer.close(()=>{accessRequests?.close();delivery?.close();process.exit(0);});});});
