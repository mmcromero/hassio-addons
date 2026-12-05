import {validateAgentEventSource} from "./agent-kanban-sync.mjs";
const VALID_TYPES=new Set(["inicio","atualizacao","conclusao","impedimento","bastao"]);
const fail=(code,message)=>Object.assign(new Error(message),{status:400,code});
export function validateAgentEventPayload(payload){
 if(!payload||typeof payload!=="object"||Array.isArray(payload))throw fail("INVALID_PAYLOAD","Payload inválido.");
 if(payload.protocol_version!=="1.0")throw fail("INVALID_PROTOCOL_VERSION","protocol_version deve ser '1.0'.");
 const eventId=typeof payload.event_id==="string"?payload.event_id.trim():"";
 if(!eventId||!/^[a-f0-9-]{8,64}$/i.test(eventId))throw fail("INVALID_EVENT_ID","event_id deve ser um identificador válido.");
 const eventType=typeof payload.event_type==="string"?payload.event_type.trim():"";
 if(!VALID_TYPES.has(eventType))throw fail("INVALID_EVENT_TYPE","event_type não reconhecido.");
 const projectId=typeof payload.project_id==="string"?payload.project_id.trim():"";
 const agentId=typeof payload.agent_id==="string"?payload.agent_id.trim():"";
 const taskId=typeof payload.task_id==="string"?payload.task_id.trim():"";
 const summary=typeof payload.summary==="string"?payload.summary.trim():"";
 if(!projectId||!agentId||!taskId||!summary)throw fail("REQUIRED_FIELDS","project_id, agent_id, task_id e summary são obrigatórios.");
 if(projectId.length>120||agentId.length>80||taskId.length>120||summary.length>2000)throw fail("FIELD_TOO_LONG","Um ou mais campos excedem o limite permitido.");
 if(payload.timestamp!==undefined&&payload.timestamp!==null&&(typeof payload.timestamp!=="string"||!Number.isFinite(Date.parse(payload.timestamp))))
  throw fail("INVALID_TIMESTAMP","timestamp deve ser uma data ISO válida.");
 if(payload.deliverables!==undefined&&!Array.isArray(payload.deliverables))throw fail("INVALID_DELIVERABLES","deliverables deve ser uma lista.");
 if(payload.next_action!==undefined&&typeof payload.next_action!=="string")throw fail("INVALID_NEXT_ACTION","next_action deve ser texto.");
 return{eventId,eventType,projectId,agentId,taskId,summary,timestamp:payload.timestamp||null,
  deliverables:Array.isArray(payload.deliverables)?payload.deliverables.map(value=>String(value).slice(0,200)).slice(0,50):[],
  nextAction:typeof payload.next_action==="string"?payload.next_action.trim().slice(0,500):""};
}
export function createAgentEventProcessor({ledger,kanbanEventSync=null}={}){
 if(typeof ledger?.hasEvent!=="function"||typeof ledger?.append!=="function")throw Error("AGENT_EVENT_PROCESSOR_CONFIGURATION");
 const inFlight=new Map();
 async function process({payload,source=null}={}){
  const event=validateAgentEventPayload(payload),eventSource=source?validateAgentEventSource(source):null;
  if(inFlight.has(event.eventId))return inFlight.get(event.eventId);
  const operation=(async()=>{
   if(await ledger.hasEvent(event.eventId))return{status:"duplicate",eventId:event.eventId};
   let kanbanSync={status:eventSource?"disabled":"not_requested",reason:eventSource?"KANBAN_EVENT_SYNC_DISABLED":"SOURCE_CONTEXT_NOT_PROVIDED"};
   if(eventSource&&kanbanEventSync){
    kanbanSync=await kanbanEventSync.sync({event,source:eventSource});
    if(kanbanSync?.status==="indeterminate")return{status:"indeterminate",eventId:event.eventId,kanbanSync};
   }
   const title="["+event.eventType.toUpperCase()+"] "+event.projectId+" · "+event.taskId;
   const row=await ledger.append({
    type:"agent_event",title,summary:event.summary,projectId:event.projectId,eventId:event.eventId,
    eventType:event.eventType,agentId:event.agentId,taskId:event.taskId,deliverables:event.deliverables,
    nextAction:event.nextAction,repository:eventSource?.repository||"",sourceUrl:eventSource?.issueUrl||"",
    sourceCommentId:eventSource?.commentId??null,sourceCommentCreatedAt:eventSource?.commentCreatedAt||"",
    kanbanSync,responsible:event.agentId,origin:"AgentProtocol"
   });
   return{status:"recorded",event:row,kanbanSync};
  })();
  inFlight.set(event.eventId,operation);
  try{return await operation;}finally{if(inFlight.get(event.eventId)===operation)inFlight.delete(event.eventId);}
 }
 return{process};
}
