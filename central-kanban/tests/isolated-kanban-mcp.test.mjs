import {createHash} from "node:crypto";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {expect,it,vi} from "vitest";
import {createIsolatedKanbanMcpHandler} from "../server/isolated-kanban-mcp.mjs";

vi.mock("../server/external-credential-client.mjs",()=>({
 createExternalCredentialProvider:({profile})=>async()=>profile
}));

const target={actor:"g6-agent",projectId:"poc-kanban-mcp-g6-002",
 repository:"mmcromero/poc-kanban-mcp-g6-002",repositoryId:"R_kgDOWGHK8w"};
const positive={profile:"a".repeat(32),audience:"kanban-g6-isolated",scope:["project","repo"]};
const negative={profile:"b".repeat(32),audience:"kanban-g6-isolated",scope:["project"]};
const bearer="c".repeat(64),viewer={id:"OWNER",login:"mmcromero"};
const repo={id:target.repositoryId,nameWithOwner:target.repository,isPrivate:true,isArchived:false,owner:viewer};
const response=(data,scopes,errors=[])=>new Response(JSON.stringify({data,errors}),{
 status:200,headers:{"x-oauth-scopes":scopes}
});

it("gates MCP behind positive/negative preflight and one exact G6 grant",async()=>{
 const directory=await mkdtemp(join(tmpdir(),"kanban-g6-mcp-"));
 let grants=[{...target,tokenHash:createHash("sha256").update(bearer).digest("hex"),
  expiresAt:2000,operations:["discover","get_board","ensure_board"]}];
 let grantReads=0,requests=0;
 const fetchImpl=async(url,input)=>{
  requests++;
  expect(url).toBe("https://api.github.com/graphql");
  const query=JSON.parse(input.body).query,auth=input.headers.Authorization;
  if(auth==="Bearer "+negative.profile)
   return response({viewer,node:null},"project",[{type:"NOT_FOUND",path:["node"]}]);
  expect(auth).toBe("Bearer "+positive.profile);
  if(query.includes("projectsV2"))
   return response({user:{projectsV2:{nodes:[],pageInfo:{hasNextPage:false,endCursor:null}}}},"project, repo");
  return response({viewer,node:repo},"project, repo");
 };
 const loadGrants=async()=>{grantReads++;return grants;};
 const readJson=async req=>req.body;
 const sendJson=(res,status,body,headers)=>Object.assign(res,{status,body,headers});
 const receiver=createIsolatedKanbanMcpHandler({target,positive,negative,journalDirectory:directory,
  loadGrants,readJson,sendJson,fetchImpl,now:()=>1000});
 let sequence=0;
 const send=async(method,params={},session,notification=false)=>{
  const res={writeHead(status,headers){this.status=status;this.headers=headers;},end(){this.ended=true;}};
  const headers={authorization:"Bearer "+bearer};
  if(session){headers["mcp-session-id"]=session;headers["mcp-protocol-version"]="2025-11-25";}
  const body={jsonrpc:"2.0",...(notification?{}:{id:++sequence}),method,params};
  await receiver.handle({method:"POST",headers,body},res);
  return res;
 };
 try{
  expect((await send("initialize",{protocolVersion:"2025-11-25"})).status).toBe(503);
  expect(grantReads).toBe(0);
  await expect(receiver.preflight()).resolves.toEqual({repository:target.repository,
   repositoryId:target.repositoryId,private:true,initialBoardAbsent:true,positiveAccess:true,negativeDenied:true});
  const beforeProtocol=requests;
  const init=await send("initialize",{protocolVersion:"2025-11-25"});
  expect(init.status).toBe(200);
  const session=init.headers["Mcp-Session-Id"];
  expect(session).toBeTruthy();
  expect((await send("notifications/initialized",{},session,true)).status).toBe(202);
  const listed=await send("tools/list",{},session);
  expect(listed.status).toBe(200);
  expect(listed.body.result.tools.map(x=>x.name)).toEqual([
   "kanban_discover","kanban_get_board","kanban_ensure_board"
  ]);
  const discovered=await send("tools/call",{name:"kanban_discover",arguments:{}},session);
  expect(discovered.status).toBe(200);
  expect(JSON.parse(discovered.body.result.content[0].text)).toMatchObject({
   status:"confirmed",repository:target.repository,boardId:null
  });
  expect(requests).toBeGreaterThan(beforeProtocol);
  const callsBeforeInvalidGrant=requests;
  grants=[{...grants[0],repository:"mmcromero/poc-kanban-mcp-001"}];
  expect((await send("tools/list",{},session)).status).toBe(503);
  expect(requests).toBe(callsBeforeInvalidGrant);
  grants=[];
  expect((await send("tools/list",{},session)).status).toBe(401);
 }finally{
  await rm(directory,{recursive:true,force:true});
 }
});
