import {chmod,mkdtemp,rm,writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {expect,it,vi} from "vitest";
import {kanbanCredentialProfileId} from "../server/kanban-credential-intake.mjs";

const provider=vi.hoisted(()=>vi.fn(config=>async()=>config.profile));
vi.mock("../server/external-credential-client.mjs",()=>({createExternalCredentialProvider:provider}));
import {
 createKanbanG6McpHandler,createKanbanMcpComposition,KANBAN_G6_CONTRACT,KANBAN_G6_TARGET
} from "../server/kanban-g6-runtime.mjs";

const g6Grant={...KANBAN_G6_TARGET,tokenHash:"b".repeat(64),expiresAt:2000,operations:["discover"]};
const noop=()=>{};

async function credentialDirectory(){
 const directory=await mkdtemp(join(tmpdir(),"kanban-g6-credentials-"));
 await chmod(directory,0o700);
 for(const [name,value] of [
  ["origin","https://openbao.example.internal:8444\n"],
  ["ca.pem","test-ca"],["client.pem","test-client"],["client-key.pem","test-private-key"]
 ])await writeFile(join(directory,name),value,{mode:0o600});
 return directory;
}

it("loads only the G6 contract and builds two distinct scoped credential providers",async()=>{
 const directory=await credentialDirectory();
 try{
  const readGrants=vi.fn(async contract=>({version:1,grants:[g6Grant]}));
  const adapter=await createKanbanG6McpHandler({
   directory,journalDirectory:join(directory,"journal"),credentialAdmin:{readGrants},
   readJson:async req=>req.body,sendJson:noop,fetchImpl:async()=>{throw Error("unexpected network call");},now:()=>1000
  });
  await expect(adapter.loadGrants()).resolves.toEqual([g6Grant]);
  expect(readGrants).toHaveBeenCalledWith(KANBAN_G6_CONTRACT);
  expect(adapter.domain).toBeTruthy();
  expect(provider).toHaveBeenCalledTimes(2);
  const calls=provider.mock.calls.map(([value])=>value);
  expect(calls[0]).toMatchObject({
   profile:kanbanCredentialProfileId("github-pat-positive"),audience:"kanban-g6-isolated",
   scope:["project","repo"],origin:"https://openbao.example.internal:8444"
  });
  expect(calls[1]).toMatchObject({
   profile:kanbanCredentialProfileId("github-pat-negative"),audience:"kanban-g6-isolated",
   scope:["project"],origin:"https://openbao.example.internal:8444"
  });
  expect(calls[0].profile).not.toBe(calls[1].profile);
 }finally{await rm(directory,{recursive:true,force:true});}
});

it("fails closed for insecure or missing consumer identity material",async()=>{
 const directory=await credentialDirectory();
 try{
  await chmod(directory,0o755);
  await expect(createKanbanG6McpHandler({
   directory,journalDirectory:join(directory,"journal"),credentialAdmin:{readGrants:async()=>({version:1,grants:[]})},
   readJson:async req=>req.body,sendJson:noop
  })).rejects.toThrow("KANBAN_G6_CREDENTIAL_DIRECTORY_INVALID");
 }finally{await rm(directory,{recursive:true,force:true});}
 await expect(createKanbanG6McpHandler({
  directory:join(tmpdir(),"missing-kanban-g6-consumer"),journalDirectory:join(tmpdir(),"journal"),
  credentialAdmin:{readGrants:async()=>({version:1,grants:[]})},readJson:async req=>req.body,sendJson:noop
 })).rejects.toThrow();
});

it("combines separate grants and dispatches each project to its own domain",async()=>{
 const legacyGrant={actor:"test-agent",projectId:"portal-test",repository:"mmcromero/portal-test",
  repositoryId:"R_LEGACY",tokenHash:"a".repeat(64),expiresAt:2000,operations:["discover"]};
 const legacyDomain={dispatch:vi.fn(async()=>({status:"legacy"}))};
 const g6Domain={dispatch:vi.fn(async()=>({status:"g6"}))};
 const g6Adapter={domain:g6Domain,loadGrants:vi.fn(async()=>[g6Grant]),preflight:vi.fn(async()=>({status:"confirmed"}))};
 const composition=createKanbanMcpComposition({legacyDomain,legacyLoadGrants:async()=>[legacyGrant],g6Adapter});
 await expect(composition.loadGrants()).resolves.toEqual([legacyGrant,g6Grant]);
 await expect(composition.domain.dispatch(g6Grant,"discover",{})).resolves.toEqual({status:"g6"});
 expect(g6Adapter.preflight).toHaveBeenCalledTimes(1);
 expect(g6Domain.dispatch).toHaveBeenCalledWith(g6Grant,"discover",{});
 await expect(composition.domain.dispatch(legacyGrant,"discover",{})).resolves.toEqual({status:"legacy"});
 expect(legacyDomain.dispatch).toHaveBeenCalledWith(legacyGrant,"discover",{});
});

it("rejects duplicate bearer bindings and refuses an unconfigured G6 scope",async()=>{
 const legacyGrant={actor:"test-agent",projectId:"portal-test",repository:"mmcromero/portal-test",
  repositoryId:"R_LEGACY",tokenHash:"a".repeat(64),expiresAt:2000,operations:["discover"]};
 const duplicate={...g6Grant,tokenHash:legacyGrant.tokenHash};
 const composition=createKanbanMcpComposition({
  legacyDomain:{dispatch:async()=>({status:"legacy"})},legacyLoadGrants:async()=>[legacyGrant],
  g6Adapter:{domain:{dispatch:async()=>({status:"g6"})},preflight:async()=>{},loadGrants:async()=>[duplicate]}
 });
 await expect(composition.loadGrants()).rejects.toThrow();
 const legacyOnly=createKanbanMcpComposition({legacyDomain:{dispatch:async()=>({status:"legacy"})},legacyLoadGrants:async()=>[legacyGrant]});
 await expect(legacyOnly.domain.dispatch(g6Grant,"discover",{})).rejects.toMatchObject({code:"PROJECT_SCOPE_FORBIDDEN"});
});
