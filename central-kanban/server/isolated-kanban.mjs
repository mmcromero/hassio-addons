import {createAgentJournal,agentOperations} from "./kanban-agent.mjs";
import {createProjectKanbanClient} from "./kanban.mjs";
import {createExternalCredentialProvider} from "./external-credential-client.mjs";

const QUERY="query($id:ID!){viewer{login} node(id:$id){... on Repository{id nameWithOwner isPrivate isArchived}}}";
function require(ok){if(!ok)throw Error("KANBAN_ISOLATED_NOT_CONFIRMED");}

export function createIsolatedKanban({target,positive,negative,journalDirectory,fetchImpl=fetch,now=Date.now}){
 const {projectId,repository,repositoryId,actor}=target;
 require(typeof journalDirectory==="string"&&journalDirectory.length>0);
 require(typeof projectId==="string"&&/^[a-z0-9][a-z0-9_-]{0,79}$/.test(projectId)&&
  typeof repository==="string"&&/^mmcromero\/[A-Za-z0-9_.-]+$/.test(repository)&&
  typeof repositoryId==="string"&&/^[A-Za-z0-9_-]{1,200}$/.test(repositoryId)&&
  typeof actor==="string"&&/^[a-z0-9][a-z0-9_-]{0,79}$/.test(actor));
 require(positive.profile!==negative.profile&&positive.audience===negative.audience);
 const getPositive=createExternalCredentialProvider({...positive,now});
 const getNegative=createExternalCredentialProvider({...negative,now});
 const getPortfolio=async()=>({projects:[{id:projectId,name:projectId,repositories:[{fullName:repository,nodeId:repositoryId}]}]});
 const client=createProjectKanbanClient({getProjectsToken:getPositive,getPortfolio,fetchImpl,now});
 const scoped=client.agentDomain(createAgentJournal(journalDirectory),{requireInitialAbsence:true});
 const domain={dispatch(scope,operation,args){
  require(scope?.actor===actor&&scope.projectId===projectId&&scope.repository===repository&&scope.repositoryId===repositoryId);
  return scoped.dispatch(scope,operation,args);
 }};

 async function probe(provider,positiveTest){
  const response=await fetchImpl("https://api.github.com/graphql",{
   method:"POST",redirect:"error",signal:AbortSignal.timeout(15000),
   headers:{Authorization:"Bearer "+await provider(),"Content-Type":"application/json","User-Agent":"portal-governanca-kanban-qa"},
   body:JSON.stringify({query:QUERY,variables:{id:repositoryId}})
  });
  const scopes=(response.headers.get("x-oauth-scopes")??"").split(",").map(scope=>scope.trim());
  require(response.ok&&scopes.includes("project")&&scopes.includes("repo")===positiveTest);
  const reply=await response.json(),data=reply?.data;
  require(data?.viewer?.login==="mmcromero");
  if(positiveTest){
   require((reply.errors?.length??0)===0&&data.node?.id===repositoryId&&data.node.nameWithOwner===repository&&
    data.node.isPrivate===true&&data.node.isArchived===false);
  }else{
   require(data.node===null&&Array.isArray(reply.errors)&&reply.errors.length===1&&
    ["FORBIDDEN","NOT_FOUND"].includes(reply.errors[0].type??reply.errors[0].extensions?.type)&&
    JSON.stringify(reply.errors[0].path)==='["node"]');
  }
 }

 async function preflight(){
  try{
   await probe(getPositive,true);
   await probe(getNegative,false);
   const read=await domain.dispatch({projectId,repository,repositoryId,actor,
    expiresAt:now()+60_000,operations:["discover"]},"discover",{});
   require(read.status==="confirmed"&&read.repository===repository&&read.boardId===null);
   return {repository,repositoryId,private:true,initialBoardAbsent:true,positiveAccess:true,negativeDenied:true};
  }catch{throw Error("KANBAN_ISOLATED_NOT_CONFIRMED");}
 }

 return {domain,preflight,operations:agentOperations};
}
