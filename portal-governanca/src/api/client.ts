import type {MarkerLifecycle} from "../project-status";
import {validIngressBase} from "../tools-view.js";
export type RepositoryReference={fullName:string;role:string;path?:string;defaultBranch?:string;lifecycle?:MarkerLifecycle|null;snapshot?:RepoSnapshot};
export type Project={id:string;name:string;domain:string;summary:string;repositories:RepositoryReference[]};
export type RepoSnapshot={
 fullName:string;status:string;htmlUrl?:string;isPrivate?:boolean;defaultBranch?:string;description?:string;
 pushedAt?:string;updatedAt?:string;branches?:{name:string;sha:string|null}[];branchesTruncated?:boolean;
 latestCommit?:{sha:string;message:string;date:string|null;url:string}|null;
 latestIssue?:{number:number;title:string;state:string;url:string;createdAt:string;updatedAt:string}|null;latestIssueState?:"unavailable"|"available"|"empty";
 openIssues?:{number:number;title:string;state:string;url:string;updatedAt:string;labels:string[]}[];openIssuesTruncated?:boolean;
 openPulls?:{number:number;title:string;state:string;draft:boolean;url:string;updatedAt:string;headSha:string|null;baseBranch:string|null}[];openPullsTruncated?:boolean;
 latestRelease?:{tag:string;name:string|null;publishedAt:string|null;draft:boolean;prerelease:boolean;url:string}|null;
 latestWorkflowRun?:{id:number;name:string;event:string;status:string;conclusion:string|null;createdAt:string;updatedAt:string;headSha:string;headBranch:string;url:string}|null;
 workflowRunState?:"unavailable"|"available"|"empty";releaseState?:"unavailable"|"available"|"empty";
 errors?:{code:string;message:string}[];
};
export type PortfolioSnapshot={source:string;mode:string;checkedAt:string;cache:"HIT"|"MISS"|"STALE";refreshRecommended?:boolean;
 discovery:{file:string;owner:string;scannedRepositories:number;projectsFound:number;warnings:{repository:string;code:string;message:string}[]};
 projects:Project[]};
export async function getPortfolio(refresh=false):Promise<PortfolioSnapshot>{
 const endpoint=new URL("api/v1/portfolio",document.baseURI);
 if(refresh)endpoint.searchParams.set("refresh","1");
 const response=await fetch(endpoint,{headers:{Accept:"application/json"},cache:"no-store"});
 const data=await response.json();
 if(!response.ok)throw Object.assign(new Error(data.error?.message||"HTTP "+response.status),{code:data.error?.code,status:response.status,stage:data.error?.stage});
 return data as PortfolioSnapshot;
}

export type OpenIssueSummary={
 number:number;title:string;state:"open";url:string;createdAt:string;updatedAt:string;labels:string[];summary:string;
};
export type ProjectOpenIssues={
 projectId:string;checkedAt:string;
 repositories:Array<{fullName:string;totalOpenIssues:number;issues:OpenIssueSummary[];truncated:boolean;state:"available"|"empty"}>;
};
export function getProjectOpenIssues(projectId:string):Promise<ProjectOpenIssues>{
 if(!projectId.trim()||projectId.length>120||Array.from(projectId).some(character=>character.charCodeAt(0)<32))return Promise.reject(new Error("ID de projeto inválido."));
 return apiRequest<ProjectOpenIssues>("api/v1/projects/open-issues?project="+encodeURIComponent(projectId));
}

