import http from "node:http";
import https from "node:https";
import {readFile,stat} from "node:fs/promises";
import path from "node:path";
import {fileURLToPath} from "node:url";
import {createHash,timingSafeEqual} from "node:crypto";
import {createGitHubClient} from "./github.mjs";
import {createProjectKanbanClient} from "./kanban.mjs";
import {createAgentJournal} from "./kanban-agent.mjs";
import {createKanbanMcpHandler,readKanbanGrants,parseKanbanGrants} from "./kanban-mcp.mjs";
import {createKanbanG6McpHandler,createKanbanMcpComposition} from "./kanban-g6-runtime.mjs";
import {createN8nClient} from "./n8n.mjs";
import {createLedger,validate as validateRecord} from "./ledger.mjs";
import {createConfiguredPortalMonitor} from "./forja-monitor-live.mjs";
import {configureCredentialAdmin,readPrivate} from "./credential-admin.mjs";
import {configureExternalProfileAdmin,externalProfileReceipt,externalProfileRequest,ownerPrincipal} from "./external-profile-admin.mjs";
import {createCredentialProof} from "./credential-proof.mjs";
import {runLiveDirectQa} from "./live-direct-qa.mjs";
import {validateDirectPilotGrants,restrictDirectPilotDomain} from "./direct-pilot.mjs";
import {createCredentialCatalog} from "./credential-catalog.mjs";
import {storeOwnerCredential} from "./credential-inventory.mjs";
import {kanbanInventoryItems,persistKanbanCredential,validateKanbanCredentialRequest} from "./kanban-credential-intake.mjs";
import {createRunnerBridge} from "./runner-bridge.mjs";
import {filterUnrecordedAgentEvents} from "./agent-events.mjs";
import {createAgentEventProcessor} from "./agent-event-processor.mjs";
import {createAgentEventPoller} from "./agent-event-poller.mjs";
import {createAgentKanbanSync,validateAgentEventSource} from "./agent-kanban-sync.mjs";
import {lookupTool,publicTool,toolRegistry,validateResolvedTool} from "./tool-registry.mjs";
import {getIngressBasePath,isIngressPeer,isLoopbackPeer,isN8nPeer,isKanbanMcpPeer,isAllowedPostPath,stripIngressPath} from "./ingress.mjs";

