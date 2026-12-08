import {AsyncLocalStorage} from "node:async_hooks";
import {describe,it,expect,vi,beforeEach,afterEach} from "vitest";
import {mkdtemp,rm} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {createAgentJournal} from "../server/kanban-agent.mjs";
import {createAgentEventPoller,createAgentEventGitHub} from "../server/agent-event-poller.mjs";
import {createAgentEventProcessor} from "../server/agent-event-processor.mjs";
import {createGitHubClient} from "../server/github.mjs";
import {createAgentKanbanSync,validateAgentEventSource} from "../server/agent-kanban-sync.mjs";

const repo="mmcromero/portal-governanca";
const payload=(overrides={})=>({protocol_version:"1.0",event_id:"11111111-2222-4333-8444-555555555555",
 event_type:"inicio",project_id:"portal-governanca",agent_id:"agent-demo",task_id:"issue-17",
 timestamp:"2026-12-04T08:00:00.000Z",summary:"Iniciando tarefa",deliverables:[],next_action:"Executar",...overrides});
const source=(overrides={})=>({repository:repo,issueNumber:17,issueUrl:"https://github.com/"+repo+"/issues/17",
 commentId:77,commentCreatedAt:"2026-12-04T08:00:00.000Z",authorLogin:"mmcromero",authorAssociation:"OWNER",...overrides});
const commentEvent=(overrides={})=>{
 const ticks=String.fromCharCode(96).repeat(3),comment={id:77,
  body:"<!-- AGENT_PROTOCOL_EVENT -->\n"+ticks+"json\n"+JSON.stringify(payload())+"\n"+ticks+"\n<!-- /AGENT_PROTOCOL_EVENT -->",
  author_association:"OWNER",created_at:"2026-12-04T08:00:00.000Z",user:{login:"mmcromero"}};
 return{body:{repository:{full_name:repo},issue:{number:17,html_url:"https://github.com/"+repo+"/issues/17"},comment:{...comment,...overrides}}};
};
const response=(data,status=200,link="")=>({ok:status>=200&&status<300,status,json:async()=>data,headers:{get:name=>name.toLowerCase()==="link"?link:null}});

