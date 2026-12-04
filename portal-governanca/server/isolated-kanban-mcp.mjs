import {agentOperations} from "./kanban-agent.mjs";
import {createKanbanMcpHandler} from "./kanban-mcp.mjs";
import {createIsolatedKanban} from "./isolated-kanban.mjs";

const KEYS=["actor","projectId","repository","repositoryId","tokenHash","expiresAt","operations"];
const exact=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===[...k].sort().join(",");
const require=(ok,code="KANBAN_G6_CONFIGURATION_INVALID")=>{if(!ok)throw Error(code);};

/**
 * Reuses the Portal's MCP 2025-11-25 transport for the isolated G6 domain.
 * No listener is opened here. The runtime must expose it only behind its
 * existing private TLS/peer boundary and only after preflight succeeds.
 */
export function createIsolatedKanbanMcpHandler({
 target,positive,negative,journalDirectory,loadGrants,readJson,sendJson,fetchImpl=fetch,now=Date.now
}){
 require(typeof loadGrants==="function"&&typeof readJson==="function"&&typeof sendJson==="function");
 const config=structuredClone(target);
 const isolated=createIsolatedKanban({target:config,positive,negative,journalDirectory,fetchImpl,now});
 let preflightPromise=null,preflightReceipt=null;

 async function scopedGrants(){
  const grants=await loadGrants();
  require(Array.isArray(grants)&&grants.length<=1,"KANBAN_G6_GRANT_SCOPE_INVALID");
  if(!grants.length)return [];
  const [g]=grants;
  require(exact(g,KEYS)&&g.actor===config.actor&&g.projectId===config.projectId&&
   g.repository===config.repository&&g.repositoryId===config.repositoryId&&
   Array.isArray(g.operations)&&g.operations.length>0&&g.operations.includes("discover")&&
   new Set(g.operations).size===g.operations.length&&g.operations.every(op=>agentOperations.includes(op)),
   "KANBAN_G6_GRANT_SCOPE_INVALID");
  return grants;
 }
 const protocol=createKanbanMcpHandler({domain:isolated.domain,loadGrants:scopedGrants,readJson,sendJson,now});

 async function preflight(){
  if(preflightReceipt)return structuredClone(preflightReceipt);
  if(!preflightPromise)preflightPromise=isolated.preflight().then(value=>{
   preflightReceipt=Object.freeze(structuredClone(value));
   return structuredClone(preflightReceipt);
  }).catch(error=>{preflightPromise=null;throw error;});
  return preflightPromise;
 }
 async function handle(req,res){
  if(!preflightReceipt)return sendJson(res,503,{error:{code:"KANBAN_G6_PREFLIGHT_REQUIRED"}},{"Cache-Control":"no-store"});
  return protocol(req,res);
 }
 return {handle,preflight,operations:agentOperations,domain:isolated.domain,loadGrants:scopedGrants};
}
