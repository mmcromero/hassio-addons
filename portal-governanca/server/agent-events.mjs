const EVENT_BLOCK=/<!--\s*AGENT_PROTOCOL_EVENT\s*-->\s*\x60{3}json\s*([\s\S]*?)\s*\x60{3}\s*<!--\s*\/AGENT_PROTOCOL_EVENT\s*-->/i;
export function parseAgentProtocolEvent(event){
 const body=typeof event?.body?.comment?.body==="string"?event.body.comment.body:"";
 const match=body.match(EVENT_BLOCK);
 if(!match)return null;
 let payload;try{payload=JSON.parse(match[1]);}catch{return null;}
 if(!payload||typeof payload!=="object"||Array.isArray(payload))return null;
 const repository=event?.body?.repository?.full_name,issue=event?.body?.issue,comment=event?.body?.comment;
 return{payload,source:{repository,issueNumber:issue?.number,issueUrl:issue?.html_url,commentId:comment?.id,
  commentCreatedAt:comment?.created_at,authorLogin:comment?.user?.login||"",authorAssociation:comment?.author_association}};
}
export async function filterUnrecordedAgentEvents(events,ledger){
 const fresh=[];let alreadyRecorded=0;
 const stored=await ledger.listEvents({limit:500});
 const recorded=new Set(stored.events.map(row=>row.eventId).filter(Boolean));
 for(const event of Array.isArray(events)?events:[]){
  const parsed=parseAgentProtocolEvent(event),eventId=typeof parsed?.payload?.event_id==="string"?parsed.payload.event_id:"";
  if(eventId&&recorded.has(eventId)){alreadyRecorded++;continue;}fresh.push(event);
 }
 return{events:fresh,alreadyRecorded};
}