describe("movimentação automática de eventos de agentes",()=>{
 let dir,journal;
 beforeEach(async()=>{dir=await mkdtemp(path.join(os.tmpdir(),"agent-auto-"));journal=createAgentJournal(dir);});
 afterEach(async()=>{await rm(dir,{recursive:true,force:true});});

 it("processa eventos no Portal sem depender do n8n e persiste o cursor",async()=>{
  let first=true;const calls=[],processed=[];
  const github={getRecentAgentComments:vi.fn(async args=>{calls.push(args);const events=first?[commentEvent()]:[];first=false;
   return{checkedAt:"2026-12-04T08:01:00.000Z",events,eventCount:events.length,warnings:[]};})};
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],
   processEvent:async(p,s)=>{processed.push({p,s});return{status:"recorded"};},journal,now:()=>new Date("2026-12-04T08:01:00.000Z")});
  const firstResult=await poller.runOnce();
  expect(firstResult.status,JSON.stringify(firstResult)).toBe("ok");
  expect(processed).toHaveLength(1);
  expect(calls[0].repositories).toEqual([repo]);
  expect((await poller.runOnce()).status).toBe("ok");
  expect(calls[1].since).toBe("2026-12-04T07:56:00.000Z");
 });

 it("não avança o cursor quando o movimento é indeterminado",async()=>{
  const calls=[],github={getRecentAgentComments:vi.fn(async args=>{calls.push(args);return{
   checkedAt:"2026-12-04T08:02:00.000Z",events:[commentEvent()],eventCount:1,warnings:[]};})};
  const processEvent=vi.fn().mockResolvedValueOnce({status:"indeterminate"}).mockResolvedValueOnce({status:"recorded"});
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],processEvent,journal,
   now:()=>new Date("2026-12-04T08:02:00.000Z")});
  const firstResult=await poller.runOnce();
  expect(firstResult.status,JSON.stringify(firstResult)).toBe("partial");
  const secondResult=await poller.runOnce();
  expect(secondResult.status,JSON.stringify(secondResult)).toBe("ok");
  expect(calls[1].since).toBe(calls[0].since);
 });

 it("deduplica entregas concorrentes do mesmo event_id",async()=>{
  let release;const gate=new Promise(resolve=>{release=resolve;});
  const ledger={hasEvent:vi.fn(async()=>false),append:vi.fn(async value=>value)};
  const sync={sync:vi.fn(async()=>{await gate;return{status:"confirmed"};})};
  const processor=createAgentEventProcessor({ledger,kanbanEventSync:sync});
  const first=processor.process({payload:payload(),source:source()}),second=processor.process({payload:payload(),source:source()});
  release();const results=await Promise.all([first,second]);
  expect(sync.sync).toHaveBeenCalledOnce();expect(ledger.append).toHaveBeenCalledOnce();
  expect(results[0].status).toBe("recorded");expect(results[1].status).toBe("recorded");
 });

 it("consulta somente o repositório permitido sem descoberta global",async()=>{
  const comment={id:77,body:"<!-- AGENT_PROTOCOL_EVENT -->",author_association:"OWNER",
   created_at:"2026-11-26T10:00:00Z",updated_at:"2026-11-26T10:00:00Z",
   issue_url:"https://api.github.com/repos/"+repo+"/issues/17",html_url:"https://github.com/"+repo+"/issues/17#issuecomment-77",
   user:{login:"mmcromero"}};
  const requestedPaths=[];
  const fetchImpl=vi.fn(async input=>{const u=new URL(String(input));requestedPaths.push(u.pathname+u.search);
   if(u.pathname==="/repos/"+repo+"/issues/comments")return response([comment]);
   if(u.pathname==="/repos/"+repo+"/issues/17")return response({number:17,title:"Issue 17",html_url:"https://github.com/"+repo+"/issues/17"});
   return response({message:"Not Found"},404);
  });
  const client=createGitHubClient({token:"test-token",fetchImpl,now:()=>new Date("2026-11-26T10:05:00Z")});
  let result,failure;try{result=await client.getRecentAgentComments({since:"2026-11-26T09:55:00Z",repositories:[repo]});}catch(error){failure=error;}
  expect(failure,JSON.stringify({message:failure?.message,requestedPaths})).toBeUndefined();
  expect(result.repositoryCount).toBe(1);expect(result.eventCount).toBe(1);
  expect(fetchImpl.mock.calls.some(([input])=>new URL(String(input)).pathname==="/user/repos")).toBe(false);
  await expect(client.getRecentAgentComments({repositories:["other/repo"]}))
   .rejects.toMatchObject({code:"GITHUB_INVALID_AGENT_EVENT_REPOSITORIES",status:400});
 });

 it("move atualizacao e impedimento para colunas existentes",async()=>{
  const board={id:"BOARD",columns:[{id:"TODO",name:"A fazer"},{id:"DOING",name:"Em execução"},
   {id:"BLOCKED",name:"Impedido"},{id:"DONE",name:"Concluído"}],
   items:[{id:"ITEM-17",kind:"issue",number:17,columnId:"TODO"}]};
  const state={version:1,repoId:"REPO",operations:{}},calls=[];
  const eventJournal={lock:async(id,fn)=>fn(state,async()=>{})};
  const domain={dispatch:vi.fn(async(scope,operation,args)=>{
   calls.push({operation,args});
   if(operation==="get_board")return{status:"confirmed",board:structuredClone(board)};
   if(operation==="move"){board.items[0].columnId=args.columnId;return{status:"confirmed"};}
   throw Error("unexpected operation "+operation);
  })};
  const getAuthorizedProjects=async targets=>({projects:[{id:"portal-governanca",repositories:[{fullName:repo,nodeId:"REPO"}]}],scannedRepositories:targets.length});
  const sync=createAgentKanbanSync({allowedTargets:[{projectId:"portal-governanca",repository:repo}],getAuthorizedProjects,domain,eventJournal});
  const updated=await sync.sync({event:{eventId:"11111111-2222-4333-8444-555555555555",eventType:"atualizacao",projectId:"portal-governanca",taskId:"issue-17"},source:validateAgentEventSource(source())});
  expect(updated,JSON.stringify(updated)).toMatchObject({status:"confirmed",columnId:"DOING"});
  const blocked=await sync.sync({event:{eventId:"22222222-3333-4444-8555-666666666666",eventType:"impedimento",projectId:"portal-governanca",taskId:"issue-17"},source:validateAgentEventSource(source({commentId:78,commentCreatedAt:"2026-12-04T08:01:00.000Z"}))});
  expect(blocked).toMatchObject({status:"confirmed",columnId:"BLOCKED"});
 });

 it("identifica o estágio e o caminho quando o journal não tem permissão",async()=>{
  const failingJournal={lock:async()=>{throw Object.assign(new Error("permission denied"),{code:"EACCES",syscall:"mkdir",path:"/data/agent-event-poll-journal"});}};
  const poller=createAgentEventPoller({github:{getRecentAgentComments:async()=>({events:[],warnings:[],eventCount:0,checkedAt:"2026-12-04T08:01:00.000Z"})},
   targets:[{projectId:"portal-governanca",repository:repo}],processEvent:async()=>({status:"recorded"}),journal:failingJournal});
  const result=await poller.runOnce();
  expect(result).toMatchObject({status:"partial",targets:[{status:"retry",errorCode:"EACCES",errorStage:"journal",
   errorSyscall:"mkdir",errorPath:"/data/agent-event-poll-journal"}]});
 });

 it("identifica falha de permissão durante o processamento do evento",async()=>{
  const eventJournal={lock:async(repoId,task)=>task({version:1,repoId,operations:{}},async()=>{})};
  const processEvent=async()=>{throw Object.assign(new Error("permission denied"),{code:"EACCES",syscall:"open",path:"/data/portal-ledger.ndjson"});};
  const poller=createAgentEventPoller({github:{getRecentAgentComments:async()=>({events:[commentEvent()],warnings:[],eventCount:1,checkedAt:"2026-12-04T08:01:00.000Z"})},
   targets:[{projectId:"portal-governanca",repository:repo}],processEvent,journal:eventJournal,now:()=>new Date("2026-12-04T08:01:00.000Z")});
  const result=await poller.runOnce();
  expect(result).toMatchObject({status:"partial",targets:[{status:"retry",errorCode:"EACCES",errorStage:"process_event",
   errorSyscall:"open",errorPath:"/data/portal-ledger.ndjson"}]});
 });

 it("preserva o cursor quando o processamento falha com HTTP 4xx operacional",async()=>{
  const calls=[],github={getRecentAgentComments:vi.fn(async args=>{calls.push(args);return{
   checkedAt:"2026-12-04T08:01:00.000Z",events:[commentEvent()],eventCount:1,warnings:[]};})};
  const processEvent=vi.fn(async()=>{throw Object.assign(new Error("scope conflict"),{status:400,code:"KANBAN_SCOPE_CONFLICT"});});
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],processEvent,journal,
   now:()=>new Date("2026-12-04T08:01:00.000Z")});
  const first=await poller.runOnce();
  expect(first).toMatchObject({status:"partial",targets:[{status:"retry",errorCode:"KANBAN_SCOPE_CONFLICT",
   errorStatus:400,errorStage:"process_event",eventId:payload().event_id,commentId:77,issueNumber:17}]});
  await poller.runOnce();
  expect(calls[1].since).toBe(calls[0].since);
 });

 it("ignora somente erros conhecidos de validação e registra a causa",async()=>{
  const log=vi.fn(),github={getRecentAgentComments:vi.fn(async()=>({
   checkedAt:"2026-12-04T08:01:00.000Z",events:[commentEvent()],eventCount:1,warnings:[]
  }))};
  const processEvent=vi.fn(async()=>{throw Object.assign(new Error("invalid event type"),{status:400,code:"INVALID_EVENT_TYPE"});});
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],processEvent,journal,
   now:()=>new Date("2026-12-04T08:01:00.000Z"),log});
  poller.start();
  try{
   await vi.waitFor(()=>expect(log).toHaveBeenCalledWith(expect.objectContaining({
    event:"poll_event_ignored",action:"ignored",errorCode:"INVALID_EVENT_TYPE",errorStatus:400,
    errorStage:"process_event",eventId:payload().event_id,commentId:77,issueNumber:17
   })));
  }finally{poller.stop();}
 });

 it("emite recibo positivo do ciclo e resultado Kanban por evento sem log por minuto",async()=>{
  let first=true;const log=vi.fn();
  const github={getRecentAgentComments:vi.fn(async()=>{
   const events=first?[commentEvent()]:[];first=false;
   return{checkedAt:"2026-12-04T08:01:00.000Z",events,eventCount:events.length,warnings:[]};
  })};
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],
   processEvent:async()=>({status:"recorded",kanbanSync:{status:"confirmed",boardId:"BOARD",itemId:"ITEM-17",
    columnId:"DOING",operationId:"agent-event-test"}}),journal,
   now:()=>new Date("2026-12-04T08:01:00.000Z"),log});
  poller.start();
  await vi.waitFor(()=>expect(log).toHaveBeenCalledWith(expect.objectContaining({
   event:"poll_event_result",receipt:expect.objectContaining({
    eventId:"11111111-2222-4333-8444-555555555555",eventType:"inicio",taskId:"issue-17",
    issueNumber:17,commentId:77,processingStatus:"recorded",kanbanSyncStatus:"confirmed",
    boardId:"BOARD",itemId:"ITEM-17",columnId:"DOING",operationId:"agent-event-test"
   })
  })));
  poller.stop();
  const cycleLogs=log.mock.calls.map(([entry])=>entry).filter(entry=>entry.event==="poll_cycle_ok");
  expect(cycleLogs).toHaveLength(1);
  expect(cycleLogs[0]).toMatchObject({source:"Portal",targetCount:1,targets:[{
   projectId:"portal-governanca",repository:repo,status:"ok",eventCount:1,processed:1,
   checkedAt:"2026-12-04T08:01:00.000Z"
  }]});
 });

 it("propaga o diagnóstico do cursor stale no recibo do poller",async()=>{
  const cursorDiagnostics={
   previous:{commentTime:"2026-12-04T08:01:00.000Z",commentId:78,
    eventId:"22222222-3333-4444-8555-666666666666",status:"blocked"},
   incoming:{commentTime:"2026-12-04T08:00:00.000Z",commentId:77,
    eventId:"11111111-2222-4333-8444-555555555555"},
   deltaMs:-60_000
  };
  const github={getRecentAgentComments:vi.fn(async()=>({
   checkedAt:"2026-12-04T08:02:00.000Z",events:[commentEvent()],eventCount:1,warnings:[]
  }))};
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],
   processEvent:async()=>({status:"recorded",kanbanSync:{status:"skipped",reason:"STALE_EVENT",cursorDiagnostics}}),
   journal,now:()=>new Date("2026-12-04T08:02:00.000Z")});
  const result=await poller.runOnce();
  expect(result).toMatchObject({status:"ok",targets:[{eventReceipts:[{
   kanbanSyncStatus:"skipped",kanbanSyncReason:"STALE_EVENT",cursorDiagnostics
  }]}]});
 });

 it("diagnostica quadro existente sem vínculo e não cria nem altera o GitHub",async()=>{
  const state={version:1,repoId:"REPO",operations:{}};
  let saved=0;
  const eventJournal={lock:async(id,task)=>task(state,async()=>{saved++;})};
  const project={id:"portal-governanca",name:"Portal de Governança",repositories:[{fullName:repo,nodeId:"REPO"}]};
  const getAuthorizedProjects=async()=>({projects:[project],scannedRepositories:1,warnings:[]});
  const ensureBoard=vi.fn()
   .mockResolvedValueOnce({action:"needs_link",projectId:"portal-governanca",boardId:"PVT_EXISTING",boardNumber:9,
    boardTitle:"Portal de Governança",boardUrl:"https://github.com/users/mmcromero/projects/9",
    repositoryFullName:repo,repositoryProjectsUrl:"https://github.com/mmcromero/portal-governanca/projects"})
   .mockResolvedValueOnce({action:"not_found",projectId:"portal-governanca",boardId:null,
    boardTitle:"Portal de Governança",repositoryFullName:repo,
    repositoryProjectsUrl:"https://github.com/mmcromero/portal-governanca/projects"});
  const domain={dispatch:vi.fn(async()=>({status:"blocked",reason:"BOARD_NOT_FOUND"}))};
  const sync=createAgentKanbanSync({allowedTargets:[{projectId:"portal-governanca",repository:repo}],
   getAuthorizedProjects,ensureBoard,domain,eventJournal,now:()=>Date.parse("2026-12-04T08:02:00.000Z")});
  const first=await sync.sync({event:{eventId:"11111111-2222-4333-8444-555555555555",eventType:"inicio",projectId:"portal-governanca",taskId:"issue-17"},source:validateAgentEventSource(source())});
  expect(first).toMatchObject({status:"blocked",reason:"BOARD_NOT_LINKED",boardAction:"needs_link",
   boardId:"PVT_EXISTING",boardNumber:9,boardTitle:"Portal de Governança",
   boardUrl:"https://github.com/users/mmcromero/projects/9",
   repositoryProjectsUrl:"https://github.com/mmcromero/portal-governanca/projects"});
  const second=await sync.sync({event:{eventId:"22222222-3333-4444-8555-666666666666",eventType:"atualizacao",projectId:"portal-governanca",taskId:"issue-17"},
   source:validateAgentEventSource(source({commentId:78,commentCreatedAt:"2026-12-04T08:01:00.000Z"}))});
  expect(second).toMatchObject({status:"blocked",reason:"BOARD_NOT_FOUND",boardAction:"not_found"});
  expect(ensureBoard).toHaveBeenNthCalledWith(1,{projectId:"portal-governanca",projectOverride:project,refresh:true});
  expect(ensureBoard).toHaveBeenNthCalledWith(2,{projectId:"portal-governanca",projectOverride:project,refresh:true});
  expect(domain.dispatch.mock.calls.map(call=>call[1])).toEqual(["get_board","get_board"]);
  expect(saved).toBe(2);
 });

});