export type RepositoryCatalogItem={fullName:string;nodeId?:string|null;defaultBranch:string;description:string;htmlUrl:string;archived:boolean;markerStatus:"available"|"registered"|"disabled"|"invalid"|"unavailable";projectId:string|null;projectName:string|null;projectDomain?:string|null;projectSummary?:string|null;role?:string|null;lifecycle?:MarkerLifecycle|null;error?:{code:string;message:string}};
export type RepositoryCatalog={owner:string;canRegister:boolean;marker:string;checkedAt?:string;updatedAt?:string;cache?:"HIT"|"MISS";warnings?:{repository:string;code:string;message:string}[];repositories:RepositoryCatalogItem[]};
async function apiRequest<T>(url:string,init?:RequestInit):Promise<T>{
 const headers:Record<string,string>={Accept:"application/json"};
 if(init?.body)headers["Content-Type"]="application/json";
 const response=await fetch(new URL(url,document.baseURI),{...init,headers,cache:"no-store"});
 const data=await response.json();
 if(!response.ok)throw Object.assign(new Error(data.error?.message||"HTTP "+response.status),{code:data.error?.code,status:response.status});
 return data as T;
}
export function getRepositorySnapshot(repositoryFullName:string):Promise<RepoSnapshot>{
 return apiRequest<RepoSnapshot>("api/v1/portfolio/repository-snapshot?repository="+encodeURIComponent(repositoryFullName));
}
export function getRepositoryCatalog(refresh=false):Promise<RepositoryCatalog>{return apiRequest<RepositoryCatalog>("api/v1/repositories"+(refresh?"?refresh=1":""));}
export function registerProject(input:{repositoryFullName:string;project:{id:string;name:string;domain:string;description:string}}):Promise<RepositoryActionResult>{
 return apiRequest<RepositoryActionResult>("api/v1/projects/register",{method:"POST",body:JSON.stringify(input)});
}
export type RepositoryActionResult={success:boolean;action:"created"|"reactivated"|"disabled"|"already_disabled";repository:string;branch:string;marker:string;projectId:string;projectName?:string;projectDomain?:string;projectSummary?:string;role?:string};
export function quickRegisterProject(repositoryFullName:string):Promise<RepositoryActionResult>{
 return apiRequest<RepositoryActionResult>("api/v1/projects/quick-register",{method:"POST",body:JSON.stringify({repositoryFullName})});
}
export function unregisterProject(repositoryFullName:string):Promise<RepositoryActionResult>{
 return apiRequest<RepositoryActionResult>("api/v1/projects/unregister",{method:"POST",body:JSON.stringify({repositoryFullName})});
}

export type SupervisorApp={slug:string;name:string;state:string;version:string|null;versionLatest:string|null;updateAvailable:boolean|null;boot:string|null;watchdog:boolean|null;ingressPanel:boolean|null;protected:boolean|null;autoUpdate:boolean|null;projectId:string|null;projectName:string|null};
export type SupervisorInventory={source:string;checkedAt:string;total:number;updatesAvailable:number;cache:"HIT"|"MISS";apps:SupervisorApp[]};
export function getSupervisorInventory(refresh=false):Promise<SupervisorInventory>{
 return apiRequest<SupervisorInventory>("api/v1/home-assistant/apps"+(refresh?"?refresh=1":""));
}

export type N8nWorkflow={id:string;name:string;active:boolean|null;createdAt:string|null;updatedAt:string|null;tags:string[];projectId:string|null};
export type N8nExecution={id:string;workflowId:string;workflowName:string|null;status:string;mode:string;startedAt:string|null;stoppedAt:string|null;waitTill:string|null};
export type N8nOverview={status:"ok"|"not_configured"|"unavailable";source:string;checkedAt:string;workflowCount?:number;activeCount?:number;inactiveCount?:number;executionCount?:number;failedExecutions?:number;workflows:N8nWorkflow[];executions:N8nExecution[];truncated?:{workflows:boolean;executions:boolean};cache?:"HIT"|"MISS";error?:{code:string;message:string}};
export async function getN8nOverview(refresh=false):Promise<N8nOverview>{
 const endpoint=new URL("api/v1/n8n/overview",document.baseURI);
 if(refresh)endpoint.searchParams.set("refresh","1");
 const response=await fetch(endpoint,{headers:{Accept:"application/json"},cache:"no-store"});
 const data=await response.json();
 if(!response.ok)throw Object.assign(new Error(data.error?.message||"HTTP "+response.status),{code:data.error?.code,status:response.status});
 return data as N8nOverview;
}

