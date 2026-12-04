import {describe,expect,it,vi} from "vitest";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createIsolatedKanban} from "../server/isolated-kanban.mjs";

vi.mock("../server/external-credential-client.mjs",()=>({
 createExternalCredentialProvider:({profile})=>async()=>profile
}));
const target={projectId:"isolated-fixture",repository:"mmcromero/isolated-fixture",repositoryId:"R_fixture",actor:"fixture-agent"};
const profile=(name)=>({profile:name,audience:"fixture"});
const response=(data,scopes,errors)=>new Response(JSON.stringify({data,errors}),{headers:{"x-oauth-scopes":scopes}});
const viewer={id:"owner-fixture",login:"mmcromero"};
const node={id:target.repositoryId,nameWithOwner:target.repository,isPrivate:true,isArchived:false,owner:viewer};

describe("preflight isolado do Kanban",()=>{
 it("não aceita perfil duplicado ou grant de outro alvo",async()=>{
  expect(()=>createIsolatedKanban({target,positive:profile("same"),negative:profile("same"),journalDirectory:"fixture"})).toThrow();
  const test=createIsolatedKanban({target,positive:profile("pos"),negative:profile("neg"),journalDirectory:"fixture"});
  expect(()=>test.domain.dispatch({...target,repository:"mmcromero/outra-fixture"},"discover",{})).toThrow();
 });
 it("exige recusa explícita pelo upstream para provar o perfil negativo",async()=>{
  const fetchImpl=vi.fn(async (_,request)=>{
   expect(JSON.parse(request.body).query.startsWith("query")).toBe(true);
   if(request.headers.Authorization==="Bearer pos")return response({viewer,node},"repo, project");
   return response({viewer,node:null},"project",[{type:"RATE_LIMITED",path:["node"]}]);
  });
  const test=createIsolatedKanban({target,positive:profile("pos"),negative:profile("neg"),journalDirectory:"fixture",fetchImpl});
  await expect(test.preflight()).rejects.toThrow("KANBAN_ISOLATED_NOT_CONFIRMED");
  expect(fetchImpl).toHaveBeenCalledTimes(2);
 });
 it("prova o alvo e a ausência inicial sem operações de escrita",async()=>{
  const journal=await mkdtemp(join(tmpdir(),"g6-preflight-"));
  const fetchImpl=vi.fn(async (_,request)=>{
   const {query,variables}=JSON.parse(request.body);
   expect(query.trim().startsWith("query")).toBe(true);
   if(request.headers.Authorization==="Bearer neg")return response({viewer,node:null},"project",[{type:"NOT_FOUND",path:["node"]}]);
   if(variables.id)return response({viewer,node},"repo, project");
   return response({user:{projectsV2:{nodes:[],pageInfo:{hasNextPage:false,endCursor:null}}}},"repo, project");
  });
  try{
   const test=createIsolatedKanban({target,positive:profile("pos"),negative:profile("neg"),journalDirectory:journal,fetchImpl});
   await expect(test.preflight()).resolves.toEqual({repository:target.repository,repositoryId:target.repositoryId,
    private:true,initialBoardAbsent:true,positiveAccess:true,negativeDenied:true});
  }finally{await rm(journal,{recursive:true,force:true});}
 });
});
