import {createHash,randomUUID} from "node:crypto";
import {constants} from "node:fs";
import {mkdir,open,readFile,lstat} from "node:fs/promises";
import path from "node:path";
const APPEND_FLAGS = constants.O_WRONLY | constants.O_CREAT | constants.O_APPEND | (constants.O_NOFOLLOW ?? 0);
function sameProjectId(left,right){if(left===right)return true;const legacy=new Set(["artesao-digital","artesao_digital"]);return legacy.has(left)&&legacy.has(right);}
function projectSummaryKey(value){return value==="artesao_digital"?"artesao-digital":value;}
const KANBAN_SYNC_STATUSES=new Set(["not_requested","disabled","skipped","blocked","confirmed","already_in_target"]);
const GENESIS="0".repeat(64),TYPES=new Set(["homologation","evidence","decision","agent_event","mission","mission_status","timeline_event","project_lifecycle"]),STATUSES=new Set(["PASS","FAIL","NAO_EXECUTADO","NAO_VERIFICADO","BLOQUEADO","INDISPONIVEL"]),MISSION_STATUSES=new Set(["received","dispatched","planning","planned","partial","blocked","cancelled","dispatch_blocked"]),PLAN_STATUSES=new Set(["PLANNED","PARTIAL","BLOCKED_SCOPE"]),UUID_RE=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/,MAX_FILE=5*1024*1024,MAX_RECORD=40000;
const text=(v,n)=>typeof v==="string"?v.trim().slice(0,n):"";
const digest=v=>createHash("sha256").update(JSON.stringify(v)).digest("hex");
export function validate(v){
 if(!v||typeof v!=="object"||Array.isArray(v))throw Object.assign(new Error("Registro inválido."),{status:400,code:"INVALID_RECORD"});
 const type=text(v.type,32),status=text(v.status,32);
 if(!TYPES.has(type))throw Object.assign(new Error("Tipo inválido."),{status:400,code:"INVALID_TYPE"});
 if(type==="homologation"&&!STATUSES.has(status))throw Object.assign(new Error("Estado inválido."),{status:400,code:"INVALID_STATUS"});
 const isLifecycle=type==="project_lifecycle";
 const productStatus=isLifecycle?text(v.productStatus,32)||null:null,deliveryPhase=isLifecycle?text(v.deliveryPhase,32)||null:null;
 const observedAt=isLifecycle?text(v.observedAt,40):null;
 if(isLifecycle){
  const states=new Set(["development","homologation","operation","paused","discontinued","unknown"]);
  const phases=new Set(["development","testing","homologation","maintenance","paused","complete","unknown"]);
  if((productStatus===null&&deliveryPhase===null)||(productStatus!==null&&!states.has(productStatus))||(deliveryPhase!==null&&!phases.has(deliveryPhase))||typeof v.projectId!=="string"||!v.projectId.trim()||v.projectId.length>64||/[\x00-\x1f]/.test(v.projectId)||!text(v.responsible,80)||!text(v.sourceUrl,500)||!Number.isFinite(Date.parse(observedAt))||Date.parse(observedAt)>Date.now()+300000)
   throw Object.assign(new Error("Informe projeto, estado do produto, fase, responsável, data e fonte da evidência."),{status:400,code:"INVALID_PROJECT_LIFECYCLE"});
  if(productStatus==="operation"&&!text(v.environment,80))
   throw Object.assign(new Error("Operação exige o ambiente realmente verificado."),{status:400,code:"PROJECT_OPERATION_EVIDENCE_REQUIRED"});
  if((productStatus==="paused"||productStatus==="discontinued")&&!["paused","complete"].includes(deliveryPhase))
   throw Object.assign(new Error("A fase deve refletir a pausa ou descontinuação."),{status:400,code:"INVALID_PROJECT_LIFECYCLE_PHASE"});
 }
 const title=text(v.title,160),summary=text(v.summary,2000);if(!title||!summary)throw Object.assign(new Error("Título e descrição são obrigatórios."),{status:400,code:"REQUIRED_FIELDS"});
 const prompt=type==="mission"&&typeof v.prompt==="string"?v.prompt.trim():"";
 if(type==="mission"&&(prompt.length<30||prompt.length>8000))throw Object.assign(new Error("O prompt da missão deve ter entre 30 e 8.000 caracteres."),{status:400,code:"INVALID_MISSION_PROMPT"});
 if(type==="mission"&&/(?:Bearer\s+\S{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})/i.test(prompt))throw Object.assign(new Error("O prompt parece conter uma credencial. Remova o segredo antes de cadastrar."),{status:400,code:"SECRET_PATTERN_REJECTED"});
 const timelineEventId=type==="timeline_event"?text(v.eventId,200):null;
 const occurredAt=type==="timeline_event"?text(v.occurredAt,40):null;
 const confidence=type==="timeline_event"?text(v.confidence,16):null;
 const category=type==="timeline_event"?text(v.category,32):null;
 const sourceName=type==="timeline_event"?text(v.sourceName,80):null;
 const activeDays=type==="timeline_event"&&Number.isSafeInteger(v.activeDays)?v.activeDays:null;
 if(type==="timeline_event"&&(!timelineEventId||!occurredAt||!Number.isFinite(Date.parse(occurredAt))||!["confirmed","estimated","unknown"].includes(confidence)||!category||!sourceName||(category==="activity_day"&&activeDays!==1)||(category==="activity_month"&&(!Number.isSafeInteger(activeDays)||activeDays<1||activeDays>31))))throw Object.assign(new Error("Evento de timeline inválido."),{status:400,code:"INVALID_TIMELINE_EVENT"});
 const missionId=type==="mission_status"?text(v.missionId,64):null;
 const missionStatus=type==="mission"?"received":type==="mission_status"?text(v.missionStatus,32):null;
 const executionId=type==="mission_status"?text(v.executionId,64)||null:null;
 const runnerStatus=type==="mission_status"?text(v.runnerStatus,32)||null:null;
 const dispatchError=type==="mission_status"?text(v.dispatchError,64)||null:null;
 const planStatus=type==="mission_status"?text(v.planStatus,32)||null:null;
 const selectedCount=type==="mission_status"&&v.selectedCount!==undefined?v.selectedCount:null;
 const reusedCount=type==="mission_status"&&v.reusedCount!==undefined?v.reusedCount:null;
 const omittedCount=type==="mission_status"&&v.omittedCount!==undefined?v.omittedCount:null;
 const planDigest=type==="mission_status"?text(v.planDigest,64)||null:null;
 const receiptDigest=type==="mission_status"?text(v.receiptDigest,64)||null:null;
 const testsExecutionPerformed=type==="mission_status"&&typeof v.testsExecutionPerformed==="boolean"?v.testsExecutionPerformed:null;
 const authorizationVerified=type==="mission_status"&&typeof v.authorizationVerified==="boolean"?v.authorizationVerified:null;
 const nextRunnerAction=type==="mission_status"?text(v.nextRunnerAction,80)||null:null;
 if(type==="mission_status"&&(!UUID_RE.test(missionId)||!MISSION_STATUSES.has(missionStatus)))throw Object.assign(new Error("Estado de despacho inválido."),{status:400,code:"INVALID_MISSION_STATUS"});
 if(executionId&&!UUID_RE.test(executionId))throw Object.assign(new Error("ID de execução inválido."),{status:400,code:"INVALID_EXECUTION_ID"});
 if(dispatchError&&!/^[a-z][a-z0-9_]{0,63}$/.test(dispatchError))throw Object.assign(new Error("Código de despacho inválido."),{status:400,code:"INVALID_DISPATCH_ERROR"});
 if(planStatus){
  if(!PLAN_STATUSES.has(planStatus)||![selectedCount,reusedCount,omittedCount].every(Number.isSafeInteger)||[selectedCount,reusedCount,omittedCount].some(n=>n<0)||!/^([0-9a-f]{64})$/.test(planDigest||"")||!/^([0-9a-f]{64})$/.test(receiptDigest||"")||testsExecutionPerformed!==false||authorizationVerified!==false)throw Object.assign(new Error("Resumo de planejamento inválido ou não read-only."),{status:400,code:"INVALID_RUNNER_PLAN_SUMMARY"});
 }
 const syncInput=type==="agent_event"&&v.kanbanSync!==undefined?v.kanbanSync:null;
 if(syncInput!==null&&(!syncInput||typeof syncInput!=="object"||Array.isArray(syncInput)||
    !KANBAN_SYNC_STATUSES.has(syncInput.status)||
    (syncInput.reason!==undefined&&syncInput.reason!==null&&!/^[A-Z0-9_]{1,80}$/.test(syncInput.reason))||
    Object.keys(syncInput).some(k=>!["status","reason","boardId","itemId","columnId","operationId"].includes(k))))
  throw Object.assign(new Error("Estado de sincronização Kanban inválido."),{status:400,code:"INVALID_KANBAN_SYNC"});
 const sourceCommentId=type==="agent_event"&&Number.isSafeInteger(v.sourceCommentId)&&v.sourceCommentId>0?v.sourceCommentId:null;
 let sourceCommentCreatedAt=null;
 if(type==="agent_event"&&typeof v.sourceCommentCreatedAt==="string"&&v.sourceCommentCreatedAt){
  if(!Number.isFinite(Date.parse(v.sourceCommentCreatedAt)))throw Object.assign(new Error("Data do comentário de origem inválida."),{status:400,code:"INVALID_AGENT_EVENT_SOURCE_DATE"});
  sourceCommentCreatedAt=new Date(v.sourceCommentCreatedAt).toISOString();
 }
 const kanbanSync=syncInput?{
  status:syncInput.status,reason:text(syncInput.reason,80)||null,
  boardId:text(syncInput.boardId,200)||null,itemId:text(syncInput.itemId,200)||null,
  columnId:text(syncInput.columnId,200)||null,operationId:text(syncInput.operationId,100)||null
 }:null;
 const row={type,title,summary,status:type==="homologation"?status:null,projectId:text(v.projectId,type==="timeline_event"?120:64)||null,repository:text(v.repository,160)||null,sha:text(v.sha,64)||null,version:text(v.version,64)||null,environment:text(v.environment,80)||null,responsible:text(v.responsible,80)||null,origin:text(v.origin,80)||"Portal",evidenceKind:type==="evidence"?(v.evidenceKind==="real"?"real":"synthetic"):null,sourceUrl:text(v.sourceUrl,500)||null,sourceCommentId,sourceCommentCreatedAt,kanbanSync,eventId:text(v.eventId,64)||null,eventType:text(v.eventType,32)||null,agentId:text(v.agentId,80)||null,taskId:text(v.taskId,80)||null,nextAction:text(v.nextAction,500)||null,deliverables:Array.isArray(v.deliverables)?v.deliverables.map(x=>text(String(x),200)).filter(Boolean).slice(0,50):[],prompt:type==="mission"?prompt:null,missionId,missionStatus,executionId,runnerStatus,dispatchError,planStatus,selectedCount,reusedCount,omittedCount,planDigest,receiptDigest,testsExecutionPerformed,authorizationVerified,nextRunnerAction,eventId:type==="timeline_event"?timelineEventId:text(v.eventId,64)||null,occurredAt:occurredAt?new Date(occurredAt).toISOString():null,confidence,category,sourceName,activeDays};
 if(isLifecycle){row.productStatus=productStatus;row.deliveryPhase=deliveryPhase;row.observedAt=new Date(observedAt).toISOString();}
 if(row.sha&&!/^[a-f0-9]{7,64}$/i.test(row.sha))throw Object.assign(new Error("SHA inválido."),{status:400,code:"INVALID_SHA"});if(row.sourceUrl){let u;try{u=new URL(row.sourceUrl);}catch{throw Object.assign(new Error("URL de origem inválida."),{status:400,code:"INVALID_SOURCE_URL"});}if(u.protocol!=="https:"||(isLifecycle&&(u.username||u.password)))throw Object.assign(new Error("A URL de origem deve usar HTTPS."),{status:400,code:"INVALID_SOURCE_URL"});row.sourceUrl=u.toString();}return row;
}
export function createLedger({filePath="/data/portal-ledger.ndjson",now=()=>new Date().toISOString(),id=randomUUID}={}){
 let queue=Promise.resolve();
 async function ensure(){await mkdir(path.dirname(filePath),{recursive:true,mode:0o700});try{const s=await lstat(filePath);if(!s.isFile()||s.isSymbolicLink())throw new Error("Arquivo de histórico não regular.");}catch(e){if(e.code!=="ENOENT")throw e;}}
 async function read(){await ensure();let raw;try{raw=await readFile(filePath,"utf8");}catch(e){if(e.code==="ENOENT")return [] ;throw e;}if(Buffer.byteLength(raw)>MAX_FILE)throw Object.assign(new Error("Histórico excede limite de leitura."),{status:503,code:"LEDGER_TOO_LARGE"});if(!raw)return [];if(!raw.endsWith("\n"))throw Object.assign(new Error("Último registro incompleto; gravação bloqueada."),{status:503,code:"LEDGER_TORN_WRITE"});let previous=GENESIS;const rows=raw.trimEnd().split("\n").map((line,i)=>{let row;try{row=JSON.parse(line);}catch{throw Object.assign(new Error("JSON inválido na linha "+(i+1)),{status:503,code:"LEDGER_CORRUPT"});}const {hash,...payload}=row;if(row.previousHash!==previous||digest(payload)!==hash)throw Object.assign(new Error("Integridade inválida na linha "+(i+1)),{status:503,code:"LEDGER_INTEGRITY_FAILED"});previous=hash;return row;});return rows;}
 async function list({projectId=null,limit=500}={}){const rows=await read();const scoped=projectId?rows.filter(r=>sameProjectId(r.projectId,projectId)):rows;const safeLimit=Math.min(Math.max(Number(limit)||500,1),2000);return {records:scoped.slice(-safeLimit).reverse(),total:scoped.length,integrity:"valid",lastHash:rows.at(-1)?.hash||GENESIS};}
 async function listTimelineEvents({projectId,limit=1000}={}){const rows=await read();let events=rows.filter(r=>r.type==="timeline_event");if(projectId)events=events.filter(r=>sameProjectId(r.projectId,projectId));events.sort((a,b)=>Date.parse(a.occurredAt||a.createdAt)-Date.parse(b.occurredAt||b.createdAt));return {events:events.slice(-Math.min(Math.max(Number(limit)||1000,1),2000)),total:events.length,integrity:"valid",lastHash:rows.at(-1)?.hash||GENESIS};}
 async function listProjectSummaries({recordLimit=500}={}){
  const rows=await read(),categories=new Set(["project_start","first_issue","first_pull_request","project_end","project_cancelled"]),eventsByProject=Object.create(null);
  for(const row of rows){
   if(row.type!=="timeline_event"||!row.projectId||!categories.has(row.category))continue;
   const key=projectSummaryKey(row.projectId);
   (eventsByProject[key]||(eventsByProject[key]=[])).push(row);
  }
  for(const events of Object.values(eventsByProject))events.sort((a,b)=>Date.parse(a.occurredAt||a.createdAt)-Date.parse(b.occurredAt||b.createdAt));
  const homologations=rows.filter(row=>row.type==="homologation");
  const records=homologations.slice(-Math.min(Math.max(Number(recordLimit)||500,1),2000)).reverse();
  // One latest lifecycle decision per project, independent of the global
  // homologation limit. Old operational evidence cannot disappear on progress.
  const latest=new Map();
  for(const row of rows)if(row.type==="project_lifecycle"&&row.projectId){
   const key=projectSummaryKey(row.projectId);
   if(row.productStatus)latest.set(key+":product",row.id);
   if(row.deliveryPhase)latest.set(key+":phase",row.id);
  }
  const lifecycleIds=new Set(latest.values());
  const lifecycleRecords=rows.filter(row=>lifecycleIds.has(row.id)).reverse();
  return{eventsByProject,records,lifecycleRecords,totalEvents:Object.values(eventsByProject).reduce((total,events)=>total+events.length,0),totalRecords:homologations.length,integrity:"valid",lastHash:rows.at(-1)?.hash||GENESIS};
 }
 async function append(input,{baselineOnly=false}={}){const op=queue.then(async()=>{const record=validate(input),rows=await read();if(baselineOnly){if(record.type!=="project_lifecycle"||!record.productStatus||!record.deliveryPhase)throw Object.assign(new Error("Migração inválida."),{status:400,code:"INVALID_LIFECYCLE_MIGRATION"});if(rows.some(r=>sameProjectId(r.projectId,record.projectId)&&(r.type==="project_lifecycle"||(r.type==="timeline_event"&&["project_end","project_cancelled"].includes(r.category)))))return null;}else if(record.type==="project_lifecycle"&&rows.some(r=>sameProjectId(r.projectId,record.projectId)&&r.type==="timeline_event"&&["project_end","project_cancelled"].includes(r.category)))throw Object.assign(new Error("Projeto encerrado ou cancelado por decisão registrada."),{status:409,code:"PROJECT_ALREADY_TERMINAL"});if(record.type==="timeline_event"){const existing=rows.find(r=>r.type==="timeline_event"&&r.eventId===record.eventId);if(existing)return existing;}const previousHash=rows.at(-1)?.hash||GENESIS,payload={id:id(),createdAt:now(),...record,previousHash},row={...payload,hash:digest(payload)},line=JSON.stringify(row)+"\n";if(Buffer.byteLength(line)>MAX_RECORD)throw Object.assign(new Error("Registro excede limite."),{status:413,code:"RECORD_TOO_LARGE"});const h=await open(filePath,APPEND_FLAGS,0o600);try{const s=await h.stat();if(!s.isFile()||s.size+Buffer.byteLength(line)>MAX_FILE)throw Object.assign(new Error("Limite de armazenamento atingido."),{status:507,code:"LEDGER_STORAGE_LIMIT"});await h.writeFile(line,"utf8");await h.sync();}finally{await h.close();}return row;});queue=op.catch(()=>{});return op;}
 async function importLifecycleBaseline(inputs){
  if(!Array.isArray(inputs))throw Object.assign(new Error("Migração de ciclo de vida inválida."),{status:400,code:"INVALID_LIFECYCLE_MIGRATION"});
  const normalized=inputs.map(input=>validate({...input,type:"project_lifecycle",origin:"GovernancaLifecycleBaseline"}));
  const ids=new Set();
  for(const row of normalized){const key=projectSummaryKey(row.projectId);if(ids.has(key))throw Object.assign(new Error("Projeto duplicado na migração."),{status:400,code:"INVALID_LIFECYCLE_MIGRATION"});ids.add(key);}
  const imported=[];
  for(const row of normalized){const saved=await append(row,{baselineOnly:true});if(saved)imported.push(saved);}
  return imported;
 }
 async function appendMany(inputs){
  const op=queue.then(async()=>{
   if(!Array.isArray(inputs))throw Object.assign(new Error("Lote de registros inválido."),{status:400,code:"INVALID_BATCH"});
   if(!inputs.length)return[];
   const rows=await read(),existing=new Set(rows.filter(row=>row.type==="timeline_event").map(row=>row.eventId));
   let previousHash=rows.at(-1)?.hash||GENESIS,totalBytes=0;
   const pending=[];
   for(const input of inputs){
    const record=validate(input);
    if(record.type!=="timeline_event")throw Object.assign(new Error("Lotes aceitam somente eventos da timeline."),{status:400,code:"INVALID_BATCH_RECORD_TYPE"});
    if(existing.has(record.eventId))continue;
    const payload={id:id(),createdAt:now(),...record,previousHash},row={...payload,hash:digest(payload)},line=JSON.stringify(row)+"\n",size=Buffer.byteLength(line);
    if(size>MAX_RECORD)throw Object.assign(new Error("Registro excede limite."),{status:413,code:"RECORD_TOO_LARGE"});
    totalBytes+=size;
    if(totalBytes>MAX_FILE)throw Object.assign(new Error("Limite de armazenamento atingido."),{status:507,code:"LEDGER_STORAGE_LIMIT"});
    previousHash=row.hash;existing.add(record.eventId);pending.push({row,line});
   }
   if(pending.length){
    const handle=await open(filePath,APPEND_FLAGS,0o600);
    try{
     const info=await handle.stat();
     if(!info.isFile()||info.size+totalBytes>MAX_FILE)throw Object.assign(new Error("Limite de armazenamento atingido."),{status:507,code:"LEDGER_STORAGE_LIMIT"});
     await handle.writeFile(pending.map(item=>item.line).join(""),"utf8");
     await handle.sync();
    }finally{await handle.close();}
   }
   return pending.map(item=>item.row);
  });
  queue=op.catch(()=>{});return op;
 }
 async function hasEvent(eventId){if(!eventId)return false;const rows=await read();return rows.some(r=>r.eventId===eventId);}
 async function listEvents({projectId,agentId,limit=50}={}){const rows=await read();let events=rows.filter(r=>r.type==="agent_event");if(projectId)events=events.filter(r=>sameProjectId(r.projectId,projectId));if(agentId)events=events.filter(r=>r.agentId===agentId);return {events:events.slice(-limit).reverse(),total:events.length,lastUpdated:events.at(-1)?.createdAt||null};}
 async function appendMissionStatus(input){return append({type:"mission_status",title:"Status do despacho",summary:"Estado atualizado pelo adaptador autenticado do Factory Runner.",origin:"PortalRunnerBridge",...input});}
 async function listMissions({projectId=null,limit=50}={}){const rows=await read(),missions=rows.filter(r=>r.type==="mission"),latest=new Map();for(const event of rows)if(event.type==="mission_status")latest.set(event.missionId,event);const enriched=missions.map(m=>{const event=latest.get(m.id);return event?{...m,missionStatus:event.missionStatus,executionId:event.executionId||null,runnerStatus:event.runnerStatus||null,dispatchError:event.dispatchError||null,planStatus:event.planStatus||null,selectedCount:event.selectedCount??null,reusedCount:event.reusedCount??null,omittedCount:event.omittedCount??null,planDigest:event.planDigest||null,receiptDigest:event.receiptDigest||null,testsExecutionPerformed:event.testsExecutionPerformed??null,authorizationVerified:event.authorizationVerified??null,nextRunnerAction:event.nextRunnerAction||null,dispatchUpdatedAt:event.createdAt}:{...m,executionId:null,runnerStatus:null,dispatchError:null,planStatus:null,selectedCount:null,reusedCount:null,omittedCount:null,planDigest:null,receiptDigest:null,testsExecutionPerformed:null,authorizationVerified:null,nextRunnerAction:null,dispatchUpdatedAt:null};});const scoped=projectId?enriched.filter(m=>sameProjectId(m.projectId,projectId)):enriched;return {missions:scoped.slice(-limit).reverse(),total:scoped.length,lastUpdated:scoped.at(-1)?.createdAt||null};}
 return {list,append,appendMany,importLifecycleBaseline,appendMissionStatus,hasEvent,listEvents,listMissions,listTimelineEvents,listProjectSummaries};
}