export type TimelineEvent={id:string;createdAt:string;eventId:string;occurredAt:string;confidence:"confirmed"|"estimated"|"unknown";category:string;sourceName:string;title:string;summary:string;projectId:string|null;repository:string|null;sha:string|null;sourceUrl:string|null;activeDays?:number|null;hash:string;previousHash:string};
export type ProjectTimelineResponse={events:TimelineEvent[];total:number;integrity:string;lastHash:string;serverNow?:string;timeZone?:string;collection?:{checkedAt:string;discovered:number;added:number;projectCount:number}};
export function getProjectTimeline(projectId:string):Promise<ProjectTimelineResponse>{return apiRequest<ProjectTimelineResponse>("api/v1/timeline?project="+encodeURIComponent(projectId));}
export function collectProjectTimeline(projectId:string,force=false):Promise<ProjectTimelineResponse>{return apiRequest<ProjectTimelineResponse>("api/v1/timeline/collect?project="+encodeURIComponent(projectId)+(force?"&force=1":""),{method:"POST",body:"{}"});}
export function endProjectTimeline(projectId:string):Promise<ProjectTimelineResponse>{return apiRequest<ProjectTimelineResponse>("api/v1/timeline/end",{method:"POST",body:JSON.stringify({projectId})});}
export function cancelProjectTimeline(projectId:string):Promise<ProjectTimelineResponse>{return apiRequest<ProjectTimelineResponse>("api/v1/timeline/cancel",{method:"POST",body:JSON.stringify({projectId})});}
export type PortalRecord={id:string;createdAt:string;type:"homologation"|"evidence"|"decision"|"agent_event"|"timeline_event"|"mission"|"mission_status"|"project_lifecycle";title:string;summary:string;status:string|null;projectId:string|null;repository:string|null;sha:string|null;version:string|null;environment:string|null;responsible:string|null;origin:string;evidenceKind:string|null;sourceUrl:string|null;previousHash:string;hash:string;eventId?:string|null;eventType?:string|null;agentId?:string|null;taskId?:string|null;deliverables?:string[];nextAction?:string|null;occurredAt?:string|null;confidence?:string|null;category?:string|null;sourceName?:string|null;activeDays?:number|null;missionStatus?:string|null;executionId?:string|null;runnerStatus?:string|null;dispatchError?:string|null;prompt?:string|null;productStatus?:string|null;deliveryPhase?:string|null;observedAt?:string|null};
export type ProjectPortfolioSummaries={eventsByProject:Record<string,TimelineEvent[]>;records:PortalRecord[];lifecycleRecords?:PortalRecord[];totalEvents:number;totalRecords:number;integrity:string;lastHash:string;serverNow?:string;timeZone?:string};
export function getProjectPortfolioSummaries():Promise<ProjectPortfolioSummaries>{return apiRequest<ProjectPortfolioSummaries>("api/v1/portfolio/summaries");}
export type PortalLedger={records:PortalRecord[];total:number;integrity:string;lastHash:string};
export type BuildEvidence={schemaVersion:1;kind:"supervisor-addon-build";status:"PASS";builtAt:string;source:{repository:string;commit:string};addon:{version:string;architecture:"aarch64";nodeVersion:string};designSystem:{repository:string;commit:string};lockfile:{version:3;sha256:string};tests:{runner:"Vitest";status:"PASS";total:number;passed:number;failed:number;pending:number;todo:number;totalSuites:number;passedSuites:number;failedSuites:number;durationMs:number|null};build:{designSystem:"PASS";typescript:"PASS";vite:"PASS";strategy:string}};
export function getBuildEvidence():Promise<BuildEvidence>{return apiRequest<BuildEvidence>("build-evidence.json");}
export function getPortalRecords(projectId?:string):Promise<PortalLedger>{return apiRequest<PortalLedger>("api/v1/records"+(projectId?"?project="+encodeURIComponent(projectId):""));}
export function appendPortalRecord(input:Partial<PortalRecord>):Promise<{record:PortalRecord|null;historyWarning?:string}>{return apiRequest("api/v1/records",{method:"POST",body:JSON.stringify(input)});}