if(process.env.NODE_ENV==="development")await import("dotenv/config");
const ROOT=path.resolve(path.dirname(fileURLToPath(import.meta.url)),"..");
const DIST=path.join(ROOT,"dist");
const ingressMode=process.env.PORTAL_MODE==="ingress";
const production=process.env.NODE_ENV!=="development";
const PORT=Number(process.env.PORT||(ingressMode?8099:production?8080:4174));
const HOST=process.env.PORTAL_HOST||(ingressMode?"0.0.0.0":"127.0.0.1");
const registry=JSON.parse(await readFile(path.join(ROOT,"config/portfolio.json"),"utf8"));
const haConfig=JSON.parse(await readFile(path.join(ROOT,"config/home-assistant-addons.json"),"utf8"));
const haMappings=new Map((haConfig.mappings||[]).map(item=>[item.slug,item]));
const github=createGitHubClient({token:process.env.GITHUB_TOKEN||"",writeToken:process.env.GITHUB_WRITE_TOKEN||"",cacheMs:5*60_000,cacheFilePath:process.env.PORTAL_GITHUB_CACHE_PATH||"/data/portfolio-snapshot.json",repositoryCatalogCacheFilePath:process.env.PORTAL_GITHUB_CATALOG_CACHE_PATH||"/data/repository-catalog.json"});
const projectKanban=createProjectKanbanClient({projectsToken:process.env.GITHUB_PROJECTS_TOKEN||"",issuesToken:process.env.GITHUB_TOKEN||"",getPortfolio:()=>github.getPortfolio(registry.projects||[],{force:false}),getAgentPortfolio:()=>github.discoverProjects()});
const kanbanEventSyncEnabled=process.env.PORTAL_KANBAN_EVENT_SYNC_ENABLED==="true";
let kanbanEventSync=null;
let kanbanEventSyncTargets=[];
if(kanbanEventSyncEnabled){
 try{
  const allowedTargets=JSON.parse(process.env.PORTAL_KANBAN_EVENT_SYNC_TARGETS||"[]");
  kanbanEventSyncTargets=allowedTargets;
  const eventDomain=projectKanban.agentDomain(createAgentJournal(process.env.PORTAL_KANBAN_EVENT_SYNC_AGENT_JOURNAL_DIR||"/data/kanban-event-sync-operations"),{getAgentPortfolioOverride:()=>github.getAuthorizedProjects(allowedTargets),repositoryScopedInventory:true});
  kanbanEventSync=createAgentKanbanSync({
   allowedTargets,
   getAuthorizedProjects:targets=>github.getAuthorizedProjects(targets),
   ensureBoard:options=>projectKanban.ensureBoard(options),
   domain:eventDomain,
   eventJournal:createAgentJournal(process.env.PORTAL_KANBAN_EVENT_SYNC_JOURNAL_DIR||"/data/kanban-event-sync-journal")
  });
  console.log("[kanban-event-sync] enabled; allowlisted targets="+allowedTargets.length+"; owner-authored issue-N events only");
 }catch{console.warn("[kanban-event-sync] disabled: invalid target allowlist or private journals unavailable");}
}
const credentialAdmin=await configureCredentialAdmin(process.env).catch(()=>{
 console.warn("[credential-admin] disabled: invalid private transport configuration");
 return null;
});
const externalProfileAdmin=await configureExternalProfileAdmin(process.env.PORTAL_EXTERNAL_PROFILE_ADMIN_DIRECTORY).catch(()=>{
 console.warn("[external-profile-admin] disabled: invalid private transport configuration");
 return null;
});
const directMode=process.env.PORTAL_KANBAN_DIRECT_ENABLED==="true";
const kanbanTlsRequested=process.env.PORTAL_KANBAN_MCP_TLS_ENABLED==="true";
const managedGrants=process.env.PORTAL_KANBAN_MCP_MANAGED_GRANTS==="true";
// Off by default. HA startup accepts only hash grants from Supervisor options.
const kanbanGrantPath=process.env.PORTAL_KANBAN_MCP_GRANTS_PATH||"";
const kanbanProof=managedGrants?createCredentialProof():null;
let readMcpGrants=null;
let kanbanMcp=null;
let legacyLoadMcpGrants=null;
let legacyAgentDomain=null;
let kanbanG6Mcp=null;
const kanbanG6Enabled=process.env.PORTAL_KANBAN_G6_MCP_ENABLED==="true";
if(process.env.PORTAL_KANBAN_MCP_ENABLED==="true"||(!ingressMode&&kanbanGrantPath)){
 try{
  const grantText=process.env.PORTAL_KANBAN_MCP_GRANTS_JSON||(managedGrants?'{"version":1,"grants":[]}':"");
  const staticGrants=ingressMode?async()=>parseKanbanGrants(grantText):kanbanGrantPath?()=>readKanbanGrants(kanbanGrantPath):async()=>parseKanbanGrants(grantText);
  if(directMode&&(!managedGrants||!kanbanTlsRequested||!credentialAdmin||process.env.PORTAL_KANBAN_MCP_ALLOW_N8N==="true"))throw Error("DIRECT_MODE_CONFIGURATION");
  if(managedGrants&&(!kanbanTlsRequested||!credentialAdmin))throw Error("MANAGED_GRANTS_TRANSPORT");
  const loadGrants=managedGrants?async()=>{
   const grantContract=directMode?"kanban-direct-21":"kanban-fixture-21";
   const dynamic=parseKanbanGrants(JSON.stringify(await credentialAdmin.readGrants(grantContract)));
   const staticValues=await staticGrants();
   return directMode?validateDirectPilotGrants(staticValues,dynamic):[...staticValues,...dynamic];
  }:staticGrants;
  if(managedGrants){const values=await staticGrants();if(directMode)validateDirectPilotGrants(values,[]);}
  else if((ingressMode||!kanbanGrantPath)&&!(await loadGrants()).some(g=>g.expiresAt>Date.now()))throw Error("NO_ACTIVE_GRANTS");
  legacyLoadMcpGrants=loadGrants;
  const agentDomain=projectKanban.agentDomain(createAgentJournal(process.env.PORTAL_KANBAN_MCP_JOURNAL_DIR||"/data/kanban-agent-journal"));
  legacyAgentDomain=directMode?restrictDirectPilotDomain(agentDomain):agentDomain;
  console.log("[kanban-mcp] legacy grant channel configured");
 }catch{console.warn("[kanban-mcp] legacy channel disabled: grant configuration invalid or inactive");}
}
if(kanbanG6Enabled){
 try{
  if(!managedGrants||!kanbanTlsRequested||!credentialAdmin||directMode)throw Error("KANBAN_G6_CONFIGURATION");
  kanbanG6Mcp=await createKanbanG6McpHandler({
   directory:process.env.PORTAL_KANBAN_G6_CREDENTIAL_DIRECTORY||"",
   journalDirectory:process.env.PORTAL_KANBAN_G6_JOURNAL_DIR||"/data/kanban-g6-journal",
   credentialAdmin,readJson,
   sendJson:(res,status,value,headers)=>{
    if(kanbanProof&&res.req?.socket?.encrypted)kanbanProof.observe(res.req,status);
    json(res,status,value,headers);
   }
  });
  console.log("[kanban-mcp] G6 isolated target configured; preflight remains mandatory");
 }catch{console.warn("[kanban-mcp] G6 disabled: isolated consumer credential profile unavailable or invalid");}
}
if(legacyAgentDomain||kanbanG6Mcp){
 const composition=createKanbanMcpComposition({
  legacyDomain:legacyAgentDomain,legacyLoadGrants:legacyLoadMcpGrants,g6Adapter:kanbanG6Mcp
 });
 readMcpGrants=composition.loadGrants;
 kanbanMcp=createKanbanMcpHandler({domain:composition.domain,loadGrants:composition.loadGrants,readJson,sendJson:(res,status,value,headers)=>{
  if(kanbanProof&&res.req?.socket?.encrypted)kanbanProof.observe(res.req,status);
  json(res,status,value,headers);
 }});
 console.log("[kanban-mcp] enabled, scoped grants configured");
}
if(kanbanTlsRequested&&kanbanMcp){
 try{
  const directory=process.env.PORTAL_CREDENTIAL_ADMIN_DIRECTORY;
  const [cert,key]=await Promise.all(["mcp-server.pem","mcp-server-key.pem"].map(
   name=>readPrivate(path.join(directory,name),65536)));
  let proofOptions={};
  let proofFingerprint=null;
  let directFingerprint=null;
  if(kanbanProof){
   // The proof client uses the same authority as the OpenBao admin service.
   const proofCA=await readPrivate(path.join(directory,"proof-ca.pem"),65536);
   proofFingerprint=(await readPrivate(path.join(directory,"proof-fingerprint"),128)).toString("ascii").trim();
   if(!/^[a-f0-9]{64}$/.test(proofFingerprint))throw Error("MCP_PROOF_CERT");
   proofOptions={ca:proofCA,requestCert:true,rejectUnauthorized:false};
   if(process.env.PORTAL_KANBAN_DIRECT_ENABLED==="true"){
    const directCA=await readPrivate(path.join(directory,"direct-consumer-ca.pem"),65536);
    directFingerprint=(await readPrivate(path.join(directory,"direct-consumer-fingerprint"),128)).toString("ascii").trim();
    if(!/^[a-f0-9]{64}$/.test(directFingerprint)||directFingerprint===proofFingerprint)throw Error("DIRECT_CONSUMER_CERT");
    proofOptions.ca=[proofCA,directCA];
    proofOptions.rejectUnauthorized=true;
   }
  }
  const tlsMcp=https.createServer({cert,key,minVersion:"TLSv1.2",...proofOptions},async(req,res)=>{
   if(kanbanProof&&req.url==="/v1/credential-proof"){
    const peerCert=req.socket.getPeerCertificate().raw;
    if(req.method!=="POST"||req.headers.origin!==undefined||!req.socket.authorized||!peerCert||
       createHash("sha256").update(peerCert).digest("hex")!==proofFingerprint){
     json(res,403,{error:"PROOF_FORBIDDEN"});
     return;
    }
    try{
     const value=await kanbanProof.verify(await readJson(req,4096),readMcpGrants);
     json(res,value?200:409,value??{error:"PROOF_NOT_OBSERVED"});
    }catch{json(res,503,{error:"PROOF_UNAVAILABLE"});}
    return;
   }
   const peer=req.socket.remoteAddress||"";
   const consumerCert=directFingerprint?req.socket.getPeerCertificate()?.raw:null;
   const directPeer=directFingerprint&&req.socket.authorized&&consumerCert&&createHash("sha256").update(consumerCert).digest("hex")===directFingerprint;
   if(req.url!=="/internal/kanban-mcp"||req.headers["x-ingress-path"]!==undefined||
      (directMode?!directPeer:!isKanbanMcpPeer(peer,{allowN8n:ingressMode&&process.env.PORTAL_KANBAN_MCP_ALLOW_N8N==="true",
       n8nPeer:process.env.N8N_INTERNAL_PEER||""}))){
    text(res,404,"Not found");
    return;
   }
   await kanbanMcp(req,res);
  });
  tlsMcp.on("error",()=>console.warn("[kanban-mcp] TLS listener unavailable"));
  tlsMcp.listen(8444,HOST);
 }catch{console.warn("[kanban-mcp] TLS configuration invalid");}
}
await runLiveDirectQa(process.env,projectKanban,readJson,json).catch(()=>console.warn("LIVE_QA_PORTAL=CONFIGURATION_FAILED"));
const n8n=createN8nClient({baseUrl:process.env.N8N_BASE_URL||"",apiKey:process.env.N8N_API_KEY||""});
const forjaMonitor=await createConfiguredPortalMonitor({getPortfolio:()=>github.getPortfolio(registry.projects||[],{force:false})});
const ledger=createLedger({filePath:process.env.PORTAL_LEDGER_PATH||"/data/portal-ledger.ndjson"});
// Historical lifecycle baselines are preserved in the Git repository and existing ledger.
// Current state is read exclusively from the canonical marker; no startup seed mutates history.

const agentEventProcessor=createAgentEventProcessor({ledger,kanbanEventSync});
const agentEventPoller=kanbanEventSync&&kanbanEventSyncTargets.length
 ?createAgentEventPoller({
  github,targets:kanbanEventSyncTargets,
  processEvent:(payload,source)=>agentEventProcessor.process({payload,source}),
  journal:createAgentJournal(process.env.PORTAL_AGENT_EVENT_POLL_JOURNAL_DIR||"/data/agent-event-poll-journal"),
  intervalMs:60_000,
  log:record=>console.log("[agent-event-poller] "+JSON.stringify(record))
 })
 :null;
const credentials=createCredentialCatalog({filePath:process.env.PORTAL_CREDENTIALS_PATH||"/data/credential-catalog.json"});
const runnerBridge=createRunnerBridge({token:process.env.FACTORY_RUNNER_DISPATCH_TOKEN||""});
const RUNNER_PROJECTS={
 avisaqui:{repository:"mmcromero/pager-virtual"},
 artesao_digital:{repository:"mmcromero/fabricacao_e_orcamentos"}
};
const haBridgeUrl=process.env.HA_BRIDGE_URL||"";
const n8nInternalPeer=process.env.N8N_INTERNAL_PEER||"";
let haCache=null;
const HA_CACHE_MS=30_000;
const timelineCollectionCache=new Map();
const TIMELINE_CACHE_MS=10*60_000;

