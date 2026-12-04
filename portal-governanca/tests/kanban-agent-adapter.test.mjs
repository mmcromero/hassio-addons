import {it,expect} from 'vitest';
import {createProjectKanbanClient} from '../server/kanban.mjs';
async function runAdapterContract(createProjectKanbanClient){
 const checks=[];const ok=(name,v)=>{if(!v)throw Error("FAIL "+name);checks.push(name)};
 let requests=[],scopes="project, repo",foreign=false,complete=true,registered=true,wrongPage='',duplicateBoard=false;
 const owner={id:"OWNER_ID",login:"mmcromero"},rid="REPO_ID",bid="BOARD_ID",repoName="mmcromero/demo";
 const conn=nodes=>({nodes,pageInfo:{hasNextPage:false,endCursor:null}});
 const board={id:bid,title:"Kanban demo",public:false,closed:false,owner,number:1,url:"https://github.com/users/mmcromero/projects/1"};
 const data=async(query,v)=>{
  if(query.includes("viewer{id login}"))return {viewer:owner,node:{id:rid,nameWithOwner:repoName,isPrivate:true,isArchived:false,owner}};
  if(query.includes("projectsV2(first:50"))return {user:{projectsV2:{...conn(Array.from({length:duplicateBoard?2:1},()=>({...board,repositories:conn([{id:rid,nameWithOwner:repoName},...(foreign?[{id:"FOREIGN",nameWithOwner:"mmcromero/other"}]:[])])}))),pageInfo:{hasNextPage:!complete,endCursor:null}}}};
  if(query.includes("owner{... on User"))return {node:{...board,repositories:conn([{id:rid,nameWithOwner:repoName}])}};
  if(query.includes("fields(first:50"))return {node:{id:wrongPage==="fields"?"OTHER":bid,fields:conn([{id:"FIELD",name:"Status",options:[{id:"COL",name:"A fazer",color:"BLUE",description:""}]}])}};
  if(query.includes("items(first:100"))return {node:{id:wrongPage==="items"?"OTHER":bid,items:conn([])}};
  throw Error("unexpected query");
 };
 const fetchImpl=async(url,init)=>{const p=JSON.parse(init.body);requests.push(p.query);return {ok:true,status:200,headers:{get:k=>k==="x-oauth-scopes"?scopes:null},json:async()=>({data:await data(p.query,p.variables)})}};
 const client=createProjectKanbanClient({projectsToken:"SYNTHETIC_ONLY",fetchImpl,getPortfolio:async()=>({projects:[]}),getAgentPortfolio:async()=>({projects:registered?[{id:"demo",name:"Demo",repositories:[{fullName:repoName,nodeId:rid}]}]:[]})});
 const state={version:1,repoId:rid,operations:{}},domain=client.agentDomain({lock:async(repo,task)=>task(state,async()=>{})});
 const g={actor:"agent",projectId:"demo",repository:repoName,repositoryId:rid,expiresAt:Date.now()+60000,operations:["discover","get_board","ensure_board"]};
 const first=await domain.dispatch(g,"discover",{});if(first.boardId!==bid)throw Error("first: "+JSON.stringify(first)+" "+requests.map(x=>x.slice(0,80)).join("|"));ok("fresh registered scope",first.boardId===bid);
 ok("strict board read",(await domain.dispatch(g,"get_board",{})).board?.id===bid);
 ok("reuse linked board",(await domain.dispatch(g,"ensure_board",{operationId:"ensure-001"})).status==="already_present");
 scopes="read:project, repo";ok("insufficient credential denied",(await domain.dispatch(g,"discover",{})).reason==="PROJECTS_CREDENTIAL_UNPROVED");scopes="project, repo";
 foreign=true;ok("foreign linkage denied",(await domain.dispatch(g,"discover",{})).reason==="BOARD_SCOPE_CONFLICT");foreign=false;
 complete=false;ok("partial inventory denied",(await domain.dispatch(g,"discover",{})).reason==="INVENTORY_INDETERMINATE");complete=true;
 registered=false;ok("not registered denied",(await domain.dispatch(g,"discover",{})).status!=="confirmed");registered=true;
 wrongPage="fields";ok("foreign fields page denied",(await domain.dispatch(g,"get_board",{})).reason==="BOARD_SCOPE_CONFLICT");
 wrongPage="items";ok("foreign items page denied",(await domain.dispatch(g,"get_board",{})).reason==="BOARD_SCOPE_CONFLICT");wrongPage="";
 duplicateBoard=true;ok("duplicate inventory denied",(await domain.dispatch(g,"discover",{})).reason==="INVENTORY_INDETERMINATE");duplicateBoard=false;
 ok("no upstream mutation",requests.every(q=>q.startsWith("query")));
 return checks;
}
it('uses fresh repository discovery and shared client for agent isolation',async()=>expect(await runAdapterContract(createProjectKanbanClient)).toHaveLength(11));
