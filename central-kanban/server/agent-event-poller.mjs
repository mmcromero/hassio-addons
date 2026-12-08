import {parseAgentProtocolEvent} from "./agent-events.mjs";
const VALIDATION_ERROR_CODES=new Set([
 "INVALID_PAYLOAD","INVALID_PROTOCOL_VERSION","INVALID_EVENT_ID","INVALID_EVENT_TYPE",
 "REQUIRED_FIELDS","FIELD_TOO_LONG","INVALID_TIMESTAMP","INVALID_DELIVERABLES",
 "INVALID_NEXT_ACTION","AGENT_EVENT_SOURCE_INVALID"
]);
const errorDetails=(error,stage)=>({errorCode:error?.code||"AGENT_EVENT_POLL_FAILED",errorStage:stage,
 ...(typeof error?.syscall==="string"?{errorSyscall:error.syscall}:{}),
 ...(typeof error?.path==="string"&&error.path.startsWith("/data/")?{errorPath:error.path}:{})});
const validTarget=target=>target&&typeof target==="object"&&!Array.isArray(target)&&
 Object.keys(target).sort().join(",")==="projectId,repository"&&
 typeof target.projectId==="string"&&/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(target.projectId)&&
 typeof target.repository==="string"&&/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(target.repository);
const eventReceipt=(payload,source,outcome)=>{
 const sync=outcome?.kanbanSync;
 return{
  eventId:payload?.event_id||null,eventType:payload?.event_type||null,taskId:payload?.task_id||null,
  issueNumber:source?.issueNumber??null,commentId:source?.commentId??null,
  processingStatus:outcome?.status||"unknown",kanbanSyncStatus:sync?.status||"not_returned",
  ...(typeof sync?.reason==="string"?{kanbanSyncReason:sync.reason}:{}),
  ...(typeof sync?.boardId==="string"?{boardId:sync.boardId}:{}),
  ...(typeof sync?.itemId==="string"?{itemId:sync.itemId}:{}),
  ...(typeof sync?.columnId==="string"?{columnId:sync.columnId}:{}),
  ...(typeof sync?.operationId==="string"?{operationId:sync.operationId}:{}),
  ...(typeof sync?.boardAction==="string"?{boardAction:sync.boardAction}:{}),
  ...(typeof sync?.boardTitle==="string"?{boardTitle:sync.boardTitle}:{}),
  ...(typeof sync?.boardUrl==="string"?{boardUrl:sync.boardUrl}:{}),
  ...(typeof sync?.repositoryProjectsUrl==="string"?{repositoryProjectsUrl:sync.repositoryProjectsUrl}:{}),
  ...(Number.isSafeInteger(sync?.boardNumber)?{boardNumber:sync.boardNumber}:{}),
  ...(Number.isSafeInteger(sync?.candidateCount)?{candidateCount:sync.candidateCount}:{}),
  ...(typeof sync?.boardErrorCode==="string"?{boardErrorCode:sync.boardErrorCode}:{}),
  ...(Number.isSafeInteger(sync?.boardErrorStatus)?{boardErrorStatus:sync.boardErrorStatus}:{}),
  ...(sync?.cursorDiagnostics&&typeof sync.cursorDiagnostics==="object"&&!Array.isArray(sync.cursorDiagnostics)?
   {cursorDiagnostics:sync.cursorDiagnostics}:{})
 };
};
// Resolve the configured credential on each batch, including after rotation.
export function createAgentEventGitHub(getClient, run=action=>action()){
 if(typeof getClient!=="function"||typeof run!=="function")throw Error("AGENT_EVENT_GITHUB_CONFIGURATION");
 return{
  getRecentAgentComments(args){return run(async()=> (await getClient()).getRecentAgentComments(args));},
  getAuthorizedProjects(targets){return run(async()=> (await getClient()).getAuthorizedProjects(targets));}
 };
}
export function createAgentEventPoller({github,targets,processEvent,journal,intervalMs=60_000,requireExistingCursor=false,requireCompleteBatch=false,now=()=>new Date(),log=()=>{}}={}){
 if(typeof github?.getRecentAgentComments!=="function"||typeof processEvent!=="function"||typeof journal?.lock!=="function"||
  !Array.isArray(targets)||targets.length<1||targets.length>50||!targets.every(validTarget)||
  new Set(targets.map(x=>JSON.stringify([x.projectId,x.repository]))).size!==targets.length||
  !Number.isSafeInteger(intervalMs)||intervalMs<10_000||intervalMs>3_600_000)throw Error("AGENT_EVENT_POLLER_CONFIGURATION");
 const allowedTargets=targets.map(target=>({...target}));
 let running=false,timer=null,lastCycleSuccessful=false;
 async function pollTarget(target){
  let stage="journal";
  try{return await journal.lock(target.repository,async(state,save)=>{
   const previous=state.agentEventPollCursor;
   if(requireExistingCursor&&previous===undefined)
    throw Object.assign(Error("AGENT_EVENT_POLL_CURSOR_REQUIRED"),{code:"AGENT_EVENT_POLL_CURSOR_REQUIRED"});
   if(previous!==undefined&&(typeof previous!=="string"||!Number.isFinite(Date.parse(previous))))
    throw Object.assign(Error("AGENT_EVENT_POLL_CURSOR_INVALID"),{code:"AGENT_EVENT_POLL_CURSOR_INVALID"});
   const current=now(),previousTime=previous===undefined?null:Date.parse(previous);
   const since=new Date(previousTime===null?current.getTime()-6*60*60*1000:Math.max(0,previousTime-300_000)).toISOString();
   stage="github";
   const batch=await github.getRecentAgentComments({since,repositories:[target.repository]});
   if(requireCompleteBatch&&(batch.warnings||[]).length)
    return{status:"retry",errorCode:"GITHUB_PARTIAL_RESULT",errorStage:"github",warnings:batch.warnings};
   let cursor=previousTime===null?Date.parse(since):previousTime,processed=0,ignored=0,retry=false,failure=null,eventReceipts=[],ignoredEvents=[];
   for(const item of batch.events||[]){
    stage="parse_event";
    const createdAt=Date.parse(item?.body?.comment?.created_at||""),parsed=parseAgentProtocolEvent(item);
    if(!parsed||!Number.isFinite(createdAt)){
     ignoredEvents.push({
      action:"ignored",errorCode:!parsed?"AGENT_EVENT_PARSE_INVALID":"AGENT_EVENT_COMMENT_TIMESTAMP_INVALID",
      errorStage:"parse_event",
      ...(typeof item?.body?.comment?.id==="number"&&Number.isSafeInteger(item.body.comment.id)?{commentId:item.body.comment.id}:{}),
      ...(typeof item?.body?.issue?.number==="number"&&Number.isSafeInteger(item.body.issue.number)?{issueNumber:item.body.issue.number}:{}),
      ...(typeof parsed?.payload?.event_id==="string"?{eventId:parsed.payload.event_id}:{})
     });
     if(Number.isFinite(createdAt)){cursor=Math.max(cursor,createdAt);state.agentEventPollCursor=new Date(cursor).toISOString();stage="journal_save";await save();}
     ignored++;continue;
    }
    let outcome;stage="process_event";
    try{outcome=await processEvent(parsed.payload,parsed.source);}
    catch(error){
     const errorCode=typeof error?.code==="string"&&error.code?error.code:"AGENT_EVENT_PROCESS_FAILED";
     const errorStatus=Number.isSafeInteger(error?.status)?error.status:null;
     const details={
      ...errorDetails(error,stage),eventId:parsed.payload?.event_id||null,
      commentId:parsed.source?.commentId??null,issueNumber:parsed.source?.issueNumber??null,
      ...(errorStatus!==null?{errorStatus}:{})
     };
     if(errorStatus===400&&VALIDATION_ERROR_CODES.has(errorCode)){
      cursor=Math.max(cursor,createdAt);state.agentEventPollCursor=new Date(cursor).toISOString();stage="journal_save";await save();
      ignored++;ignoredEvents.push({action:"ignored",...details});continue;
     }
     retry=true;failure=details;break;
    }
    eventReceipts.push(eventReceipt(parsed.payload,parsed.source,outcome));
    if(outcome?.status==="indeterminate"){retry=true;failure={
     errorCode:outcome?.reason||outcome?.kanbanSync?.reason||"AGENT_EVENT_INDETERMINATE",errorStage:"kanban_sync",
     eventId:parsed.payload?.event_id||null,commentId:parsed.source?.commentId??null,issueNumber:parsed.source?.issueNumber??null
    };break;}
    cursor=Math.max(cursor,createdAt);state.agentEventPollCursor=new Date(cursor).toISOString();stage="journal_save";await save();processed++;
   }
   if(!retry&&!(batch.warnings||[]).length){
    const checkedAt=Date.parse(batch.checkedAt||"");
    if(Number.isFinite(checkedAt)){cursor=Math.max(cursor,checkedAt);state.agentEventPollCursor=new Date(cursor).toISOString();stage="journal_save";await save();}
   }
   const warnings=batch.warnings||[];
   if(!retry&&warnings.length){retry=true;failure={errorCode:"GITHUB_PARTIAL_RESULT",errorStage:"github"};}
   return{status:retry?"retry":"ok",processed,ignored,eventCount:batch.eventCount||0,warnings,checkedAt:batch.checkedAt||null,eventReceipts,ignoredEvents,...(failure||{})};
  });}catch(error){throw Object.assign(error,{pollStage:stage});}
 }
 async function runOnce(){
  if(running)return{status:"skipped",reason:"POLL_ALREADY_RUNNING"};
  running=true;
  try{
   const results=[];
   for(const target of allowedTargets){
    try{results.push({projectId:target.projectId,repository:target.repository,...await pollTarget(target)});}
    catch(error){results.push({projectId:target.projectId,repository:target.repository,status:"retry",...errorDetails(error,error?.pollStage||"journal")});}
   }
   return{status:results.some(item=>item.status==="retry")?"partial":"ok",targets:results};
  }finally{running=false;}
 }
 function start(){
  if(timer)return false;
  const execute=()=>void runOnce().then(result=>{
   for(const target of result.targets){
    for(const ignored of target.ignoredEvents||[])
     log({event:"poll_event_ignored",source:"Portal",projectId:target.projectId,repository:target.repository,...ignored});
    for(const receipt of target.eventReceipts||[])
     log({event:"poll_event_result",source:"Portal",projectId:target.projectId,repository:target.repository,
      checkedAt:target.checkedAt||null,receipt});
    if(target.status==="retry"&&typeof target.eventId==="string")
     log({event:"poll_event_retry",source:"Portal",projectId:target.projectId,repository:target.repository,
      eventId:target.eventId,commentId:target.commentId??null,issueNumber:target.issueNumber??null,
      errorCode:target.errorCode||"AGENT_EVENT_PROCESS_FAILED",errorStatus:target.errorStatus??null,errorStage:target.errorStage||null});
   }
   if(result.status!=="ok"){
    lastCycleSuccessful=false;
    log({event:"poll_partial",result});
    return;
   }
   if(!lastCycleSuccessful){
    log({event:"poll_cycle_ok",source:"Portal",cycleAt:now().toISOString(),targetCount:result.targets.length,
     targets:result.targets.map(({projectId,repository,status,eventCount,processed,ignored,checkedAt})=>
      ({projectId,repository,status,eventCount,processed,ignored,checkedAt}))});
   }
   lastCycleSuccessful=true;
  }).catch(error=>{
   lastCycleSuccessful=false;
   log({event:"poll_failed",errorCode:error?.code||"AGENT_EVENT_POLL_FAILED"});
  });
  log({event:"started",intervalMs,targetCount:allowedTargets.length,source:"Portal"});
  execute();timer=setInterval(execute,intervalMs);timer.unref?.();return true;
 }
 function stop(){if(!timer)return false;clearInterval(timer);timer=null;return true;}
 return{runOnce,start,stop};
}