if(production&&!ingressMode&&(!process.env.GITHUB_TOKEN||!process.env.PORTAL_BASIC_USER||!process.env.PORTAL_BASIC_PASSWORD))
 throw new Error("Produção standalone exige GITHUB_TOKEN, PORTAL_BASIC_USER e PORTAL_BASIC_PASSWORD.");
if(production&&!ingressMode&&process.env.PORTAL_BASIC_PASSWORD.length<16)
 throw new Error("PORTAL_BASIC_PASSWORD deve ter pelo menos 16 caracteres.");

function equal(a,b){
 const x=Buffer.from(a),y=Buffer.from(b);
 return x.length===y.length&&timingSafeEqual(x,y);
}
function authorized(req){
 if(!production||ingressMode)return true;
 const header=req.headers.authorization||"";
 if(!header.startsWith("Basic "))return false;
 try{
  const decoded=Buffer.from(header.slice(6),"base64").toString("utf8"),i=decoded.indexOf(":");
  return i>=0&&equal(decoded.slice(0,i),process.env.PORTAL_BASIC_USER)&&equal(decoded.slice(i+1),process.env.PORTAL_BASIC_PASSWORD);
 }catch{return false;}
}
function sameOrigin(req){
 const origin=req.headers.origin,host=req.headers.host;
 if(typeof origin!=="string"||typeof host!=="string")return false;
 try{return new URL(origin).host===host;}catch{return false;}
}
async function readJson(req,maxBytes=12_000){
 const chunks=[];let size=0;
 for await(const chunk of req){size+=chunk.length;if(size>maxBytes)throw Object.assign(new Error("Corpo da solicitação excede o limite permitido."),{status:413,code:"REQUEST_TOO_LARGE"});chunks.push(chunk);}
 try{return JSON.parse(Buffer.concat(chunks).toString("utf8"));}catch{throw Object.assign(new Error("JSON inválido."),{status:400,code:"INVALID_JSON"});}
}

function runnerMissionStatus(status){
 return ({RECEBIDA:"dispatched",PLANEJADA:"planning",EXECUTANDO:"planning",VALIDANDO:"planning",CONCLUIDA:"planned",PARCIAL:"partial",IMPEDIDA:"blocked",CANCELADA:"cancelled"})[status]||"planning";
}
function safeRunnerCode(error){
 const code=error?.code;
 return typeof code==="string"&&/^[a-z][a-z0-9_]{0,63}$/.test(code)?code:"runner_dispatch_failed";
}