export type CredentialType="password"|"api_token"|"api_key"|"ssh_key"|"certificate"|"license"|"database"|"totp"|"other";
export type CredentialStatus="active"|"rotating"|"compromised"|"revoked"|"unknown";
export type CredentialRecord={
 id:string;name:string;type:CredentialType;credentialFormat:string;provider:string;service:string;purpose:string;account:string;scope:string;
 projectIds:string[];consumers:string[];environment:string;configLocation:string;vaultItemName:string;vaultItemId:string;
 vaultState:"not_stored"|"pending"|"stored"|"unconfirmed";vaultVersion:number;
 expiresAt:string;status:CredentialStatus;responsible:string;rotationMethod:string;revokeUrl:string;notes:string;
 createdAt:string;updatedAt:string;
};
export type CredentialInput=Omit<CredentialRecord,"createdAt"|"updatedAt"|"vaultState"|"vaultVersion">;
export type CredentialAuditEvent={id:string;credentialId:string;action:string;at:string;actor:string;previousHash:string;itemHash:string;hash:string};
export type KanbanVaultItem={id:string;credentialId:string;label:string;state:string};
export type OwnerInventoryStatus={state:"ready"|"blocked"|"unavailable"|"disabled";write_enabled:boolean;risk_state?:string};
export type OwnerInventoryItem={id:string;credential:string;label:string;state:string};
export type CredentialCatalog={items:CredentialRecord[];total:number;audit:CredentialAuditEvent[];integrity:"valid";adminEnabled?:boolean;externalProfilesEnabled?:boolean;ownerInventoryEnabled?:boolean;ownerInventoryStatus?:OwnerInventoryStatus;ownerInventoryItems?:OwnerInventoryItem[];kanbanManualVaultEnabled?:boolean;kanbanVaultItems?:KanbanVaultItem[]};
export type ExternalProfileReceipt={
 profiles?:Array<{id:string;label:string;state:string}>;
 id?:string;
 state?:string;
};
export function applyExternalProfileOperation(input:Record<string,unknown>):Promise<ExternalProfileReceipt>{
 return apiRequest("api/v1/credentials/external-profiles",{method:"POST",body:JSON.stringify(input)});
}
export function getCredentialCatalog(projectId?:string):Promise<CredentialCatalog>{
 return apiRequest<CredentialCatalog>("api/v1/credentials"+(projectId?"?project="+encodeURIComponent(projectId):""));
}
export function storeKanbanCredential(credentialId:"github-pat-positive"|"github-pat-negative",value:string,expiresAt=""):Promise<{credentialId:string;state:"stored";version:1;item:CredentialRecord}>{
 return apiRequest("api/v1/credentials/kanban-manual",{method:"POST",body:JSON.stringify({credentialId,value,expiresAt})});
}
export function storeCredential(input:CredentialInput,secret:string):Promise<{item:CredentialRecord;action:"created"|"updated";vault:{state:"stored";version:1}}>{
 return apiRequest("api/v1/credentials/store",{method:"POST",body:JSON.stringify({input,secret})});
}
export function saveCredential(input:CredentialInput):Promise<{item:CredentialRecord;action:"created"|"updated"}>{
 return apiRequest<{item:CredentialRecord;action:"created"|"updated"}>("api/v1/credentials",{method:"POST",body:JSON.stringify(input)});
}
export function setCredentialStatus(id:string,status:CredentialStatus):Promise<{item:CredentialRecord}>{
 return apiRequest<{item:CredentialRecord}>("api/v1/credentials/status",{method:"POST",body:JSON.stringify({id,status})});
}