describe("credencial compartilhada no poller",()=>{
 it("não inicia do zero nem busca comentários sem cursor migrado",async()=>{
  const github={getRecentAgentComments:vi.fn()};
  const processEvent=vi.fn();
  const state={version:1,repoId:repo,operations:{}};
  const poller=createAgentEventPoller({github,targets:[{projectId:"portal-governanca",repository:repo}],
   processEvent,journal:{lock:async(_,task)=>task(state,vi.fn())},requireExistingCursor:true});
  const result=await poller.runOnce();
  expect(result.targets[0]).toMatchObject({status:"retry",errorCode:"AGENT_EVENT_POLL_CURSOR_REQUIRED"});
  expect(github.getRecentAgentComments).not.toHaveBeenCalled();
  expect(processEvent).not.toHaveBeenCalled();
 });
 it("usa um escopo de credenciais separado por chamada assíncrona",async()=>{
  const scope=new AsyncLocalStorage(), scopes=[];
  const github=createAgentEventGitHub(async()=>{
   const active=scope.getStore();
   if(!active)throw Error("missing scope");
   scopes.push(active);
   return {getRecentAgentComments:async()=>{
    expect(scope.getStore()).toBe(active);return {events:[]};
   }};
  }, action=>scope.run(new Map(),action));
  await Promise.all([github.getRecentAgentComments({}),github.getRecentAgentComments({})]);
  expect(scopes[0]).not.toBe(scopes[1]);
 });
 it("resolve de novo após rotação e não usa fallback quando o cofre recusa",async()=>{
  const first={getRecentAgentComments:vi.fn().mockResolvedValue({events:[]})};
  const rotated={getAuthorizedProjects:vi.fn().mockResolvedValue({projects:[]})};
  const current=vi.fn().mockResolvedValueOnce(first).mockResolvedValueOnce(rotated)
   .mockRejectedValueOnce(Object.assign(Error("unavailable"),{code:"SHARED_CREDENTIAL_UNAVAILABLE"}));
  const github=createAgentEventGitHub(current);
  const request={repositories:[repo],since:"2026-12-04T08:01:00.000Z"};
  const targets=[{projectId:"portal-governanca",repository:repo}];
  await expect(github.getRecentAgentComments(request)).resolves.toEqual({events:[]});
  await expect(github.getAuthorizedProjects(targets)).resolves.toEqual({projects:[]});
  await expect(github.getRecentAgentComments(request)).rejects.toMatchObject({code:"SHARED_CREDENTIAL_UNAVAILABLE"});
  expect(first.getRecentAgentComments).toHaveBeenCalledWith(request);
  expect(rotated.getAuthorizedProjects).toHaveBeenCalledWith(targets);
  expect(current).toHaveBeenCalledTimes(3);
 });
});