function runnerPlanSummary(job){
 const result=job?.result;
 if(result===null||result===undefined)return {};
 if(!result||typeof result!=="object"||Array.isArray(result)||result.tests_execution_performed!==false||result.authorization_verified!==false)throw Object.assign(new Error("Resultado do Runner não comprovou modo read-only."),{code:"runner_result_not_read_only"});
 const planStatus=result.plan_status,selectedCount=result.selected_count,reusedCount=result.reused_count,omittedCount=result.omitted_count,planDigest=result.plan_digest,receiptDigest=result.receipt_digest;
 if(!["PLANNED","PARTIAL","BLOCKED_SCOPE"].includes(planStatus)||![selectedCount,reusedCount,omittedCount].every(Number.isSafeInteger)||[selectedCount,reusedCount,omittedCount].some(n=>n<0)||! /^[0-9a-f]{64}$/.test(planDigest||"")||! /^[0-9a-f]{64}$/.test(receiptDigest||""))throw Object.assign(new Error("Resumo do plano do Runner inválido."),{code:"runner_plan_summary_invalid"});
 return {planStatus,selectedCount,reusedCount,omittedCount,planDigest,receiptDigest,testsExecutionPerformed:false,authorizationVerified:false,nextRunnerAction:typeof result.next_action==="string"?result.next_action:null};
}
async function dispatchMission(mission){
 try{
  const result=await runnerBridge.submitMission({missionId:mission.id,projectId:mission.projectId,prompt:mission.prompt,createdAt:mission.createdAt});
  const job=result?.job,executionId=job?.execution_id,runnerStatus=job?.status;
  if(typeof executionId!=="string"||typeof runnerStatus!=="string")throw Object.assign(new Error("Resposta inválida do Runner."),{code:"runner_invalid_response"});
  const missionStatus=runnerMissionStatus(runnerStatus);
  const planSummary=runnerPlanSummary(job);
  await ledger.appendMissionStatus({missionId:mission.id,missionStatus,executionId,runnerStatus,...planSummary});
  return {...mission,missionStatus,executionId,runnerStatus,dispatchError:null,...planSummary};
 }catch(error){
  const code=safeRunnerCode(error);
  await ledger.appendMissionStatus({missionId:mission.id,missionStatus:"dispatch_blocked",dispatchError:code});
  return {...mission,missionStatus:"dispatch_blocked",executionId:null,runnerStatus:null,dispatchError:code};
 }
}
async function refreshMissionStatuses(missions){
 await Promise.all(missions.slice(0,5).map(async mission=>{
  if(mission.executionId){
   try{
    const result=await runnerBridge.getJob(mission.executionId),job=result?.job;
    if(!job||typeof job.status!=="string")return;
    const missionStatus=runnerMissionStatus(job.status);
    const planSummary=runnerPlanSummary(job);
    const summaryChanged=Object.entries(planSummary).some(([key,value])=>mission[key]!==value);
    if(missionStatus!==mission.missionStatus||job.status!==mission.runnerStatus||summaryChanged){
     await ledger.appendMissionStatus({missionId:mission.id,missionStatus,executionId:mission.executionId,runnerStatus:job.status,...planSummary});
    }
   }catch{}
  }else if(runnerBridge.configured&&["received","dispatch_blocked"].includes(mission.missionStatus)){
   await dispatchMission(mission);
  }
 }));
}
function securityHeaders(extra={}){
 return {
  "X-Content-Type-Options":"nosniff",
  "Referrer-Policy":"no-referrer",
  "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'",
  ...extra
 };
}
function json(res,status,body,headers={}){
 res.writeHead(status,securityHeaders({"Content-Type":"application/json; charset=utf-8","Cache-Control":"no-store",...headers}));
 res.end(JSON.stringify(body));
}
function text(res,status,body,headers={}){
 res.writeHead(status,securityHeaders({"Content-Type":"text/plain; charset=utf-8","Cache-Control":"no-store",...headers}));
 res.end(body);
}
async function getHomeAssistantApps(force=false){
 if(!haBridgeUrl)throw Object.assign(new Error("Integração Home Assistant não configurada."),{status:503,code:"SUPERVISOR_NOT_CONFIGURED"});
 if(!force&&haCache&&Date.now()-haCache.cachedAt<HA_CACHE_MS)return {...haCache.data,cache:"HIT"};
 let response;
 try{response=await fetch(new URL("/v1/inventory",haBridgeUrl),{headers:{Accept:"application/json"},signal:AbortSignal.timeout(12000)});}
 catch{throw Object.assign(new Error("Não foi possível consultar o bridge local do Supervisor."),{status:503,code:"SUPERVISOR_BRIDGE_UNAVAILABLE"});}
 const payload=await response.json().catch(()=>({}));
 if(!response.ok)throw Object.assign(new Error(payload.error?.code==="SUPERVISOR_TOKEN_UNAVAILABLE"?"Token de leitura do Supervisor indisponível.":"Supervisor indisponível para consulta."),{status:503,code:payload.error?.code||"SUPERVISOR_UNAVAILABLE"});
 const apps=(payload.apps||[]).map(app=>{
  const mapping=haMappings.get(app.slug);
  return {...app,projectId:mapping?.projectId||null,projectName:mapping?.projectName||null};
 });
 const data={source:payload.source||"Home Assistant Supervisor",checkedAt:payload.checkedAt||new Date().toISOString(),total:apps.length,updatesAvailable:apps.filter(app=>app.updateAvailable===true).length,apps,cache:"MISS"};
 haCache={cachedAt:Date.now(),data};
 return data;
}
async function serveStatic(res,pathname){
 let requested;
 try{requested=decodeURIComponent(pathname);}catch{text(res,400,"Bad request");return;}
 if(requested==="/")requested="/index.html";
 const target=path.resolve(DIST,"."+requested);
 if(!target.startsWith(DIST+path.sep)&&target!==path.join(DIST,"index.html")){text(res,400,"Bad request");return;}
 let file=target;
 try{if(!(await stat(file)).isFile())throw new Error("not a file");}
 catch{
  if(path.extname(requested)){text(res,404,"Not found");return;}
  file=path.join(DIST,"index.html");
 }
 try{
  const body=await readFile(file),ext=path.extname(file);
  const types={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".svg":"image/svg+xml",".json":"application/json; charset=utf-8",".png":"image/png",".ico":"image/x-icon",".webp":"image/webp",".jpg":"image/jpeg",".jpeg":"image/jpeg",".gif":"image/gif",".woff2":"font/woff2",".woff":"font/woff",".ttf":"font/ttf"};
  const immutable=ext!==".html";
  res.writeHead(200,securityHeaders({"Content-Type":types[ext]||"application/octet-stream","Cache-Control":immutable?"public, max-age=31536000, immutable":"no-store"}));
  res.end(body);
 }catch{text(res,503,"Portal ainda não compilado. Execute npm run build.");}
}
const server=http.createServer(async(req,res)=>{
 let requestUrl;
 try{requestUrl=new URL(req.url||"/","http://localhost");}
 catch{text(res,400,"Bad request");return;}
 const rawPath=requestUrl.pathname,peer=req.socket.remoteAddress||"";
 if(rawPath==="/healthz"&&isLoopbackPeer(peer)){text(res,200,"ok");return;}
 // This new service endpoint is not an Ingress or browser API. No forwarded peer is trusted.
 if(rawPath==="/internal/kanban-mcp"){
  if(kanbanTlsRequested||!kanbanMcp||!isKanbanMcpPeer(peer,{allowN8n:ingressMode&&process.env.PORTAL_KANBAN_MCP_ALLOW_N8N==="true",n8nPeer:n8nInternalPeer})||req.headers["x-ingress-path"]!==undefined||req.headers.origin!==undefined||requestUrl.search){text(res,404,"Not found");return;}
  await kanbanMcp(req,res);return;
 }
 // Read-only Project V2 diagnosis for the exact n8n peer and an explicit event-sync allowlist target.
 if(rawPath==="/internal/kanban-diagnostic"){
  if(req.method!=="GET"){json(res,405,{error:{code:"METHOD_NOT_ALLOWED",message:"Método não permitido."}},{Allow:"GET"});return;}
  if(!ingressMode||!isN8nPeer(peer,n8nInternalPeer)){json(res,403,{error:{code:"INTERNAL_PEER_NOT_ALLOWED",message:"Origem interna não autorizada."}});return;}
  let targets=[];
  try{targets=JSON.parse(process.env.PORTAL_KANBAN_EVENT_SYNC_TARGETS||"[]");}catch{}
  const projectId=requestUrl.searchParams.get("projectId")||"";
  if(!Array.isArray(targets)||!targets.some(target=>target&&target.projectId===projectId&&typeof target.repository==="string")){
   json(res,403,{error:{code:"PROJECT_NOT_ALLOWLISTED",message:"Projeto fora da allowlist de sincronização."}});return;
  }
  try{
   const ensure=await projectKanban.ensureBoard({projectId,refresh:true});
   const diagnosis=await projectKanban.diagnoseProjectLink({projectId});
   json(res,200,{success:true,ensure,diagnosis});
  }catch(error){
   json(res,error.status||503,{error:{code:error.code||"KANBAN_DIAGNOSTIC_FAILED",message:error.message||"Diagnóstico indisponível."}});
  }
  return;
 }
 const internalAgentEventRequest=rawPath==="/internal/agent-events"&&req.method==="POST"&&ingressMode&&isN8nPeer(peer,n8nInternalPeer);
 const internalAgentCommentsRequest=rawPath==="/internal/agent-comments"&&req.method==="GET"&&ingressMode&&isN8nPeer(peer,n8nInternalPeer);
 const internalAgentRequest=internalAgentEventRequest||internalAgentCommentsRequest;
 if(rawPath==="/internal/agent-events"||rawPath==="/internal/agent-comments"){
  const allowedMethod=rawPath==="/internal/agent-events"?"POST":"GET";
  if(req.method!==allowedMethod){json(res,405,{error:{code:"METHOD_NOT_ALLOWED",message:"Método não permitido."}},{Allow:allowedMethod});return;}
  if(!internalAgentRequest){json(res,403,{error:{code:"INTERNAL_PEER_NOT_ALLOWED",message:"Origem interna não autorizada."}});return;}
 }
 let pathname=internalAgentEventRequest?"/api/v1/agent-events":internalAgentCommentsRequest?"/api/v1/internal-agent-comments":rawPath;
 if(internalAgentRequest){
  // Dedicated internal routes: only the exact configured n8n container peer is trusted.
 }else if(ingressMode){
  if(!isIngressPeer(peer)){text(res,403,"Ingress access only");return;}
  const basePath=getIngressBasePath(req.headers["x-ingress-path"]);
  if(!basePath){text(res,403,"Valid Home Assistant Ingress session required");return;}
  pathname=stripIngressPath(rawPath,basePath);
  if(pathname===null){text(res,404,"Not found");return;}
  if(rawPath===basePath){res.writeHead(308,securityHeaders({Location:basePath+"/","Cache-Control":"no-store"}));res.end();return;}
  if(req.method!=="GET"&&req.method!=="HEAD"&&!(req.method==="POST"&&isAllowedPostPath(pathname))){text(res,405,"Method not allowed",{Allow:"GET, HEAD, POST"});return;}
 }else if(!authorized(req)){
  text(res,401,"Autenticação necessária",{"WWW-Authenticate":'Basic realm="Portal de Governança", charset="UTF-8"'});
  return;
 }
 if(pathname.startsWith("/api/")&&req.method!=="GET"&&!(req.method==="POST"&&isAllowedPostPath(pathname))){
  json(res,405,{error:{code:"METHOD_NOT_ALLOWED",message:"Método não permitido para este endpoint."}},{Allow:isAllowedPostPath(pathname)?"GET, POST":"GET"});return;
 }
 if((pathname==="/api/v1/forja-monitor"||pathname.startsWith("/api/v1/forja-monitor/"))&&req.method==="GET"){
  try{const result=await forjaMonitor(pathname,requestUrl.searchParams);json(res,result.status,result.body);}catch{json(res,503,{error:{code:"FORJA_MOCK_UNAVAILABLE",message:"Simulador indisponível."}});}return;
 }
 if(pathname==="/api/v1/tools"&&req.method==="GET"){
  if(!ingressMode){json(res,503,{error:{code:"INGRESS_REQUIRED"}});return;}
  json(res,200,{contract:"1.0",tools:toolRegistry.map(publicTool)});return;
 }
 if(pathname.startsWith("/api/v1/tools/")&&req.method==="GET"){
  if(!ingressMode){json(res,503,{error:{code:"INGRESS_REQUIRED"}});return;}
  const tool=lookupTool(pathname.slice("/api/v1/tools/".length));
  if(!tool){json(res,404,{error:{code:"TOOL_NOT_REGISTERED"}});return;}
  if(!haBridgeUrl){json(res,503,{error:{code:"TOOL_UNAVAILABLE"}});return;}
  try{
   // Loopback read bridge only; no session creation, forwarding or write access.
   const response=await fetch(new URL("/v1/tool-target/"+tool.id,haBridgeUrl),{headers:{Accept:"application/json"},redirect:"error",signal:AbortSignal.timeout(10000)});
   const target=response.ok?validateResolvedTool(tool,await response.json()):null;
   if(!target){json(res,503,{error:{code:"TOOL_UNAVAILABLE"}});return;}
   json(res,200,target);
  }catch{json(res,503,{error:{code:"TOOL_UNAVAILABLE"}});}
  return;
 }
 if(pathname==="/api/v1/projects/register"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const result=await github.registerProject(await readJson(req));json(res,201,result);}
  catch(error){json(res,error.status||502,{error:{code:error.code||"PROJECT_REGISTRATION_FAILED",message:error.message}});}
  return;
 }

 if(pathname==="/api/v1/projects/quick-register"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const result=await github.quickRegisterProject(await readJson(req));json(res,201,result);}
  catch(error){json(res,error.status||502,{error:{code:error.code||"PROJECT_QUICK_REGISTRATION_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/projects/unregister"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const result=await github.unregisterProject(await readJson(req));json(res,200,result);}
  catch(error){json(res,error.status||502,{error:{code:error.code||"PROJECT_UNREGISTRATION_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/kanban/diagnostic"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const input=await readJson(req,10000);json(res,200,await projectKanban.diagnoseProjectLink({projectId:input?.projectId||""}));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_DIAGNOSTIC_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban/ensure"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const input=await readJson(req,10000);json(res,200,await projectKanban.ensureBoard({projectId:input?.projectId||"",refresh:input?.refresh===true}));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_SETUP_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban"&&req.method==="GET"){
  try{if(requestUrl.searchParams.get("refresh")==="1")projectKanban.invalidateCache();json(res,200,await projectKanban.getBoard({projectId:requestUrl.searchParams.get("project")||"",boardId:requestUrl.searchParams.get("board")||null}));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_UNAVAILABLE",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban/card"&&req.method==="GET"){
  try{json(res,200,await projectKanban.getCard({projectId:requestUrl.searchParams.get("project")||"",boardId:requestUrl.searchParams.get("board")||"",itemId:requestUrl.searchParams.get("item")||""}));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_CARD_UNAVAILABLE",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban/move"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{json(res,200,await projectKanban.moveCard(await readJson(req,30000)));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_MOVE_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban/columns"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{json(res,200,await projectKanban.updateColumns(await readJson(req,30000)));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_COLUMNS_UPDATE_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban/reorder"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{json(res,200,await projectKanban.reorderCard(await readJson(req,30000)));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_REORDER_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/kanban/cards"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{json(res,201,await projectKanban.createCard(await readJson(req,30000)));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"KANBAN_CARD_CREATE_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/portfolio/summaries"&&req.method==="GET"){
  try{json(res,200,{...await ledger.listProjectSummaries(),serverNow:new Date().toISOString(),timeZone:"America/Sao_Paulo"});}
  catch(error){json(res,error.status||503,{error:{code:error.code||"PORTFOLIO_SUMMARIES_UNAVAILABLE",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/timeline"&&req.method==="GET"){
  try{const projectId=requestUrl.searchParams.get("project")||"";if(typeof projectId!=="string"||!projectId.trim()||projectId.length>120||/[\\u0000-\\u001f]/.test(projectId)){json(res,400,{error:{code:"INVALID_PROJECT_ID",message:"Informe um ID de projeto válido."}});return;}json(res,200,{...await ledger.listTimelineEvents({projectId,limit:2000}),serverNow:new Date().toISOString(),timeZone:"America/Sao_Paulo"});}
  catch(error){json(res,error.status||503,{error:{code:error.code||"TIMELINE_UNAVAILABLE",message:error.message}});}return;
 }
 if(pathname==="/api/v1/timeline/collect"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem não autorizada."}});return;}
  try{
   const projectId=requestUrl.searchParams.get("project")||"";
   const force=requestUrl.searchParams.get("force")==="1";
   const cached=timelineCollectionCache.get(projectId);
   if(!force&&cached&&Date.now()-cached.cachedAt<TIMELINE_CACHE_MS){json(res,200,{...await ledger.listTimelineEvents({projectId,limit:2000}),serverNow:new Date().toISOString(),timeZone:"America/Sao_Paulo",collection:cached.collection});return;}
   const portfolio=await github.getPortfolio(registry.projects||[],{force:false});
   const project=portfolio.projects.find(p=>p.id===projectId);
   if(!project){json(res,404,{error:{code:"PROJECT_NOT_FOUND",message:"Projeto não encontrado no portfólio atual."}});return;}
   const existingTimeline=await ledger.listTimelineEvents({projectId,limit:2000}),sinceByRepo={};
   for(const event of existingTimeline.events){if(event.category==="collection_cursor"&&event.repository&&(!sinceByRepo[event.repository]||Date.parse(event.occurredAt)>Date.parse(sinceByRepo[event.repository])))sinceByRepo[event.repository]=event.occurredAt;}
   const collected=await github.getProjectHistory([project],{sinceByRepo});
   const appended=await ledger.appendMany(collected.events.map(event=>({type:"timeline_event",eventId:event.eventId,occurredAt:event.occurredAt,confidence:event.confidence,category:event.category,sourceName:event.sourceName,title:event.title,summary:event.summary,projectId:event.projectId,repository:event.repository,sha:event.sha||"",origin:"GitHubHistoryCollector",sourceUrl:event.sourceUrl||"",activeDays:event.activeDays})));
   const added=appended.length;
   const result=await ledger.listTimelineEvents({projectId,limit:2000});
   const collection={checkedAt:collected.checkedAt,discovered:collected.events.length,added,projectCount:collected.projectCount};
   timelineCollectionCache.set(projectId,{cachedAt:Date.now(),collection});
   json(res,200,{...result,serverNow:new Date().toISOString(),timeZone:"America/Sao_Paulo",collection});
  }catch(error){json(res,error.status||502,{error:{code:error.code||"TIMELINE_COLLECTION_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/timeline/end"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem não autorizada."}});return;}
  try{
   const body=await readJson(req,2000),projectId=typeof body?.projectId==="string"?body.projectId:"";
   if(typeof projectId!=="string"||!projectId.trim()||projectId.length>120||/[\u0000-\u001f]/.test(projectId)){json(res,400,{error:{code:"INVALID_PROJECT_ID",message:"Informe um ID de projeto válido."}});return;}
   const portfolio=await github.getPortfolio(registry.projects||[],{force:false}),project=portfolio.projects.find(p=>p.id===projectId);
   if(!project){json(res,404,{error:{code:"PROJECT_NOT_FOUND",message:"Projeto não encontrado no portfólio atual."}});return;}
   const eventId="owner:project_end:"+projectId;
   if(await ledger.hasEvent(eventId)||await ledger.hasEvent("owner:project_cancelled:"+projectId)){json(res,409,{error:{code:"PROJECT_ALREADY_TERMINAL",message:"Este projeto já possui encerramento ou cancelamento registrado."}});return;}
   const canonical=await github.writeProjectLifecycle(projectId,{productStatus:"finished",deliveryPhase:"complete",summary:"Encerramento declarado pelo proprietário no Portal de Governança.",sourceUrl:"https://github.com/"+project.repositories[0].fullName,observedAt:new Date().toISOString(),responsible:"Proprietário (Portal autenticado)"});
   await ledger.append({type:"timeline_event",eventId,occurredAt:new Date().toISOString(),confidence:"confirmed",category:"project_end",sourceName:"Decisão registrada no Portal",title:"Projeto encerrado",summary:"Encerramento declarado pelo proprietário no Portal de Governança.",projectId,origin:"OwnerTimelineAction"});
   timelineCollectionCache.delete(projectId);
   json(res,201,{...await ledger.listTimelineEvents({projectId,limit:2000}),serverNow:new Date().toISOString(),timeZone:"America/Sao_Paulo"});
  }catch(error){json(res,error.status||503,{error:{code:error.code||"TIMELINE_END_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/timeline/cancel"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem não autorizada."}});return;}
  try{
   const body=await readJson(req,2000),projectId=typeof body?.projectId==="string"?body.projectId:"";
   if(!projectId.trim()||projectId.length>120||/[\\u0000-\\u001f]/.test(projectId)){json(res,400,{error:{code:"INVALID_PROJECT_ID",message:"Informe um ID de projeto válido."}});return;}
   const portfolio=await github.getPortfolio(registry.projects||[],{force:false}),project=portfolio.projects.find(p=>p.id===projectId);
   if(!project){json(res,404,{error:{code:"PROJECT_NOT_FOUND",message:"Projeto não encontrado no portfólio atual."}});return;}
   if(await ledger.hasEvent("owner:project_end:"+projectId)||await ledger.hasEvent("owner:project_cancelled:"+projectId)){json(res,409,{error:{code:"PROJECT_ALREADY_TERMINAL",message:"Este projeto já possui encerramento ou cancelamento registrado."}});return;}
   const eventId="owner:project_cancelled:"+projectId;
   const canonical=await github.writeProjectLifecycle(projectId,{productStatus:"cancelled",deliveryPhase:"paused",summary:"Cancelamento declarado explicitamente pelo proprietário no Portal de Governança.",sourceUrl:"https://github.com/"+project.repositories[0].fullName,observedAt:new Date().toISOString(),responsible:"Proprietário (Portal autenticado)"});
   await ledger.append({type:"timeline_event",eventId,occurredAt:new Date().toISOString(),confidence:"confirmed",category:"project_cancelled",sourceName:"Decisão registrada no Portal",title:"Projeto cancelado",summary:"Cancelamento declarado explicitamente pelo proprietário no Portal de Governança.",projectId,origin:"OwnerTimelineAction"});
   timelineCollectionCache.delete(projectId);
   json(res,201,{...await ledger.listTimelineEvents({projectId,limit:2000}),serverNow:new Date().toISOString(),timeZone:"America/Sao_Paulo"});
  }catch(error){json(res,error.status||503,{error:{code:error.code||"TIMELINE_CANCEL_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/records"&&req.method==="GET"){
  const projectId=requestUrl.searchParams.get("project");
  if(projectId&&!/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId)){json(res,400,{error:{code:"INVALID_PROJECT_FILTER",message:"Filtro de projeto inválido."}});return;}
  try{json(res,200,await ledger.list({projectId}));}catch(error){json(res,error.status||503,{error:{code:error.code||"LEDGER_UNAVAILABLE",message:error.message}});}return;
 }
 if(pathname==="/api/v1/credentials/admin"&&req.method==="POST"){
  if(!credentialAdmin){json(res,404,{error:{code:"ADMIN_DISABLED"}});return;}
  if(!sameOrigin(req)||!(ingressMode?isIngressPeer(peer):isLoopbackPeer(peer))){
   json(res,403,{error:{code:"ADMIN_FORBIDDEN"}});return;
  }
  try{
   const result=await credentialAdmin(await readJson(req,4096));
   json(res,result.status,result.data??{error:{code:result.error}});
  }catch{json(res,503,{error:{code:"ADMIN_UNAVAILABLE_RECONCILE"}});}
  return;
 }
 if(pathname==="/api/v1/credentials/external-profiles"&&req.method==="POST"){
  if(!externalProfileAdmin){json(res,404,{error:{code:"ADMIN_DISABLED"}});return;}
  const principal=ownerPrincipal(req,ingressMode);
  if(!principal){json(res,403,{error:{code:"ADMIN_FORBIDDEN"}});return;}
  try{
   const input=externalProfileRequest(await readJson(req,54000),principal);
   if(!input){json(res,400,{error:{code:"ADMIN_REQUEST_INVALID"}});return;}
   const result=await externalProfileAdmin(input);
   json(res,result.status,result.status===200?externalProfileReceipt(input.operation,result.data):{error:{code:result.error}});
  }catch{json(res,503,{error:{code:"ADMIN_UNAVAILABLE_RECONCILE"}});}
  return;
 }
 if(pathname==="/api/v1/credentials/kanban-manual"&&req.method==="POST"){
  res.setHeader("Cache-Control","no-store");
  let body=null,payload=null;
  if(!sameOrigin(req)){
   console.warn("[kanban-credential-intake] "+JSON.stringify({event:"failed",stage:"origin",code:"ORIGIN_NOT_ALLOWED",status:403}));
   json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",stage:"origin",message:"Origem da solicitação não autorizada."}});
   return;
  }
  const principal=ownerPrincipal(req,ingressMode);
  if(!principal){
   console.warn("[kanban-credential-intake] "+JSON.stringify({event:"failed",stage:"owner_session",code:"ADMIN_FORBIDDEN",status:403}));
   json(res,403,{error:{code:"ADMIN_FORBIDDEN",stage:"owner_session",message:"Sessão administrativa não autorizada."}});
   return;
  }
  if(typeof externalProfileAdmin?.ownerInventory!=="function"){
   console.warn("[kanban-credential-intake] "+JSON.stringify({event:"failed",stage:"transport",code:"OPENBAO_OWNER_INTAKE_UNAVAILABLE",status:503}));
   json(res,503,{error:{code:"OPENBAO_OWNER_INTAKE_UNAVAILABLE",stage:"transport",message:"A entrada segura do OpenBao ainda não está habilitada."}});
   return;
  }
  try{
   body=await readJson(req,12000);
   payload=validateKanbanCredentialRequest(body);
   if(!payload)throw Object.assign(new Error("O PAT ou a validade informada não passou na validação."),{status:400,code:"KANBAN_CREDENTIAL_INPUT_INVALID",stage:"validation"});
   const result=await persistKanbanCredential({
    catalog:credentials,ownerInventory:externalProfileAdmin.ownerInventory,principal,payload,
    onDiagnostic:record=>console.log("[kanban-credential-intake] "+JSON.stringify(record))
   });
   json(res,result.alreadyStored?200:201,result);
  }catch(error){
   const status=Number.isInteger(error?.status)?error.status:503;
   const code=typeof error?.code==="string"?error.code:"KANBAN_CREDENTIAL_STORE_FAILED";
   const stage=typeof error?.stage==="string"?error.stage:"request";
   if(!error?.diagnosticLogged)console.warn("[kanban-credential-intake] "+JSON.stringify({event:"failed",stage,code,status}));
   json(res,status,{error:{code,stage,message:typeof error?.message==="string"?error.message:"Não foi possível confirmar a gravação. Atualize o estado antes de tentar novamente."}});
  }finally{
   if(payload)payload.value="";
   if(body&&typeof body==="object")body.value="";
  }
  return;
 }
 if(pathname==="/api/v1/credentials"&&req.method==="GET"){
  res.setHeader("Cache-Control","no-store");
  const projectId=requestUrl.searchParams.get("project")||null;
  if(projectId&&!/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId)){json(res,400,{error:{code:"INVALID_PROJECT_FILTER",message:"Filtro de projeto inválido."}});return;}
  try{
   let kanbanManualVaultEnabled=false,kanbanVaultItems=[],ownerInventoryItems=[];
   let ownerInventoryStatus={state:externalProfileAdmin?"unavailable":"disabled",write_enabled:false};
   const principal=ownerPrincipal(req,ingressMode,{allowMissingOrigin:true});
   if(principal&&typeof externalProfileAdmin?.ownerInventory==="function"){
    try{
     const inventory=await externalProfileAdmin.ownerInventory({operation:"inventory_list",principal});
     if(inventory.status===200&&Array.isArray(inventory.data?.credentials)){
      ownerInventoryItems=inventory.data.credentials;
      const writeEnabled=inventory.data.write_enabled===true;
      const riskState=typeof inventory.data.risk_state==="string"?inventory.data.risk_state:"MONITOR_UNAVAILABLE";
      ownerInventoryStatus={state:writeEnabled?"ready":"unavailable",write_enabled:writeEnabled,risk_state:riskState};
      kanbanManualVaultEnabled=writeEnabled;
      kanbanVaultItems=kanbanInventoryItems(ownerInventoryItems);
     }else ownerInventoryStatus={state:"unavailable",write_enabled:false};
    }catch{ownerInventoryStatus={state:"unavailable",write_enabled:false};}
   }
   const catalog=await credentials.list({projectId,status:requestUrl.searchParams.get("status")||null,type:requestUrl.searchParams.get("type")||null,q:requestUrl.searchParams.get("q")||""});
   const items=catalog.items.map(item=>{
    const stored=ownerInventoryItems.find(row=>row?.id===item.vaultItemId);
    const vaultState=stored?.state==="stored"?"stored":stored?.state==="unavailable"?"unconfirmed":stored?.state==="empty"?"pending":item.vaultState;
    return {...item,vaultState};
   });
   json(res,200,{...catalog,items,adminEnabled:Boolean(credentialAdmin),externalProfilesEnabled:ingressMode&&Boolean(externalProfileAdmin),
    ownerInventoryEnabled:ownerInventoryStatus.state==="ready",ownerInventoryStatus,ownerInventoryItems,
    kanbanManualVaultEnabled,kanbanVaultItems});
  }
  catch(error){json(res,error.status||503,{error:{code:error.code||"CREDENTIAL_CATALOG_UNAVAILABLE",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/credentials/store"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  const principal=ownerPrincipal(req,ingressMode);
  if(!principal){json(res,403,{error:{code:"ADMIN_FORBIDDEN"}});return;}
  let body=null;
  try{
   body=await readJson(req,20_000);
   if(!body||typeof body!=="object"||Array.isArray(body)||Object.keys(body).sort().join(",")!=="input,secret"||!body.input||typeof body.input!=="object"||typeof body.secret!=="string"){
    json(res,400,{error:{code:"CREDENTIAL_STORE_REQUEST_INVALID",message:"Solicitação de armazenamento inválida."}});return;
   }
   const result=await storeOwnerCredential({catalog:credentials,externalProfileAdmin,principal,input:body.input,secret:body.secret});
   res.setHeader("Cache-Control","no-store");
   json(res,result.action==="created"?201:200,result);
  }catch(error){
   res.setHeader("Cache-Control","no-store");
   json(res,error.status||503,{error:{code:error.code||"CREDENTIAL_STORE_FAILED",message:error.message||"Falha ao armazenar credencial no OpenBao."}});
  }finally{if(body&&typeof body==="object")body.secret="";}
  return;
 }
 if(pathname==="/api/v1/credentials"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const result=await credentials.save(await readJson(req,20_000));json(res,result.action==="created"?201:200,result);}
  catch(error){json(res,error.status||400,{error:{code:error.code||"CREDENTIAL_SAVE_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/credentials/status"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem da solicitação não autorizada."}});return;}
  try{const body=await readJson(req,4_000);json(res,200,await credentials.setStatus(body?.id,body?.status));}
  catch(error){json(res,error.status||400,{error:{code:error.code||"CREDENTIAL_STATUS_UPDATE_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/missions"&&req.method==="GET"){
  const projectId=requestUrl.searchParams.get("project");
  if(projectId&&!/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId)){json(res,400,{error:{code:"INVALID_PROJECT_FILTER",message:"Filtro de projeto inválido."}});return;}
  try{
   const current=await ledger.listMissions({projectId,limit:100});
   await refreshMissionStatuses(current.missions);
   json(res,200,await ledger.listMissions({projectId,limit:100}));
  }catch(error){json(res,error.status||503,{error:{code:error.code||"MISSIONS_UNAVAILABLE",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/missions"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem não autorizada."}});return;}
  let body;
  try{body=await readJson(req,40_000);}catch(error){json(res,error.status||400,{error:{code:error.code||"INVALID_JSON",message:error.message}});return;}
  if(!body||typeof body!=="object"||Array.isArray(body)||typeof body.prompt!=="string"||typeof body.projectId!=="string"||!RUNNER_PROJECTS[body.projectId]){
   json(res,400,{error:{code:"INVALID_MISSION_PAYLOAD",message:"Informe o prompt completo e selecione um projeto compatível com o planejamento read-only."}});return;
  }
  const project=RUNNER_PROJECTS[body.projectId];
  if(body.repository&&body.repository!==project.repository){
   json(res,400,{error:{code:"PROJECT_REPOSITORY_MISMATCH",message:"O repositório não corresponde ao perfil aprovado do Runner."}});return;
  }
  try{
   const row=await ledger.append({
    type:"mission",
    title:"Missão recebida",
    summary:"Prompt integral preservado no Portal. O Runner recebe somente o primeiro trecho limitado a 900 caracteres e o digest SHA-256 para planejamento read-only.",
    prompt:body.prompt,
    projectId:body.projectId,
    repository:project.repository,
    origin:"PortalMissionIntake"
   });
   const mission=await dispatchMission(row);
   const dispatch=mission.executionId?{status:"dispatched",executionId:mission.executionId,runnerStatus:mission.runnerStatus}:{status:"blocked",code:mission.dispatchError};
   json(res,202,{mission,dispatch});
  }catch(error){json(res,error.status||503,{error:{code:error.code||"MISSION_DISPATCH_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/records"&&req.method==="POST"){
  if(!sameOrigin(req)){json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem não autorizada."}});return;}
  try{
   const input=await readJson(req);
   if(input?.type==="project_lifecycle"){
    // Only actual, opted-in projects in the current discovery may receive an
    // owner lifecycle decision. Use the existing authenticated ingress/origin.
    const portfolio=await github.getPortfolio(registry.projects||[],{force:false});
    const project=portfolio.projects?.find(p=>p.id===input.projectId);
    if(!project)throw Object.assign(new Error("Projeto não identificado no Portfólio."),{status:400,code:"INVALID_PROJECT_ID"});
    input.origin="OwnerLifecycleAction";
    // Validate the existing ledger contract before touching Git. Only mirror after exact readback.
    validateRecord(input);
    if(await ledger.hasEvent("owner:project_end:"+input.projectId)||await ledger.hasEvent("owner:project_cancelled:"+input.projectId))throw Object.assign(new Error("Projeto encerrado ou cancelado no histórico existente."),{status:409,code:"PROJECT_ALREADY_TERMINAL"});
    const canonical=await github.writeProjectLifecycle(input.projectId,input);
    try{const row=await ledger.append({...input,repository:canonical.repository,sha:canonical.sha});json(res,201,{record:row,canonical});}
    catch{json(res,201,{record:null,canonical,historyWarning:"JSON confirmado no Git; o espelho do histórico não pôde ser gravado. Não repita a decisão."});}
    return;
   }
   const row=await ledger.append(input);json(res,201,{record:row});
  }
  catch(error){json(res,error.status||503,{error:{code:error.code||"LEDGER_WRITE_FAILED",message:error.message}});}return;
 }
 if(pathname==="/api/v1/internal-agent-comments"&&req.method==="GET"){
  const since=requestUrl.searchParams.get("since")||undefined;
  try{
   const result=await github.getRecentAgentComments({since});
   const filtered=await filterUnrecordedAgentEvents(result.events,ledger);
   json(res,200,{...result,events:filtered.events,eventCount:filtered.events.length,alreadyRecorded:filtered.alreadyRecorded});
  }catch(error){json(res,error.status||502,{error:{code:error.code||"GITHUB_AGENT_COMMENTS_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/agent-events"&&req.method==="GET"){
  const projectId=requestUrl.searchParams.get("project")||undefined;
  const agentId=requestUrl.searchParams.get("agent")||undefined;
  const limit=Math.min(Math.max(1,Number(requestUrl.searchParams.get("limit")||50)),500);
  try{json(res,200,await ledger.listEvents({projectId,agentId,limit}));}
  catch(error){json(res,error.status||503,{error:{code:error.code||"AGENT_EVENTS_UNAVAILABLE",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/agent-events"&&req.method==="POST"){
  if(!internalAgentEventRequest&&!sameOrigin(req)&&!isLoopbackPeer(peer)&&!(ingressMode&&isIngressPeer(peer))){
   json(res,403,{error:{code:"ORIGIN_NOT_ALLOWED",message:"Origem não autorizada."}});return;
  }
  let body;
  try{body=await readJson(req);}catch(error){json(res,error.status||400,{error:{code:error.code||"INVALID_JSON",message:error.message}});return;}
  if(!body||typeof body!=="object"||Array.isArray(body)){
   json(res,400,{error:{code:"INVALID_PAYLOAD",message:"Payload inválido."}});return;
  }
  const envelope=internalAgentEventRequest&&body.payload&&typeof body.payload==="object"&&!Array.isArray(body.payload);
  const payload=envelope?body.payload:body;
  let eventSource=null;
  if(envelope){
   try{eventSource=validateAgentEventSource(body.source);}
   catch{json(res,400,{error:{code:"INVALID_AGENT_EVENT_SOURCE",message:"Contexto de origem do evento inválido."}});return;}
  }
  try{
    const result=await agentEventProcessor.process({payload,source:eventSource});
    if(result.status==="duplicate"){
     json(res,409,{error:{code:"DUPLICATE_EVENT",message:"Evento com event_id já registrado anteriormente."}});
     return;
    }
    if(result.status==="indeterminate"){
     json(res,503,{error:{code:"KANBAN_EVENT_SYNC_INDETERMINATE",message:"A movimentação não pôde ser confirmada; o evento será reprocessado."}});
     return;
    }
    json(res,201,{success:true,event:result.event});
   }catch(error){
    json(res,error.status||400,{error:{code:error.code||"AGENT_EVENT_SAVE_FAILED",message:error.message}});
   }
   return;
 }
 if(pathname==="/api/v1/system-status"&&req.method==="GET"){
  try{
   const agentStats=await ledger.listEvents({limit:1});
   json(res,200,{
    checkedAt:new Date().toISOString(),
    github:{configured:Boolean(process.env.GITHUB_TOKEN),registrationConfigured:Boolean(process.env.GITHUB_WRITE_TOKEN),status:process.env.GITHUB_TOKEN?"connected":"not_configured"},
    homeAssistant:{bridgeConfigured:Boolean(haBridgeUrl),status:haBridgeUrl?"connected":"not_configured"},
    n8n:{configured:n8n.configured,status:n8n.configured?"connected":"not_configured"},
    agentProtocol:{status:"active",totalEvents:agentStats.total,lastEventAt:agentStats.lastUpdated}
   });
  }catch(error){
   json(res,500,{error:{code:"SYSTEM_STATUS_FAILED",message:error.message}});
  }
  return;
 }
 if(pathname==="/api/v1/repositories"&&req.method==="GET"){
  try{json(res,200,await github.getRepositoryCatalog({force:requestUrl.searchParams.get("refresh")==="1"}));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"REPOSITORY_CATALOG_UNAVAILABLE",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/home-assistant/apps"&&req.method==="GET"){
  try{json(res,200,await getHomeAssistantApps(requestUrl.searchParams.get("refresh")==="1"));}
  catch(error){json(res,error.status||503,{error:{code:error.code||"SUPERVISOR_UNAVAILABLE",message:error.message},source:"Home Assistant Supervisor",checkedAt:new Date().toISOString()});}
  return;
 }
 if(pathname==="/api/v1/n8n/overview"&&req.method==="GET"){
  if(!n8n.configured){json(res,200,{status:"not_configured",source:"n8n Public API",checkedAt:new Date().toISOString(),workflows:[],executions:[]});return;}
  try{json(res,200,{status:"ok",...await n8n.getOverview(requestUrl.searchParams.get("refresh")==="1")});}
  catch(error){json(res,error.status||503,{status:"unavailable",error:{code:error.code||"N8N_UNAVAILABLE",message:error.message},source:"n8n Public API",checkedAt:new Date().toISOString()});}
  return;
 }
 if(pathname==="/api/health"){
  json(res,200,{status:"ok",checkedAt:new Date().toISOString(),github:{configured:Boolean(process.env.GITHUB_TOKEN),access:"read-only",registrationConfigured:Boolean(process.env.GITHUB_WRITE_TOKEN)},homeAssistant:{bridgeConfigured:Boolean(haBridgeUrl),access:"read-only-default-role"},mode:ingressMode?"home-assistant-ingress":production?"production":"development"});return;
 }
 if(pathname==="/api/v1/portfolio/repository-snapshot"&&req.method==="GET"){
  try{json(res,200,await github.getRepositorySnapshot(requestUrl.searchParams.get("repository")||""));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"REPOSITORY_SNAPSHOT_FAILED",message:error.message}});}
  return;
 }
 if(pathname==="/api/v1/projects/open-issues"&&req.method==="GET"){
  const projectId=requestUrl.searchParams.get("project")||"";
  if(!projectId.trim()||projectId.length>120||Array.from(projectId).some(character=>character.charCodeAt(0)<32)){
   json(res,400,{error:{code:"INVALID_PROJECT_ID",message:"Informe um ID de projeto válido."}});return;
  }
  try{
   const portfolio=await github.getPortfolio(registry.projects,{force:false});
   const project=portfolio.projects.find(item=>item.id===projectId);
   if(!project){json(res,404,{error:{code:"PROJECT_NOT_FOUND",message:"Projeto não encontrado no portfólio atual."}});return;}
   const repositories=await github.getProjectOpenIssues(project.repositories.slice(0,12));
   json(res,200,{projectId,checkedAt:new Date().toISOString(),repositories});
  }catch(error){const retry=Number.isSafeInteger(error.retryAfterSeconds)&&error.retryAfterSeconds>0?error.retryAfterSeconds:null;json(res,error.status||502,{error:{code:error.code||"PROJECT_OPEN_ISSUES_FAILED",message:error.message,...(retry?{retryAfterSeconds:retry,retryAt:error.retryAt}:{})}},retry?{"Retry-After":String(retry)}:{});}
  return;
 }
 const logoPath=/^\/api\/v1\/portfolio\/logos\/([a-z0-9][a-z0-9_-]{0,119})\.png$/i.exec(pathname);
 if(logoPath&&req.method==="GET"){
  let logo=null;
  try{logo=await github.getProjectLogo(logoPath[1]);}catch{}
  if(!logo){text(res,404,"Not found",{"Cache-Control":"private, max-age=30"});return;}
  res.writeHead(200,securityHeaders({"Content-Type":"image/png","Content-Length":logo.length,"Cache-Control":"private, max-age=60","X-Content-Type-Options":"nosniff"}));
  res.end(logo);return;
 }
 if(pathname==="/api/v1/portfolio"){
  try{json(res,200,await github.getPortfolio(registry.projects,{force:requestUrl.searchParams.get("refresh")==="1"}));}
  catch(error){json(res,error.status||502,{error:{code:error.code||"PORTFOLIO_UNAVAILABLE",message:error.message},source:"GitHub REST API",checkedAt:new Date().toISOString()});}
  return;
 }
 if(pathname.startsWith("/api/")){json(res,404,{error:{code:"NOT_FOUND",message:"Endpoint não encontrado."}});return;}
 if(req.method!=="GET"&&req.method!=="HEAD"){text(res,405,"Method not allowed",{Allow:"GET, HEAD"});return;}
 await serveStatic(res,pathname);
});
server.listen(PORT,HOST,()=>{
 process.stdout.write("Portal ouvindo em "+HOST+":"+server.address().port+" ("+(ingressMode?"Home Assistant Ingress":production?"produção":"desenvolvimento")+")\n");
 if(agentEventPoller)agentEventPoller.start();
});
