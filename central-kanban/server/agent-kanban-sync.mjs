const OWNER="mmcromero";
const ISSUE_TASK=/^issue-([1-9][0-9]*)$/;
const exactKeys=(value,keys)=>value&&typeof value==="object"&&!Array.isArray(value)&&
 Object.keys(value).sort().join(",")===[...keys].sort().join(",");
const normalize=value=>String(value||"").normalize("NFC").trim().toLocaleLowerCase("pt-BR");
const toIsoTime=value=>{
 const date=new Date(value);
 return Number.isFinite(date.getTime())?date.toISOString():null;
};
function normalizeTargets(values){
 if(!Array.isArray(values)||values.length<1||values.length>50)throw Error("AGENT_KANBAN_SYNC_TARGETS_INVALID");
 const targets=values.map(value=>{
  if(!exactKeys(value,["projectId","repository"])||
     typeof value.projectId!=="string"||!/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(value.projectId)||
     typeof value.repository!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(value.repository))
   throw Error("AGENT_KANBAN_SYNC_TARGETS_INVALID");
  return {projectId:value.projectId,repository:value.repository};
 });
 if(new Set(targets.map(value=>JSON.stringify([value.projectId,value.repository]))).size!==targets.length)
  throw Error("AGENT_KANBAN_SYNC_TARGETS_INVALID");
 return targets;
}
const result=(status,reason,extra={})=>({status,...(reason?{reason}:{}),...extra});

export function validateAgentEventSource(source){
 const keys=["repository","issueNumber","issueUrl","commentId","commentCreatedAt","authorLogin","authorAssociation"];
 if(!exactKeys(source,keys))throw Object.assign(Error("AGENT_EVENT_SOURCE_INVALID"),{status:400,code:"AGENT_EVENT_SOURCE_INVALID"});
 if(typeof source.repository!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(source.repository)||
    !Number.isSafeInteger(source.issueNumber)||source.issueNumber<1||
    !Number.isSafeInteger(source.commentId)||source.commentId<1||
    typeof source.issueUrl!=="string"||typeof source.commentCreatedAt!=="string"||
    !Number.isFinite(Date.parse(source.commentCreatedAt))||
    typeof source.authorLogin!=="string"||!/^[A-Za-z0-9-]{1,39}$/.test(source.authorLogin)||
    !["OWNER","MEMBER","COLLABORATOR"].includes(source.authorAssociation))
  throw Object.assign(Error("AGENT_EVENT_SOURCE_INVALID"),{status:400,code:"AGENT_EVENT_SOURCE_INVALID"});
 let url;
 try{url=new URL(source.issueUrl);}catch{throw Object.assign(Error("AGENT_EVENT_SOURCE_INVALID"),{status:400,code:"AGENT_EVENT_SOURCE_INVALID"});}
 const expectedPath="/"+source.repository+"/issues/"+source.issueNumber;
 if(url.protocol!=="https:"||url.hostname!=="github.com"||url.username||url.password||
    url.pathname!==expectedPath||url.search||url.hash)
  throw Object.assign(Error("AGENT_EVENT_SOURCE_INVALID"),{status:400,code:"AGENT_EVENT_SOURCE_INVALID"});
 return {...source,commentCreatedAt:new Date(source.commentCreatedAt).toISOString()};
}

/**
 * Automatic status synchronization is deliberately narrow:
 * owner-authored issue comments, task_id issue-N matching the comment Issue,
 * a unique project/repository/board/card, and fresh canonical Status columns.
 */