describe("recuperação limitada de eventos",()=>{
 it("só permite recuperar quatro dias no cliente interno com alvo explícito",async()=>{
  const now=()=>new Date("2026-12-08T00:00:00.000Z"), since="2026-12-04T17:55:20.652Z";
  const fetchImpl=vi.fn(async()=>response([]));
  const standard=createGitHubClient({token:"test-token",fetchImpl,now});
  const recovery=createGitHubClient({token:"test-token",fetchImpl,now,agentEventRecovery:true});
  await expect(standard.getRecentAgentComments({since,repositories:[repo]})).rejects.toMatchObject({code:"GITHUB_INVALID_AGENT_EVENT_WINDOW"});
  await expect(recovery.getRecentAgentComments({since})).rejects.toMatchObject({code:"GITHUB_INVALID_AGENT_EVENT_WINDOW"});
  expect(fetchImpl).not.toHaveBeenCalled();
  await expect(recovery.getRecentAgentComments({since,repositories:[repo]})).resolves.toMatchObject({since,events:[]});
  await expect(recovery.getRecentAgentComments({since:"2026-11-30T23:59:59Z",repositories:[repo]})).rejects.toMatchObject({code:"GITHUB_INVALID_AGENT_EVENT_WINDOW"});
  expect(fetchImpl).toHaveBeenCalledTimes(1);
 });
 it("consulta incompleta não repassa eventos nem altera o cursor",async()=>{
  const existing="2026-12-04T18:00:20.652Z", state={version:1,repoId:repo,operations:{},agentEventPollCursor:existing};
  const processEvent=vi.fn(), save=vi.fn();
  const poller=createAgentEventPoller({
   github:{getRecentAgentComments:async()=>({events:[commentEvent()],warnings:[{code:"GITHUB_AGENT_EVENT_PAGE_LIMIT"}]})},
   targets:[{projectId:"portal-governanca",repository:repo}],processEvent,
   journal:{lock:async(_,task)=>task(state,save)},requireExistingCursor:true,requireCompleteBatch:true
  });
  expect((await poller.runOnce()).targets[0]).toMatchObject({status:"retry",errorCode:"GITHUB_PARTIAL_RESULT"});
  expect(state.agentEventPollCursor).toBe(existing);
  expect(processEvent).not.toHaveBeenCalled();
  expect(save).not.toHaveBeenCalled();
 });
});