export type AgentEvent={id:string;createdAt:string;type:"agent_event";title:string;summary:string;projectId:string|null;eventId:string;eventType:"inicio"|"atualizacao"|"conclusao"|"impedimento"|"bastao";agentId:string;taskId:string;deliverables:string[];nextAction:string|null;responsible:string;origin:string;hash:string;previousHash:string};
export type AgentEventsResponse={events:AgentEvent[];total:number;lastUpdated:string|null;centralHistoryUnavailable?:boolean};
export function mergeAgentEvents(legacy:AgentEventsResponse, central:AgentEventsResponse, limit:number):AgentEventsResponse{
 const byId=new Map<string,AgentEvent>();
 const ts=(value:string|null)=>value===null?0:Date.parse(value)||0;
 for(const event of [...legacy.events,...central.events]){
  const previous=byId.get(event.eventId);
  if(!previous||ts(event.createdAt)>ts(previous.createdAt))byId.set(event.eventId,event);
 }
 const events=Array.from(byId.values()).sort((x,y)=>ts(y.createdAt)-ts(x.createdAt)||x.eventId.localeCompare(y.eventId));
 const dates=[legacy.lastUpdated,central.lastUpdated].sort((x,y)=>ts(y)-ts(x));
 return{events:events.slice(0,limit),
  total:events.length+Math.max(0,legacy.total-legacy.events.length)+Math.max(0,central.total-central.events.length),
  lastUpdated:dates[0]??null};
}
export async function getAgentEvents(params?:{project?:string;agent?:string;limit?:number}):Promise<AgentEventsResponse>{
 const limit=Math.min(Math.max(params?.limit??50,1),500);
 const search=new URLSearchParams({limit:"500"});
 if(params?.project)search.set("project",params.project);
 const central=async():Promise<AgentEventsResponse>=>{
  const signal=AbortSignal.timeout(5000);
  const target=await apiRequest<{id:string;ingressBase:string}>("api/v1/tools/central-kanban",{signal,redirect:"error"});
  if(target.id!=="central-kanban"||!validIngressBase(target.ingressBase))throw new Error("Invalid event history source");
  const result=await apiRequest<AgentEventsResponse>(target.ingressBase+"api/v1/agent-events?"+search.toString(),{signal,redirect:"error"});
  if(!Array.isArray(result.events)||!Number.isInteger(result.total)||result.total<result.events.length)throw new Error("Invalid event history");
  if(!params?.agent)return result;
  const events=result.events.filter(event=>event.agentId===params.agent);
  return {events,total:events.length,lastUpdated:events[0]?.createdAt??null};
 };
 const extended=new URLSearchParams(search);
 if(params?.agent)extended.set("agent",params.agent);
 const [older,newer]=await Promise.all([apiRequest<AgentEventsResponse>("api/v1/agent-events?"+extended.toString()), central().catch(()=>null)]);
 return newer?mergeAgentEvents(older,newer,limit):{...older,events:older.events.slice(0,limit),centralHistoryUnavailable:true};
}

export type SystemStatus={checkedAt:string;github:{configured:boolean;registrationConfigured:boolean;status:string};homeAssistant:{bridgeConfigured:boolean;status:string};n8n:{configured:boolean;status:string};agentProtocol:{status:string;totalEvents:number;lastEventAt:string|null}};
export function getSystemStatus():Promise<SystemStatus>{return apiRequest<SystemStatus>("api/v1/system-status");}

export type PortalMission={id:string;createdAt:string;title:string;summary:string;projectId:string|null;repository:string|null;prompt:string;missionStatus:"received"|"dispatched"|"planning"|"planned"|"partial"|"blocked"|"cancelled"|"dispatch_blocked";executionId:string|null;runnerStatus:string|null;dispatchError:string|null;planStatus:"PLANNED"|"PARTIAL"|"BLOCKED_SCOPE"|null;selectedCount:number|null;reusedCount:number|null;omittedCount:number|null;planDigest:string|null;receiptDigest:string|null;testsExecutionPerformed:boolean|null;authorizationVerified:boolean|null;nextRunnerAction:string|null;dispatchUpdatedAt:string|null};
export type MissionsResponse={missions:PortalMission[];total:number;lastUpdated:string|null};
export function getMissions(projectId?:string):Promise<MissionsResponse>{return apiRequest<MissionsResponse>("api/v1/missions"+(projectId?"?project="+encodeURIComponent(projectId):""));}
export function createMission(input:{prompt:string;projectId:string;repository?:string}):Promise<{mission:PortalMission;dispatch:{status:"dispatched"|"blocked";executionId?:string;runnerStatus?:string;code?:string}}>{
 return apiRequest<{mission:PortalMission;dispatch:{status:"dispatched"|"blocked";executionId?:string;runnerStatus?:string;code?:string}}>("api/v1/missions",{method:"POST",body:JSON.stringify(input)});
}


export function runCredentialOperation(operation: Record<string,string>):Promise<unknown>{
 return apiRequest("api/v1/credentials/admin",{
  method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(operation)
 });
}