export function createAgentKanbanSync({getAuthorizedProjects,domain,eventJournal,allowedTargets,ensureBoard=null,now=Date.now,owner=OWNER}={}){
 if(typeof getAuthorizedProjects!=="function"||typeof domain?.dispatch!=="function"||
    typeof eventJournal?.lock!=="function")throw Error("AGENT_KANBAN_SYNC_CONFIGURATION");
 const targets=normalizeTargets(allowedTargets);
 async function sync({event,source}={}){
  if(!event||!source)return result("skipped","SOURCE_CONTEXT_NOT_PROVIDED");
  const targetNames={inicio:["Em execução","In Progress"],atualizacao:["Em execução","In Progress"],
   conclusao:["Concluído","Done"],impedimento:["Impedido","Blocked"]};
  if(!Object.hasOwn(targetNames,event.eventType))return result("skipped","EVENT_TYPE_NOT_MAPPED");
  const match=ISSUE_TASK.exec(String(event.taskId||""));
  if(!match)return result("skipped","TASK_ID_NOT_ISSUE_REFERENCE");
  const issueNumber=Number(match[1]);
  if(!Number.isSafeInteger(issueNumber)||issueNumber!==source.issueNumber)
   return result("skipped","SOURCE_ISSUE_MISMATCH");
  if(String(source.authorLogin||"").toLowerCase()!==owner.toLowerCase()||source.authorAssociation!=="OWNER")
   return result("skipped","SOURCE_NOT_OWNER");
  if(!targets.some(target=>target.projectId===event.projectId&&target.repository===source.repository))
   return result("skipped","PROJECT_REPOSITORY_NOT_ALLOWLISTED");
  const target=targets.find(value=>value.projectId===event.projectId&&value.repository===source.repository);
  let discovery;
  try{discovery=await getAuthorizedProjects([target]);}
  catch(error){return result("indeterminate",error?.code||"PROJECT_DISCOVERY_UNAVAILABLE");}
  const projects=Array.isArray(discovery?.projects)?discovery.projects:[];
  const project=projects.filter(p=>p?.id===target.projectId);
  if(project.length!==1)return result("blocked",project.length?"PROJECT_ID_AMBIGUOUS":"PROJECT_NOT_FOUND");
  const repositories=(Array.isArray(project[0].repositories)?project[0].repositories:[])
   .filter(r=>r?.fullName===source.repository&&typeof r.nodeId==="string"&&r.nodeId.length>0);
  if(repositories.length!==1)return result("blocked",repositories.length?"REPOSITORY_ID_AMBIGUOUS":"REPOSITORY_NOT_IN_PROJECT");
  const repositoryId=repositories[0].nodeId;
  const targetNamesNormalized=new Set(targetNames[event.eventType].map(normalize));
  const commentTime=Date.parse(source.commentCreatedAt);
  const cursorKey=String(issueNumber);
  try{
   return await eventJournal.lock(repositoryId,async(state,save)=>{
    if(state.kanbanEventCursor!==undefined&&
       (!state.kanbanEventCursor||typeof state.kanbanEventCursor!=="object"||Array.isArray(state.kanbanEventCursor)))
     return result("indeterminate","EVENT_CURSOR_INVALID");
    const cursors=state.kanbanEventCursor||{};
    const previous=cursors[cursorKey];
    const saveBlocked=async blocked=>{
     cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
     state.kanbanEventCursor=cursors;
     await save();
     return blocked;
    };
    if(previous&&Number.isFinite(previous.commentTime)&&
       (commentTime<previous.commentTime||
        (commentTime===previous.commentTime&&source.commentId<=previous.commentId))){
     return result("skipped","STALE_EVENT",{
      cursorDiagnostics:{
       previous:{
        commentTime:toIsoTime(previous.commentTime),
        commentId:Number.isSafeInteger(previous.commentId)?previous.commentId:null,
        eventId:typeof previous.eventId==="string"?previous.eventId:null,
        status:typeof previous.status==="string"?previous.status:null
       },
       incoming:{
        commentTime:toIsoTime(commentTime),
        commentId:source.commentId,
        eventId:event.eventId
       },
       deltaMs:commentTime-previous.commentTime
      }
     });
    }
    const scope={
     actor:"agent-event-router",projectId:event.projectId,repository:source.repository,repositoryId,
     expiresAt:now()+120000,operations:["get_board","add_issue","move"]
    };
    const boardResult=await domain.dispatch(scope,"get_board",{});
    if(boardResult?.status!=="confirmed"){
     if(boardResult?.status==="indeterminate")return result("indeterminate",boardResult.reason||"BOARD_READ_INDETERMINATE");
     if(boardResult?.reason==="BOARD_NOT_FOUND"&&typeof ensureBoard==="function"){
      let setup;
      try{setup=await ensureBoard({projectId:event.projectId,projectOverride:project[0],refresh:true});}
      catch(error){
       const code=error?.code||"BOARD_DISCOVERY_FAILED";
       const details={boardAction:"error",boardErrorCode:code,...(Number.isSafeInteger(error?.status)?{boardErrorStatus:error.status}:{})};
       if(code==="KANBAN_PROJECT_MATCH_AMBIGUOUS")return saveBlocked(result("blocked","BOARD_AMBIGUOUS",details));
       if(code==="KANBAN_PROJECT_NAME_OWNED_BY_OTHER_REPOSITORY")return saveBlocked(result("blocked","BOARD_NAME_OWNED_BY_OTHER_REPOSITORY",details));
       if(Number.isSafeInteger(error?.status)&&error.status>=400&&error.status<500)
        return saveBlocked(result("blocked","BOARD_DISCOVERY_FAILED",details));
       return result("indeterminate",code,details);
      }
      const details={
       boardAction:setup?.action||"unknown",
       ...(typeof setup?.boardId==="string"?{boardId:setup.boardId}:{}),
       ...(Number.isSafeInteger(setup?.boardNumber)?{boardNumber:setup.boardNumber}:{}),
       ...(typeof setup?.boardTitle==="string"?{boardTitle:setup.boardTitle}:{}),
       ...(typeof setup?.boardUrl==="string"&&setup.boardUrl?{boardUrl:setup.boardUrl}:{}),
       ...(typeof setup?.repositoryProjectsUrl==="string"&&setup.repositoryProjectsUrl?{repositoryProjectsUrl:setup.repositoryProjectsUrl}:{}),
       ...(Number.isSafeInteger(setup?.candidateCount)?{candidateCount:setup.candidateCount}:{})
      };
      if(setup?.action==="needs_link")return saveBlocked(result("blocked","BOARD_NOT_LINKED",details));
      if(setup?.action==="not_found")return saveBlocked(result("blocked","BOARD_NOT_FOUND",details));
      if(setup?.action==="multiple")return saveBlocked(result("blocked","BOARD_AMBIGUOUS",details));
      if(setup?.action==="already_linked")return result("indeterminate","BOARD_INVENTORY_MISMATCH",details);
      if(setup?.action==="indeterminate")return result("indeterminate","BOARD_DISCOVERY_INDETERMINATE",details);
      return result("indeterminate","BOARD_DISCOVERY_UNKNOWN",details);
     }
     return saveBlocked(result("blocked",boardResult?.reason||"BOARD_NOT_AVAILABLE"));
    }
    let board=boardResult.board;
    if(!board||typeof board.id!=="string"||!Array.isArray(board.columns)||!Array.isArray(board.items))
     return result("indeterminate","BOARD_RESPONSE_INVALID");
    let cards=board.items.filter(item=>item?.kind==="issue"&&item.number===issueNumber);
    if(cards.length>1){
     const blocked=result("blocked","ISSUE_CARD_AMBIGUOUS",{boardId:board.id});
     cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
     state.kanbanEventCursor=cursors;
     await save();
     return blocked;
    }
    if(cards.length===0){
     const added=await domain.dispatch(scope,"add_issue",{
      operationId:"agent-event-add-"+event.eventId,issueNumber
     });
     if(added?.status==="indeterminate")
      return result("indeterminate",added.reason||"ISSUE_ADD_INDETERMINATE",{boardId:board.id});
     if(!["confirmed","already_present"].includes(added?.status)){
      const blocked=result("blocked",added?.reason||"ISSUE_ADD_NOT_CONFIRMED",{boardId:board.id});
      cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
      state.kanbanEventCursor=cursors;
      await save();
      return blocked;
     }
     const refreshed=await domain.dispatch(scope,"get_board",{});
     if(refreshed?.status==="indeterminate")
      return result("indeterminate",refreshed.reason||"BOARD_RECHECK_AFTER_ADD_INDETERMINATE",{boardId:board.id});
     if(refreshed?.status!=="confirmed"||refreshed.board?.id!==board.id||
        !Array.isArray(refreshed.board.columns)||!Array.isArray(refreshed.board.items)){
      const blocked=result("blocked",refreshed?.reason||"BOARD_CHANGED_AFTER_ISSUE_ADD",{boardId:board.id});
      cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
      state.kanbanEventCursor=cursors;
      await save();
      return blocked;
     }
     board=refreshed.board;
     cards=board.items.filter(item=>item?.kind==="issue"&&item.number===issueNumber);
     if(cards.length===0)
      return result("indeterminate","ISSUE_CARD_NOT_VISIBLE_AFTER_ADD",{boardId:board.id});
     if(cards.length>1){
      const blocked=result("blocked","ISSUE_CARD_AMBIGUOUS_AFTER_ADD",{boardId:board.id});
      cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
      state.kanbanEventCursor=cursors;
      await save();
      return blocked;
     }
    }
    const columns=board.columns.filter(c=>targetNamesNormalized.has(normalize(c.name)));
    if(columns.length!==1){
     const blocked=result("blocked",columns.length?"STATUS_COLUMN_AMBIGUOUS":"STATUS_COLUMN_NOT_FOUND",{boardId:board.id});
     cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
     state.kanbanEventCursor=cursors;
     await save();
     return blocked;
    }
    const card=cards[0],column=columns[0];
    if(card.columnId===column.id){
     const already=result("already_in_target",null,{boardId:board.id,itemId:card.id,columnId:column.id});
     cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:already.status};
     state.kanbanEventCursor=cursors;
     await save();
     return already;
    }
    const operationId="agent-event-"+event.eventId;
    const moved=await domain.dispatch(scope,"move",{
     operationId,itemId:card.id,expectedColumnId:card.columnId??null,columnId:column.id
    });
    if(moved?.status==="indeterminate")return result("indeterminate",moved.reason||"MOVE_INDETERMINATE",{
     boardId:board.id,itemId:card.id,columnId:column.id,operationId
    });
    if(moved?.status!=="confirmed"){
     const blocked=result("blocked",moved?.reason||"MOVE_NOT_CONFIRMED",{
      boardId:board.id,itemId:card.id,columnId:column.id,operationId
     });
     cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:blocked.status};
     state.kanbanEventCursor=cursors;
     await save();
     return blocked;
    }
    const confirmed=result("confirmed",null,{
     boardId:board.id,itemId:card.id,columnId:column.id,operationId
    });
    cursors[cursorKey]={commentTime,commentId:source.commentId,eventId:event.eventId,status:confirmed.status};
    const entries=Object.entries(cursors);
    if(entries.length>1000){
     entries.sort((a,b)=>(a[1]?.commentTime||0)-(b[1]?.commentTime||0));
     for(const [key] of entries.slice(0,entries.length-1000))delete cursors[key];
    }
    state.kanbanEventCursor=cursors;
    await save();
    return confirmed;
   });
  }catch{return result("indeterminate","EVENT_SYNC_JOURNAL_OR_DOMAIN_UNAVAILABLE");}
 }
 return {sync};
}