describe("colunas do quadro GitHub em português e inglês",()=>{
 it("resolve In Progress e recusa sem escolher quando também existe Em execução",async()=>{
  const board={id:"B",columns:[{id:"TODO",name:"Todo"},{id:"GOING",name:"In Progress"}],
   items:[{id:"ITEM-17",kind:"issue",number:17,columnId:"GOING"}]};
  const targets=[{projectId:"portal-governanca",repository:repo}];
  const dispatch=vi.fn(async()=>({status:"confirmed",board:structuredClone(board)}));
  const makeSync=()=>createAgentKanbanSync({allowedTargets:targets,
   getAuthorizedProjects:async()=>({projects:[{id:"portal-governanca",repositories:[{fullName:repo,nodeId:"R"}]}]}),
   domain:{dispatch},eventJournal:{lock:async(_,cb)=>cb({operations:{}},vi.fn())}});
  const args={event:{eventId:"11111111-2222-4333-8444-555555555555",eventType:"atualizacao",projectId:"portal-governanca",taskId:"issue-17"},
   source:validateAgentEventSource(source())};
  expect(await makeSync().sync(args)).toMatchObject({status:"already_in_target",columnId:"GOING"});
  board.columns.push({id:"OTHER",name:"Em execução"});
  expect(await makeSync().sync(args)).toMatchObject({status:"blocked",reason:"STATUS_COLUMN_AMBIGUOUS"});
  expect(dispatch.mock.calls.map(([,op])=>op)).toEqual(["get_board","get_board"]);
 });
});
