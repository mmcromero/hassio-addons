import {lstat} from "node:fs/promises";
import path from "node:path";
import {kanbanCredentialDefinition,kanbanCredentialProfileId} from "./kanban-credential-intake.mjs";
import {readPrivate} from "./credential-admin.mjs";
import {createIsolatedKanbanMcpHandler} from "./isolated-kanban-mcp.mjs";
import {parseKanbanGrants} from "./kanban-mcp.mjs";

export const KANBAN_G6_CONTRACT="kanban-g6-isolated";
export const KANBAN_G6_TARGET=Object.freeze({
 actor:"homologacao-g6-17",
 projectId:"poc-kanban-mcp-g6-002",
 repository:"mmcromero/poc-kanban-mcp-g6-002",
 repositoryId:"R_kgDOWGHK8w"
});
const audience="kanban-g6-isolated";
const require=(ok,code="KANBAN_G6_CONFIGURATION_INVALID")=>{if(!ok)throw Error(code);};

/**
 * Compose the isolated G6 fixture from private, separately provisioned consumer
 * mTLS material. Never reuse the owner/admin certificate or Supervisor options.
 */
export async function createKanbanG6McpHandler({
 directory,journalDirectory,credentialAdmin,readJson,sendJson,fetchImpl=fetch,now=Date.now
}){
 require(typeof directory==="string"&&directory.length>0);
 require(typeof journalDirectory==="string"&&journalDirectory.length>0);
 require(typeof credentialAdmin?.readGrants==="function");
 require(typeof readJson==="function"&&typeof sendJson==="function");
 const info=await lstat(directory);
 require(info.isDirectory()&&info.uid===process.getuid()&&(info.mode&0o077)===0,"KANBAN_G6_CREDENTIAL_DIRECTORY_INVALID");
 const [origin,ca,cert,key]=await Promise.all([
  readPrivate(path.join(directory,"origin"),512).then(value=>value.toString("utf8").trim()),
  readPrivate(path.join(directory,"ca.pem"),65536),
  readPrivate(path.join(directory,"client.pem"),65536),
  readPrivate(path.join(directory,"client-key.pem"),65536)
 ]);
 const positiveDefinition=kanbanCredentialDefinition("github-pat-positive");
 const negativeDefinition=kanbanCredentialDefinition("github-pat-negative");
 require(positiveDefinition&&negativeDefinition);
 const providerConfig=definition=>({
  origin,profile:kanbanCredentialProfileId(definition.credential),audience,
  scope:[...definition.scope],ca,cert,key
 });
 const positive=providerConfig(positiveDefinition);
 const negative=providerConfig(negativeDefinition);
 require(positive.profile&&negative.profile&&positive.profile!==negative.profile);
 const loadGrants=async()=>{
  const reply=await credentialAdmin.readGrants(KANBAN_G6_CONTRACT);
  const grants=parseKanbanGrants(JSON.stringify(reply));
  require(grants.length<=1,"KANBAN_G6_GRANT_SCOPE_INVALID");
  return grants;
 };
 return createIsolatedKanbanMcpHandler({
  target:KANBAN_G6_TARGET,positive,negative,journalDirectory,loadGrants,
  readJson,sendJson,fetchImpl,now
 });
}

const deny=()=>{throw Object.assign(new Error("PROJECT_SCOPE_FORBIDDEN"),{guard:true,code:"PROJECT_SCOPE_FORBIDDEN"});};

/**
 * Keep legacy and G6 grants on the same private MCP endpoint, but route each
 * authenticated grant to its own project-bound domain. A grant never spans
 * projects; the G6 preflight runs before its first domain operation.
 */
export function createKanbanMcpComposition({legacyDomain=null,legacyLoadGrants=null,g6Adapter=null}={}){
 if(!legacyDomain&&!g6Adapter)throw Error("KANBAN_MCP_DOMAIN_UNAVAILABLE");
 if(legacyLoadGrants!==null&&typeof legacyLoadGrants!=="function")throw Error("KANBAN_MCP_GRANTS_INVALID");
 if(g6Adapter&&(!g6Adapter.domain||typeof g6Adapter.domain.dispatch!=="function"||
    typeof g6Adapter.preflight!=="function"||typeof g6Adapter.loadGrants!=="function"))
  throw Error("KANBAN_G6_ADAPTER_INVALID");
 async function loadGrants(){
  const legacy=legacyLoadGrants?await legacyLoadGrants():[];
  const g6=g6Adapter?await g6Adapter.loadGrants():[];
  return parseKanbanGrants(JSON.stringify({version:1,grants:[...legacy,...g6]}));
 }
 const domain={async dispatch(scope,operation,args){
  if(scope?.projectId===KANBAN_G6_TARGET.projectId){
   if(!g6Adapter)deny();
   await g6Adapter.preflight();
   return g6Adapter.domain.dispatch(scope,operation,args);
  }
  if(!legacyDomain)deny();
  return legacyDomain.dispatch(scope,operation,args);
 }};
 return {domain,loadGrants};
}
