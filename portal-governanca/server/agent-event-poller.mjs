import {parseAgentProtocolEvent} from "./agent-events.mjs";
const validTarget=target=>target&&typeof target==="object"&&!Array.isArray(target)&&
 Object.keys(target).sort().join(",")==="projectId,repository"&&
 typeof target.projectId==="string"&&/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(target.projectId)&&
 typeof target.repository==="string"&&/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(target.repository);
export function createAgentEventPoller({github,targets,processEvent,journal,intervalMs=60_000,now=()=>new Date(),log=()=>{}}={}){
 if(typeof github?.getRecentAgentComments!=="function"||typeof processEvent!=="function"||typeof journal?.lock!=="function"||
  !Array.isArray(targets)||targets.length<1||targets.length>50||!targets.every(validTarget)||
  new Set(targets.map(x=>JSON.stringify([x.projectId,x.repository]))).size!==targets.length||
  !Number.isSafeInteger(intervalMs)||intervalMs<10_000||intervalMs>3_600_000)throw Error("AGENT_EVENT_POLLER_CONFIGURATION");
 const allowedTargets=targets.map(target=>({...target}));
 let running=false,timer=null;
 async function pollTarget(target){
  return journal.lock(target.repository,async(state,save)=>{
   const previous=state.agentEventPollCursor;
   if(previous!==undefined&&(typeof previous!=="string"||!Number.isFinite(Date.parse(previous))))
    throw Object.assign(Error("AGENT_EVENT_POLL_CURSOR_INVALID"),{code:"AGENT_EVENT_POLL_CURSOR_INVALID"});
   const current=now(),previousTime=previous===undefined?null:Date.parse(previous);
   const since=new Date(previousTime===null?current.getTime()-6*60*60*1000:Math.max(0,previousTime-300_000)).toISOString();
   const batch=await github.getRecentAgentComments({since,repositories:[target.repository]});
   let cursor=previousTime===null?Date.parse(since):previousTime,processed=0,ignored=0,retry=false;
   for(const item of batch.events||[]){
    const createdAt=Date.parse(item?.body?.comment?.created_at||""),parsed=parseAgentProtocolEvent(item);
    if(!parsed||!Number.isFinite(createdAt)){
     if(Number.isFinite(createdAt)){cursor=Math.max(cursor,createdAt);state.agentEventPollCursor=new Date(cursor).toISOString();await save();}
     ignored++;continue;
    }
    let outcome;
    try{outcome=await processEvent(parsed.payload,parsed.source);}
    catch(error){
     if(Number.isSafeInteger(error?.status)&&error.status<500){
      cursor=Math.max(cursor,createdAt);state.agentEventPollCursor=new Date(cursor).toISOString();await save();ignored++;continue;
     }
     retry=true;break;
    }
    if(outcome?.status==="indeterminate"){retry=true;break;}
    cursor=Math.max(cursor,createdAt);state.agentEventPollCursor=new Date(cursor).toISOString();await save();processed++;
   }
   if(!retry&&!(batch.warnings||[]).length){
    const checkedAt=Date.parse(batch.checkedAt||"");
    if(Number.isFinite(checkedAt)){cursor=Math.max(cursor,checkedAt);state.agentEventPollCursor=new Date(cursor).toISOString();await save();}
   }
   return{status:retry?"retry":"ok",processed,ignored,eventCount:batch.eventCount||0,warnings:batch.warnings||[],checkedAt:batch.checkedAt||null};
  });
 }
 async function runOnce(){
  if(running)return{status:"skipped",reason:"POLL_ALREADY_RUNNING"};
  running=true;
  try{
   const results=[];
   for(const target of allowedTargets){
    try{results.push({projectId:target.projectId,repository:target.repository,...await pollTarget(target)});}
    catch(error){results.push({projectId:target.projectId,repository:target.repository,status:"retry",errorCode:error?.code||"AGENT_EVENT_POLL_FAILED"});}
   }
   return{status:results.some(item=>item.status==="retry")?"partial":"ok",targets:results};
  }finally{running=false;}
 }
 function start(){
  if(timer)return false;
  const execute=()=>void runOnce().then(result=>{if(result.status!=="ok")log({event:"poll_partial",result});})
   .catch(error=>log({event:"poll_failed",errorCode:error?.code||"AGENT_EVENT_POLL_FAILED"}));
  log({event:"started",intervalMs,targetCount:allowedTargets.length,source:"Portal"});
  execute();timer=setInterval(execute,intervalMs);timer.unref?.();return true;
 }
 function stop(){if(!timer)return false;clearInterval(timer);timer=null;return true;}
 return{runOnce,start,stop};
}
