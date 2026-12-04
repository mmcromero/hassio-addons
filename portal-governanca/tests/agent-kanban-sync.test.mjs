import {expect,it,vi} from "vitest";
import {createAgentKanbanSync,validateAgentEventSource} from "../server/agent-kanban-sync.mjs";

const source=(overrides={})=>({
 repository:"mmcromero/demo",issueNumber:42,issueUrl:"https://github.com/mmcromero/demo/issues/42",
 commentId:100,commentCreatedAt:"2026-12-04T08:00:00.000Z",authorLogin:"mmcromero",
 authorAssociation:"OWNER",...overrides
});
const event=(overrides={})=>({
 eventId:"11111111-2222-4333-8444-555555555555",eventType:"inicio",
 projectId:"demo",taskId:"issue-42",...overrides
});
function fixture({columns=[{id:"TODO",name:"A fazer"},{id:"DOING",name:"Em execução"},{id:"DONE",name:"Concluído"}],
 items=[{id:"ITEM-42",kind:"issue",number:42,columnId:"TODO"}],moveStatus="confirmed"}={}){
 const board={id:"BOARD",columns,items};
 const state={version:1,repoId:"REPO",operations:{}};
 const eventJournal={lock:async(repo,task)=>task(state,async()=>{})};
 const calls=[];
 const domain={dispatch:vi.fn(async(scope,operation,args)=>{
  calls.push({scope,operation,args});
  if(operation==="get_board")return {status:"confirmed",board:structuredClone(board)};
  if(operation==="move"){
   if(moveStatus==="confirmed")board.items.find(x=>x.id===args.itemId).columnId=args.columnId;
   return {status:moveStatus,reason:moveStatus==="blocked"?"ITEM_CONFLICT":undefined};
  }
  throw Error("unexpected operation");
 })};
 const discoverProjects=vi.fn(async()=>({projects:[{id:"demo",repositories:[{fullName:"mmcromero/demo",nodeId:"REPO"}]}]}));
 return {sync:createAgentKanbanSync({discoverProjects,domain,eventJournal}),board,calls,domain,discoverProjects,state};
}

it("maps owner-authored issue start and completion to fresh canonical column IDs",async()=>{
 const f=fixture();
 const started=await f.sync.sync({event:event(),source:validateAgentEventSource(source())});
 expect(started).toMatchObject({status:"confirmed",boardId:"BOARD",itemId:"ITEM-42",columnId:"DOING"});
 expect(f.calls[1].args).toEqual({
  operationId:"agent-event-11111111-2222-4333-8444-555555555555",
  itemId:"ITEM-42",expectedColumnId:"TODO",columnId:"DOING"
 });
 const done=await f.sync.sync({
  event:event({eventId:"22222222-3333-4444-8555-666666666666",eventType:"conclusao"}),
  source:validateAgentEventSource(source({commentId:101,commentCreatedAt:"2026-12-04T08:01:00.000Z"}))
 });
 expect(done).toMatchObject({status:"confirmed",columnId:"DONE"});
 expect(f.board.items[0].columnId).toBe("DONE");
});

it("does not mutate for non-issue task IDs, mismatched source issues, or non-owner comments",async()=>{
 const f=fixture();
 expect((await f.sync.sync({event:event({taskId:"fase-6b"}),source:validateAgentEventSource(source())})).reason)
  .toBe("TASK_ID_NOT_ISSUE_REFERENCE");
 expect((await f.sync.sync({event:event(),source:validateAgentEventSource(source({issueNumber:43,issueUrl:"https://github.com/mmcromero/demo/issues/43"}))})).reason)
  .toBe("SOURCE_ISSUE_MISMATCH");
 expect((await f.sync.sync({event:event(),source:validateAgentEventSource(source({authorLogin:"collaborator",authorAssociation:"COLLABORATOR"}))})).reason)
  .toBe("SOURCE_NOT_OWNER");
 expect(f.calls).toHaveLength(0);
});

it("blocks ambiguous cards or status columns without mutation",async()=>{
 const ambiguous=fixture({items:[
  {id:"A",kind:"issue",number:42,columnId:"TODO"},{id:"B",kind:"issue",number:42,columnId:"TODO"}
 ]});
 expect((await ambiguous.sync.sync({event:event(),source:validateAgentEventSource(source())})).reason)
  .toBe("ISSUE_CARD_AMBIGUOUS");
 expect(ambiguous.calls.filter(x=>x.operation==="move")).toHaveLength(0);
 const missingColumn=fixture({columns:[{id:"TODO",name:"A fazer"},{id:"DONE",name:"Concluído"}]});
 expect((await missingColumn.sync.sync({event:event(),source:validateAgentEventSource(source())})).reason)
  .toBe("STATUS_COLUMN_NOT_FOUND");
 expect(missingColumn.calls.filter(x=>x.operation==="move")).toHaveLength(0);
});

it("does not repeat a card already in target and ignores out-of-order events",async()=>{
 const f=fixture({items:[{id:"ITEM-42",kind:"issue",number:42,columnId:"DOING"}]});
 expect((await f.sync.sync({event:event(),source:validateAgentEventSource(source())})).status)
  .toBe("already_in_target");
 const stale=await f.sync.sync({
  event:event({eventId:"22222222-3333-4444-8555-666666666666",eventType:"inicio"}),
  source:validateAgentEventSource(source({commentId:99,commentCreatedAt:"2026-12-04T07:59:00.000Z"}))
 });
 expect(stale.reason).toBe("STALE_EVENT");
 expect(f.calls.filter(x=>x.operation==="move")).toHaveLength(0);
});

it("leaves transient movement uncommitted so the poller can retry",async()=>{
 const f=fixture({moveStatus:"indeterminate"});
 const result=await f.sync.sync({event:event(),source:validateAgentEventSource(source())});
 expect(result.status).toBe("indeterminate");
 expect(f.state.kanbanEventCursor).toBeUndefined();
});

it("validates source URL, owner, issue number and comment identity",()=>{
 expect(validateAgentEventSource(source()).issueNumber).toBe(42);
 expect(()=>validateAgentEventSource(source({issueUrl:"https://evil.example/issues/42"}))).toThrow("AGENT_EVENT_SOURCE_INVALID");
 expect(()=>validateAgentEventSource(source({issueNumber:43}))).toThrow("AGENT_EVENT_SOURCE_INVALID");
 expect(()=>validateAgentEventSource(source({commentId:0}))).toThrow("AGENT_EVENT_SOURCE_INVALID");
});
