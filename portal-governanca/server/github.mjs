import {normalizeProjectLifecycle,selectLifecycleRepository,makeLifecyclePatch} from "./project-lifecycle.mjs";
import {assessPortfolioSnapshot,createPortfolioCache} from "./portfolio-cache.mjs";
import {createRepositoryCatalogCache} from "./repository-catalog-cache.mjs";
import {createProjectLogoLookup} from "./project-logo.mjs";
const API_ROOT="https://api.github.com";
const API_VERSION="2022-11-28";
const OWNER="mmcromero";
const MARKER=".portal-governanca.json";
export class GitHubApiError extends Error{
 constructor(message,status=502,code="GITHUB_API_ERROR"){super(message);this.name="GitHubApiError";this.status=status;this.code=code;}
}
export function createGitHubClient({token,writeToken="",fetchImpl=fetch,cacheMs=60_000,cacheFilePath="",repositoryCatalogCacheFilePath="",now=()=>new Date(),clock=Date.now,sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms)),logImpl=record=>process.stdout.write("[github-cache] "+JSON.stringify(record)+String.fromCharCode(10))}){
 let cached=null,inFlight=0,refreshPromise=null,cacheLoadPromise=null;const waiters=[];
 const portfolioCache=createPortfolioCache({filePath:cacheFilePath});
  const repositoryCatalogCache=createRepositoryCatalogCache({filePath:repositoryCatalogCacheFilePath});
  let repositoryCatalogState=null,repositoryCatalogLoadPromise=null,repositoryCatalogRefreshPromise=null,repositoryCatalogMutationRevision=0,repositoryCatalogPersistPromise=Promise.resolve();
  const repositoryCatalogMutations=new Map();
  const focalSnapshots=new Map(),focalPending=new Map(),focalRevisions=new Map();
 function logCache(event,details={}){
  try{logImpl({component:"github-cache",event,at:now().toISOString(),...details});}catch{}
 }
 async function loadPortfolioCache(){
  if(cached)return;
  if(!cacheLoadPromise)cacheLoadPromise=(async()=>{
   const started=Date.now();
   try{
    const value=await portfolioCache.read();
    if(value)cached=value;
    const quality=value?assessPortfolioSnapshot(value.payload):null;
    logCache("disk_read",{
     outcome:value?"HIT":"MISS",durationMs:Date.now()-started,
     ageMs:value?Math.max(0,Date.now()-value.cachedAt):null,
     projects:quality?.projects??0,repositories:quality?.repositories??0,
     quality:quality?.quality??"empty"
    });
   }catch(error){
    logCache("disk_read",{outcome:"ERROR",durationMs:Date.now()-started,errorCode:error.code||"CACHE_READ_FAILED"});
   }
  })();
  await cacheLoadPromise;
 }
 // One read-only admission gate per client/token; writes retain their own semantics.
 let readBlockedUntil=0,readBlockedError=null;
 const openPages=new Map(),pendingPages=new Map();
 let pageBytes=0;
 const retryBudget=6000;
 const header=(response,name)=>response.headers?.get?.(name)??null;
 function safeInt(value){return typeof value==="string"&&/^\d{1,13}$/.test(value)&&Number.isSafeInteger(Number(value))?Number(value):null;}
 function rateInfo(response){
  const remaining=safeInt(header(response,"x-ratelimit-remaining")),reset=safeInt(header(response,"x-ratelimit-reset")),raw=header(response,"retry-after");
  let delay=safeInt(raw);
  delay=delay===null?(typeof raw==="string"&&Number.isFinite(Date.parse(raw))?Math.max(0,Date.parse(raw)-clock()):null):delay*1000;
  // Discard malformed or unrepresentable timestamps; never create an invalid Date.
  return{remaining,reset:reset!==null&&reset<=8e12?reset:null,delay:delay!==null&&Number.isFinite(new Date(clock()+delay).getTime())?delay:null};
 }
 function errorWithWait(error,until){
  const seconds=Math.max(1,Math.ceil((until-clock())/1000));
  const message=error.message+" Nova tentativa disponível em "+seconds+" s.";
  return Object.assign(new GitHubApiError(message,error.status,error.code),{retryAfterSeconds:seconds,retryAt:new Date(until).toISOString(),transient:error.transient===true});
 }
 function blockReads(error,delay){
  const until=clock()+Math.max(1000,delay);
  if(until>=readBlockedUntil){readBlockedUntil=until;readBlockedError=error;}
  return errorWithWait(readBlockedError,readBlockedUntil);
 }
 async function limited(task){
  if(inFlight<4)inFlight++;
  else await new Promise(resolve=>waiters.push(resolve));
  try{return await task();}
  finally{const next=waiters.shift();if(next)next();else inFlight--;}
 }
 function isOpenPage(path){return /^\/repos\/[-A-Za-z0-9_.]+\/[-A-Za-z0-9_.]+\/issues\?state=open&sort=updated&direction=desc&per_page=100&page=\d+$/.test(path);}
 function openIssuePath(fullName,page=1){return "/repos/"+fullName+"/issues?state=open&sort=updated&direction=desc&per_page=100&page="+page;}
 function forgetPage(path){const old=openPages.get(path);if(old){pageBytes-=old.bytes;openPages.delete(path);}}
 function rememberPage(path,result,etag){
  forgetPage(path);
  // Do not cache a paginated list: a 304 may omit changed pagination links.
  if(!path.endsWith("&page=1")||typeof etag!=="string"||etag.length>256||!/^(?:W\/)?"[\x21\x23-\x7e]*"$/.test(etag)||!Array.isArray(result.data)||result.data.length>=100||result.link.includes('rel="next"'))return;
  const bytes=Buffer.byteLength(JSON.stringify(result.data))+Buffer.byteLength(result.link);
  if(bytes>1024*1024)return;
  while(openPages.size>=64||pageBytes+bytes>8*1024*1024)forgetPage(openPages.keys().next().value);
  openPages.set(path,{result,etag,bytes,storedAt:clock()});pageBytes+=bytes;
 }
 async function classify(response){
  const status=response.status,rate=rateInfo(response);
  let body="";
  if(status===403||status===429){
   try{const value=await response.json();if(typeof value?.message==="string")body=value.message.slice(0,1000).toLowerCase();}catch{}
  }
  const primary=(status===403||status===429)&&rate.remaining===0;
  const secondary=(status===403||status===429)&&(status===429||rate.delay!==null||/secondary rate limit|abuse detection|rate limit exceeded/.test(body));
  let error;
  if(primary||secondary){
   error=new GitHubApiError(primary?"Limite principal de requisições do GitHub atingido. Aguarde a liberação informada pelo serviço.":"Limite temporário de requisições do GitHub atingido. O Portal respeitará o intervalo de recuperação.",429,primary?"GITHUB_RATE_LIMIT_PRIMARY":"GITHUB_RATE_LIMIT_SECONDARY");
   const resetDelay=primary&&rate.reset!==null?Math.max(0,rate.reset*1000-clock())+1000:0;
   error=blockReads(error,Math.max(resetDelay,rate.delay??0,rate.delay===null&&!resetDelay?60000:1000));
  }else if(status===401)error=new GitHubApiError("Credencial GitHub de leitura inválida ou expirada (HTTP 401).",401,"GITHUB_HTTP_401");
  else if(status===403){
   const denied=/resource not accessible by (integration|personal access token)|insufficient permissions/.test(body);
   error=new GitHubApiError(denied?"A credencial GitHub de leitura não possui a permissão necessária para este recurso.":"GitHub recusou a consulta (HTTP 403). A resposta não comprova limitação de requisições nem falta de permissão.",403,denied?"GITHUB_PERMISSION_DENIED":"GITHUB_HTTP_403");
  }else if(status===404)error=new GitHubApiError("Repositório ou recurso não encontrado ou sem acesso.",404,"GITHUB_HTTP_404");
  else {
   error=new GitHubApiError("GitHub respondeu HTTP "+status+".",502,"GITHUB_HTTP_"+status);
   if([500,502,503,504].includes(status)){error.transient=true;if(rate.delay!==null)error=Object.assign(blockReads(error,rate.delay),{transient:true});}
  }
  // No body, raw headers, credentials, URLs, or query contents enter logs.
  logCache("request_failed",{httpStatus:status,errorCode:error.code,rateRemaining:rate.remaining,rateReset:rate.reset!==null&&rate.reset<1e11?rate.reset:null,retryAfterSeconds:error.retryAfterSeconds??null});
  return error;
 }
 async function readOnce(path,timeout=12_000){
  if(clock()<readBlockedUntil)throw errorWithWait(readBlockedError,readBlockedUntil);
  const usePage=isOpenPage(path);
  let entry=usePage?openPages.get(path):null;
  if(entry&&clock()-entry.storedAt>600000){forgetPage(path);entry=null;}
  const headers={Accept:"application/vnd.github+json",Authorization:"Bearer "+token,"X-GitHub-Api-Version":API_VERSION,"User-Agent":"mmcromero-portal-governanca"};
  if(entry)headers["If-None-Match"]=entry.etag;
  let response;
  try{response=await fetchImpl(new URL(path,API_ROOT),{method:"GET",headers,signal:AbortSignal.timeout(timeout)});}
  catch{throw Object.assign(new GitHubApiError("Falha temporária de rede ao consultar o GitHub.",502,"GITHUB_NETWORK_FAILURE"),{transient:true});}
  if(response.status===304){
   if(!entry)throw new GitHubApiError("GitHub retornou 304 sem uma página local validável.",502,"GITHUB_INVALID_NOT_MODIFIED");
   entry.storedAt=clock();
   return entry.result;
  }
  if(!response.ok){
   const error=await classify(response);
   if(usePage&&[401,403,404].includes(error.status))forgetPage(path);
   throw error;
  }
  let data;
  try{data=await response.json();}catch{throw new GitHubApiError("GitHub retornou uma resposta JSON inválida.",502,"GITHUB_INVALID_JSON");}
  const result={data,link:header(response,"link")||""};
  if(usePage)rememberPage(path,result,header(response,"etag"));
  return result;
 }
 async function readWithRecovery(path){
  const deadline=clock()+retryBudget;
  for(let attempt=0;;attempt++){
   try{return await limited(()=>readOnce(path));}
   catch(error){
    const until=Math.max(readBlockedUntil,error.retryAt?Date.parse(error.retryAt):0);
    const retry=error.status===429||error.transient===true;
    const delay=Math.max(250*2**attempt,until-clock());
    if(!retry||attempt>=2||clock()+delay>deadline)throw error;
    await sleep(delay);
   }
  }
 }
 async function request(path){
  // Share only identical open-issue page reads. No reuse without a fresh GET/304;
  // marker reads used for writes are never deduplicated or conditionally cached.
  if(!isOpenPage(path))return readWithRecovery(path);
  if(pendingPages.has(path))return pendingPages.get(path);
  const work=readWithRecovery(path).finally(()=>pendingPages.delete(path));
  pendingPages.set(path,work);return work;
 }
 async function writeFile(path,body){
  if(!writeToken)throw new GitHubApiError("Cadastro indisponível: credencial GitHub de escrita não configurada.",503,"GITHUB_WRITE_NOT_CONFIGURED");
  return limited(async()=>{
   const response=await fetchImpl(new URL(path,API_ROOT),{method:"PUT",headers:{Accept:"application/vnd.github+json",Authorization:"Bearer "+writeToken,"X-GitHub-Api-Version":API_VERSION,"User-Agent":"mmcromero-portal-governanca","Content-Type":"application/json"},body:JSON.stringify(body),signal:AbortSignal.timeout(12_000)});
   if(!response.ok){const status=response.status;const message=status===401?"Credencial GitHub de escrita inválida ou expirada.":status===403?"GitHub recusou a escrita; confira Contents: Read and write no repositório.":status===409||status===422?"O marcador já existe ou o GitHub recusou a criação por conflito.":"GitHub respondeu HTTP "+status+" ao criar o marcador.";throw new GitHubApiError(message,status===401?401:status===403?403:status===409||status===422?409:502,status===409||status===422?"GITHUB_MARKER_CONFLICT":"GITHUB_WRITE_HTTP_"+status);}
   return response.json();
  });
 }
 async function settled(path){try{return{data:(await request(path)).data,error:null};}catch(error){return{data:null,error:{code:error.code||"GITHUB_REQUEST_FAILED",message:error.message}};}}
 async function listOwnedRepositories(){
  const all=[];let page=1;
  while(page<=20){const result=await request("/user/repos?visibility=all&affiliation=owner&per_page=100&sort=full_name&direction=asc&page="+page);
   if(!Array.isArray(result.data))throw new GitHubApiError("Resposta inválida ao listar repositórios.",502,"GITHUB_INVALID_REPOSITORY_LIST");
   all.push(...result.data.filter(r=>r.owner?.login?.toLowerCase()===OWNER));
   if(!result.link.includes('rel="next"'))break;page++;
  }
  if(page>20)throw new GitHubApiError("Descoberta excedeu o limite de segurança de páginas.",502,"GITHUB_REPOSITORY_LIMIT");
  return all;
 }
 function parseManifest(encoded,repo){
  let value;try{value=JSON.parse(Buffer.from(encoded,"base64").toString("utf8"));}catch{throw new GitHubApiError("JSON inválido em "+repo.full_name+"/"+MARKER,422,"GITHUB_INVALID_PROJECT_MANIFEST");}
  const valid=s=>typeof s==="string"&&s.trim().length>0&&s.trim().length<=120;
  const p=value?.project;
  if(value?.schema_version!==1||!valid(p?.id)||!valid(p?.name)||!valid(p?.domain)||!valid(p?.description)||(p.enabled!==undefined&&typeof p.enabled!=="boolean")||(p.repositories!==undefined&&!Array.isArray(p.repositories)))
   throw new GitHubApiError("Schema inválido em "+repo.full_name+"/"+MARKER,422,"GITHUB_INVALID_PROJECT_MANIFEST");
  if(p.enabled===false)return null;
  const own=p.repositories?.find(x=>x.full_name===repo.full_name);
  return{id:p.id.trim(),name:p.name.trim(),domain:p.domain.trim(),summary:p.description.trim(),role:valid(own?.role)?own.role.trim():"Repositório do projeto",lifecycle:normalizeProjectLifecycle(p.lifecycle,now().getTime())};
 }
 async function discoverProjects(){
  const repos=await listOwnedRepositories(),projects=new Map(),warnings=[];
  // Fetch marker files concurrently. request() already enforces a global limit of
  // four GitHub requests, so Promise.all improves latency without increasing the
  // configured API concurrency or changing the discovery result ordering.
  const discovered=await Promise.all(repos.map(async repo=>{
   if(!repo.default_branch)return{repo,item:null,error:null};
   try{
    const result=await request("/repos/"+repo.full_name+"/contents/"+MARKER+"?ref="+encodeURIComponent(repo.default_branch));
    if(result.data?.type!=="file"||typeof result.data.content!=="string")return{repo,item:null,error:null};
    return{repo,item:parseManifest(result.data.content,repo),error:null};
   }catch(error){return{repo,item:null,error};}
  }));
  for(const {repo,item,error} of discovered){
   if(error){if(error.status!==404)warnings.push({repository:repo.full_name,code:error.code||"DISCOVERY_FAILED",message:error.message});continue;}
   if(!item)continue;
   let p=projects.get(item.id);
   if(!p){p={id:item.id,name:item.name,domain:item.domain,summary:item.summary,repositories:[]};projects.set(item.id,p);}
   else if(p.name!==item.name||p.domain!==item.domain||p.summary!==item.summary){warnings.push({repository:repo.full_name,code:"GITHUB_PROJECT_METADATA_CONFLICT",message:"Metadados divergentes para project.id "+item.id+" em "+repo.full_name});continue;}
   p.repositories.push({fullName:repo.full_name,nodeId:repo.node_id,role:item.role,defaultBranch:repo.default_branch,lifecycle:item.lifecycle});
  }
  return{projects:[...projects.values()].sort((a,b)=>a.name.localeCompare(b.name,"pt-BR")),scannedRepositories:repos.length,warnings};
 }
 async function getAuthorizedProjects(targets){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(!Array.isArray(targets)||targets.length<1||targets.length>50)
   throw new GitHubApiError("A lista de alvos autorizados é inválida.",400,"GITHUB_INVALID_AGENT_EVENT_REPOSITORIES");
  const projectsById=new Map(),seenRepositories=new Set();
  for(const target of targets){
   const keys=target&&typeof target==="object"&&!Array.isArray(target)?Object.keys(target).sort().join(","):"";
   if(keys!=="projectId,repository"||typeof target.projectId!=="string"||
      !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(target.projectId)||
      typeof target.repository!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(target.repository))
    throw new GitHubApiError("A lista de alvos autorizados é inválida.",400,"GITHUB_INVALID_AGENT_EVENT_REPOSITORIES");
   const [owner,name,extra]=target.repository.split("/");
   if(owner!==OWNER||!name||extra!==undefined||seenRepositories.has(target.repository))
    throw new GitHubApiError("A lista de alvos autorizados contém referências duplicadas ou inválidas.",400,"GITHUB_INVALID_AGENT_EVENT_REPOSITORIES");
   seenRepositories.add(target.repository);
   const repositoryResult=await request("/repos/"+encodeURIComponent(owner)+"/"+encodeURIComponent(name));
   const repository=repositoryResult.data;
   if(repository?.full_name!==target.repository||repository?.owner?.login?.toLowerCase()!==OWNER||
      typeof repository.node_id!=="string"||!repository.node_id||typeof repository.default_branch!=="string"||!repository.default_branch)
    throw new GitHubApiError("O repositório autorizado não pôde ser confirmado.",409,"GITHUB_AGENT_REPOSITORY_UNCONFIRMED");
   let marker;
   try{
    marker=await request("/repos/"+encodeURIComponent(owner)+"/"+encodeURIComponent(name)+"/contents/"+MARKER+"?ref="+encodeURIComponent(repository.default_branch));
   }catch(error){
    if(error.status===404)throw new GitHubApiError("O marcador do projeto não existe no repositório autorizado.",404,"GITHUB_AGENT_PROJECT_MARKER_NOT_FOUND");
    throw error;
   }
   if(marker.data?.type!=="file"||typeof marker.data.content!=="string")
    throw new GitHubApiError("O marcador do projeto não é um arquivo válido.",422,"GITHUB_INVALID_PROJECT_MANIFEST");
   const project=parseManifest(marker.data.content,repository);
   if(!project||project.id!==target.projectId)
    throw new GitHubApiError("O marcador do repositório não corresponde ao projectId autorizado.",409,"GITHUB_AGENT_TARGET_MISMATCH");
   let grouped=projectsById.get(project.id);
   if(!grouped){
    grouped={id:project.id,name:project.name,domain:project.domain,summary:project.summary,repositories:[]};
    projectsById.set(project.id,grouped);
   }else if(grouped.name!==project.name||grouped.domain!==project.domain||grouped.summary!==project.summary){
    throw new GitHubApiError("Os marcadores do mesmo projeto apresentam metadados divergentes.",409,"GITHUB_AGENT_PROJECT_METADATA_CONFLICT");
   }
   grouped.repositories.push({fullName:target.repository,nodeId:repository.node_id,role:project.role});
  }
  return{projects:[...projectsById.values()],scannedRepositories:targets.length,warnings:[]};
 }
  async function loadRepositoryCatalogCache(){
  if(!repositoryCatalogLoadPromise)repositoryCatalogLoadPromise=(async()=>{
   try{repositoryCatalogState=await repositoryCatalogCache.read();}
   catch(error){logCache("catalog_cache_read",{outcome:"ERROR",errorCode:error.code||"CATALOG_CACHE_READ_FAILED"});}
  })();
  await repositoryCatalogLoadPromise;
 }
 async function persistRepositoryCatalog(payload,source){
  const operation=repositoryCatalogPersistPromise.catch(()=>{}).then(()=>repositoryCatalogCache.write(payload));
  repositoryCatalogPersistPromise=operation;
  try{const result=await operation;logCache("catalog_persist",{source,persisted:result.written===true,reason:result.reason});return result;}
  catch(error){logCache("catalog_persist",{source,persisted:false,reason:"write_error",errorCode:error.code||"CATALOG_CACHE_WRITE_FAILED"});return{written:false,reason:"write_error"};}
 }
 async function buildRepositoryCatalog(){
  const repos=await listOwnedRepositories();
  const repositories=await Promise.all(repos.filter(repo=>repo.default_branch).map(async repo=>{
   const base={fullName:repo.full_name,nodeId:repo.node_id||null,defaultBranch:repo.default_branch,description:repo.description||"",htmlUrl:repo.html_url||"https://github.com/"+repo.full_name,archived:Boolean(repo.archived),markerStatus:"available",projectId:null,projectName:null,projectDomain:null,projectSummary:null,role:null};
   try{
    const result=await request("/repos/"+repo.full_name+"/contents/"+MARKER+"?ref="+encodeURIComponent(repo.default_branch));
    if(result.data?.type!=="file"||typeof result.data.content!=="string")return base;
    let raw;try{raw=JSON.parse(Buffer.from(result.data.content,"base64").toString("utf8"));}catch{return{...base,markerStatus:"invalid",error:{code:"GITHUB_INVALID_PROJECT_MANIFEST",message:"JSON inválido em "+repo.full_name+"/"+MARKER}};}
    const parsed=parseManifest(result.data.content,repo),project=raw?.project;
    if(project?.enabled===false){const own=Array.isArray(project.repositories)?project.repositories.find(item=>item?.full_name===repo.full_name):null;return{...base,markerStatus:"disabled",projectId:project.id||null,projectName:project.name||null,projectDomain:project.domain||null,projectSummary:project.description||null,role:typeof own?.role==="string"?own.role:"Repositório do projeto"};}
    if(!parsed)return base;
    return{...base,markerStatus:"registered",projectId:parsed.id,projectName:parsed.name,projectDomain:parsed.domain,projectSummary:parsed.summary,role:parsed.role,lifecycle:parsed.lifecycle};
   }catch(error){if(error.status===404)return base;if(error.code==="GITHUB_INVALID_PROJECT_MANIFEST")return{...base,markerStatus:"invalid",error:{code:error.code,message:error.message}};return{...base,markerStatus:"unavailable",error:{code:error.code||"REPOSITORY_LOOKUP_FAILED",message:error.message}};}
  }));
  const warnings=repositories.filter(item=>["invalid","unavailable"].includes(item.markerStatus)&&item.error).map(item=>({repository:item.fullName,code:item.error.code,message:item.error.message}));
  return{owner:OWNER,canRegister:Boolean(writeToken),marker:MARKER,checkedAt:now().toISOString(),repositories,warnings};
 }
 function discoveryFromRepositoryCatalog(payload){
  const projects=new Map(),warnings=[...(payload?.warnings||[])];
  for(const item of payload?.repositories||[]){
   if(item.markerStatus!=="registered")continue;
   if(!item.projectId||!item.projectName||!item.projectDomain||!item.projectSummary){warnings.push({repository:item.fullName,code:"GITHUB_PROJECT_METADATA_MISSING",message:"Metadados do marcador não estão completos."});continue;}
   let project=projects.get(item.projectId);
   if(!project){project={id:item.projectId,name:item.projectName,domain:item.projectDomain,summary:item.projectSummary,repositories:[]};projects.set(item.projectId,project);}
   else if(project.name!==item.projectName||project.domain!==item.projectDomain||project.summary!==item.projectSummary){warnings.push({repository:item.fullName,code:"GITHUB_PROJECT_METADATA_CONFLICT",message:"Metadados divergentes para project.id "+item.projectId+" em "+item.fullName});continue;}
   project.repositories.push({fullName:item.fullName,nodeId:item.nodeId||null,role:item.role||"Repositório do projeto",defaultBranch:item.defaultBranch,lifecycle:item.lifecycle??null});
  }
  for(const item of payload?.repositories||[])if(["invalid","unavailable"].includes(item.markerStatus)&&item.error)warnings.push({repository:item.fullName,code:item.error.code,message:item.error.message});
  return{projects:[...projects.values()].sort((a,b)=>a.name.localeCompare(b.name,"pt-BR")),scannedRepositories:payload?.repositories?.length||0,warnings};
 }
 function reconcilePortfolioSnapshot(snapshot,catalog){
  if(!catalog)return snapshot;
  const previous=new Map();for(const project of snapshot.projects||[])for(const repository of project.repositories||[])previous.set(repository.fullName,repository);
  const discovery=discoveryFromRepositoryCatalog(catalog);
  const projects=discovery.projects.map(project=>({...project,repositories:project.repositories.map(repository=>{const old=previous.get(repository.fullName)?.snapshot;const local=focalSnapshot(repository.fullName);return{...repository,snapshot:local&&(local.status==="ok"||!old||old.status==="not_queried")?local:old||{fullName:repository.fullName,status:"not_queried",errors:[]}};})}));
  return{...snapshot,discovery:{...snapshot.discovery,scannedRepositories:discovery.scannedRepositories,projectsFound:projects.length,warnings:discovery.warnings},projects};
 }
 async function getRepositoryCatalog({force=false}={}){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  await loadRepositoryCatalogCache();
  if(!force&&repositoryCatalogState&&repositoryCatalogState.payload.repositories.every(r=>r.markerStatus!=="registered"||Object.hasOwn(r,"lifecycle")))return{...repositoryCatalogState.payload,canRegister:Boolean(writeToken),cache:"HIT"};
  if(!repositoryCatalogRefreshPromise){
   const revisionAtStart=repositoryCatalogMutationRevision;
   repositoryCatalogRefreshPromise=(async()=>{
    const payload=await buildRepositoryCatalog();
    for(const [fullName,mutation] of repositoryCatalogMutations){if(mutation.revision<=revisionAtStart)continue;const rowIndex=payload.repositories.findIndex(item=>item.fullName===fullName);if(rowIndex>=0)payload.repositories[rowIndex]=mutation.item;else payload.repositories.push(mutation.item);}
    payload.repositories.sort((a,b)=>a.fullName.localeCompare(b.fullName,"en"));
    repositoryCatalogState={cachedAt:Date.now(),payload};
    await persistRepositoryCatalog(payload,"refresh");
    for(const [fullName,mutation] of repositoryCatalogMutations)if(mutation.revision<=revisionAtStart)repositoryCatalogMutations.delete(fullName);
    return{...payload,cache:"MISS"};
   })().finally(()=>{repositoryCatalogRefreshPromise=null;});
  }
  return repositoryCatalogRefreshPromise;
 }
 async function getRepositoryForMutation(fullName){
  await loadRepositoryCatalogCache();
  if(repositoryCatalogState){
   const known=repositoryCatalogState.payload.repositories.find(item=>item.fullName===fullName);
   if(!known)throw new GitHubApiError("Este repositório ainda não consta na lista carregada. Clique em Atualizar lista antes de cadastrá-lo.",404,"GITHUB_REPOSITORY_NOT_IN_CATALOG");
   const repo=(await request("/repos/"+fullName)).data;
   if(repo?.full_name!==fullName||repo?.owner?.login?.toLowerCase()!==OWNER)throw new GitHubApiError("O repositório selecionado não pertence ao owner autorizado ou não está acessível.",404,"GITHUB_REPOSITORY_NOT_ALLOWED");
   return repo;
  }
  const repos=await listOwnedRepositories(),repo=repos.find(item=>item.full_name===fullName);
  if(!repo)throw new GitHubApiError("O repositório selecionado não pertence ao owner autorizado ou não está acessível.",404,"GITHUB_REPOSITORY_NOT_ALLOWED");
  return repo;
 }
 async function getExistingProjectsForRegistration(){await loadRepositoryCatalogCache();return repositoryCatalogState?discoveryFromRepositoryCatalog(repositoryCatalogState.payload):discoverProjects();}
 async function updateRepositoryCatalogAfterMutation(repo,project,markerStatus){
  await loadRepositoryCatalogCache();
  if(!repositoryCatalogState)return;
  const fullName=repo.full_name,item={fullName,nodeId:repo.node_id||null,defaultBranch:repo.default_branch||"",description:repo.description||"",htmlUrl:repo.html_url||"https://github.com/"+fullName,archived:Boolean(repo.archived),markerStatus,projectId:project.id,projectName:project.name,projectDomain:project.domain,projectSummary:project.summary,role:project.role||"Repositório do projeto",lifecycle:project.lifecycle??null};
  const repositories=[...repositoryCatalogState.payload.repositories],rowIndex=repositories.findIndex(row=>row.fullName===fullName);
  if(rowIndex>=0)repositories[rowIndex]=item;else repositories.push(item);
  repositories.sort((a,b)=>a.fullName.localeCompare(b.fullName,"en"));
  const payload={...repositoryCatalogState.payload,updatedAt:now().toISOString(),repositories};
  const revision=++repositoryCatalogMutationRevision;repositoryCatalogMutations.set(fullName,{item,revision});
  repositoryCatalogState={cachedAt:Date.now(),payload};
  focalRevisions.set(fullName,(focalRevisions.get(fullName)||0)+1);focalSnapshots.delete(fullName);
  await persistRepositoryCatalog(payload,"mutation");
 }
async function registerProject(input){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(!writeToken)throw new GitHubApiError("Cadastro indisponível: credencial GitHub de escrita não configurada.",503,"GITHUB_WRITE_NOT_CONFIGURED");
  const fullName=input?.repositoryFullName,id=input?.project?.id,name=input?.project?.name,domain=input?.project?.domain,description=input?.project?.description;
  const validText=(value,max=120)=>typeof value==="string"&&value.trim().length>0&&value.trim().length<=max;
  if(typeof fullName!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]+$/.test(fullName)||!validText(id,64)||!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)||!validText(name)||!validText(domain)||!validText(description))
   throw new GitHubApiError("Dados inválidos. Informe repositório próprio e metadados válidos; o ID deve usar letras minúsculas, números e hífens.",400,"GITHUB_INVALID_REGISTRATION");
  const repo=await getRepositoryForMutation(fullName);
  
  if(repo.archived)throw new GitHubApiError("Não é possível cadastrar repositório arquivado.",409,"GITHUB_REPOSITORY_ARCHIVED");
  if(!repo.default_branch)throw new GitHubApiError("O repositório não possui branch padrão consultável.",409,"GITHUB_DEFAULT_BRANCH_MISSING");
  try{
   const current=await request("/repos/"+fullName+"/contents/"+MARKER+"?ref="+encodeURIComponent(repo.default_branch));
   if(current.data?.type==="file")throw new GitHubApiError("Este repositório já possui um marcador. O Portal não sobrescreve arquivos existentes.",409,"GITHUB_MARKER_EXISTS");
  }catch(error){if(error.code==="GITHUB_MARKER_EXISTS")throw error;if(error.status!==404)throw error;}
  const existing=await getExistingProjectsForRegistration(),group=existing.projects.find(p=>p.id===id);
  if(group&&(group.name!==name.trim()||group.domain!==domain.trim()||group.summary!==description.trim()))
   throw new GitHubApiError("Este ID já pertence a outro projeto com metadados diferentes. Reutilize exatamente os metadados existentes ou escolha outro ID.",409,"GITHUB_PROJECT_METADATA_CONFLICT");
  const manifest={schema_version:1,project:{id:id.trim(),name:name.trim(),domain:domain.trim(),description:description.trim(),enabled:true,repositories:[{full_name:fullName,role:"Repositório do projeto"}]}};
  await writeFile("/repos/"+fullName+"/contents/"+MARKER,{message:"chore(portfolio): cadastrar "+name.trim(),content:Buffer.from(JSON.stringify(manifest,null,2)+"\n","utf8").toString("base64"),branch:repo.default_branch});
  const projectRecord={id:id.trim(),name:name.trim(),domain:domain.trim(),summary:description.trim(),role:"Repositório do projeto"};
  await updateRepositoryCatalogAfterMutation(repo,projectRecord,"registered");
  return{success:true,action:"created",repository:fullName,branch:repo.default_branch,marker:MARKER,projectId:projectRecord.id,projectName:projectRecord.name,projectDomain:projectRecord.domain,projectSummary:projectRecord.summary,role:projectRecord.role};
 }

 async function quickRegisterProject(input){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(!writeToken)throw new GitHubApiError("Cadastro indisponível: credencial GitHub de escrita não configurada.",503,"GITHUB_WRITE_NOT_CONFIGURED");
  const fullName=input?.repositoryFullName;
  if(typeof fullName!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]+$/.test(fullName))throw new GitHubApiError("Selecione um repositório do owner mmcromero.",400,"GITHUB_INVALID_REGISTRATION");
  const repo=await getRepositoryForMutation(fullName);
  
  if(repo.archived)throw new GitHubApiError("Não é possível cadastrar repositório arquivado.",409,"GITHUB_REPOSITORY_ARCHIVED");
  if(!repo.default_branch)throw new GitHubApiError("O repositório não possui branch padrão consultável.",409,"GITHUB_DEFAULT_BRANCH_MISSING");
  const markerUrl="/repos/"+fullName+"/contents/"+MARKER+"?ref="+encodeURIComponent(repo.default_branch);
  let current=null;try{current=(await request(markerUrl)).data;}catch(error){if(error.status!==404)throw error;}
  if(current){
   if(current.type!=="file"||typeof current.content!=="string"||!current.sha)throw new GitHubApiError("O marcador existente não pôde ser validado; nenhuma alteração foi feita.",409,"GITHUB_MARKER_UNREADABLE");
   let manifest;try{manifest=JSON.parse(Buffer.from(current.content,"base64").toString("utf8"));}catch{throw new GitHubApiError("O marcador existente contém JSON inválido; nenhuma alteração foi feita.",422,"GITHUB_INVALID_PROJECT_MANIFEST");}
   parseManifest(current.content,repo);
   if(manifest?.project?.enabled!==false)throw new GitHubApiError("Este repositório já está cadastrado no portfólio.",409,"GITHUB_MARKER_EXISTS");
   manifest.project.enabled=true;
   await writeFile("/repos/"+fullName+"/contents/"+MARKER,{message:"chore(portfolio): reativar "+manifest.project.name,content:Buffer.from(JSON.stringify(manifest,null,2)+"\n","utf8").toString("base64"),branch:repo.default_branch,sha:current.sha});
   const projectRecord={id:manifest.project.id,name:manifest.project.name,domain:manifest.project.domain,summary:manifest.project.description,role:manifest.project.repositories?.find(item=>item?.full_name===fullName)?.role||"Repositório do projeto",lifecycle:normalizeProjectLifecycle(manifest.project.lifecycle,now().getTime())};
   await updateRepositoryCatalogAfterMutation(repo,projectRecord,"registered");
   return{success:true,action:"reactivated",repository:fullName,branch:repo.default_branch,marker:MARKER,projectId:projectRecord.id,projectName:projectRecord.name,projectDomain:projectRecord.domain,projectSummary:projectRecord.summary,role:projectRecord.role};
  }
  const existing=await getExistingProjectsForRegistration();
  const repoName=String(repo.name||fullName.split("/")[1]).trim().slice(0,120);
  const slug=value=>value.normalize("NFKD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"").slice(0,64).replace(/-+$/g,"")||"projeto";
  let id=slug(repoName);
  const matching=existing.projects.find(p=>p.id===id&&p.name.toLocaleLowerCase("pt-BR")===repoName.toLocaleLowerCase("pt-BR"));
  let project;
  if(matching)project={id:matching.id,name:matching.name,domain:matching.domain,description:matching.summary};
  else{
   const used=new Set(existing.projects.map(p=>p.id)),base=id;let suffix=2;
   while(used.has(id)){const tail="-"+suffix++;id=base.slice(0,64-tail.length).replace(/-+$/g,"")+tail;}
   const description=String(repo.description||"").trim().slice(0,120)||("Projeto do repositório GitHub "+fullName+".").slice(0,120);
   project={id,name:repoName,domain:"Tecnologia",description};
  }
  const manifest={schema_version:1,project:{id:project.id,name:project.name,domain:project.domain,description:project.description,enabled:true,repositories:[{full_name:fullName,role:"Repositório do projeto"}]}};
  await writeFile("/repos/"+fullName+"/contents/"+MARKER,{message:"chore(portfolio): cadastrar "+project.name,content:Buffer.from(JSON.stringify(manifest,null,2)+"\n","utf8").toString("base64"),branch:repo.default_branch});
  const projectRecord={id:project.id,name:project.name,domain:project.domain,summary:project.description,role:"Repositório do projeto"};
  await updateRepositoryCatalogAfterMutation(repo,projectRecord,"registered");
  return{success:true,action:"created",repository:fullName,branch:repo.default_branch,marker:MARKER,projectId:projectRecord.id,projectName:projectRecord.name,projectDomain:projectRecord.domain,projectSummary:projectRecord.summary,role:projectRecord.role};
 }
 async function unregisterProject(input){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(!writeToken)throw new GitHubApiError("Descadastro indisponível: credencial GitHub de escrita não configurada.",503,"GITHUB_WRITE_NOT_CONFIGURED");
  const fullName=input?.repositoryFullName;
  if(typeof fullName!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]+$/.test(fullName))throw new GitHubApiError("Selecione um repositório do owner mmcromero.",400,"GITHUB_INVALID_REGISTRATION");
  const repo=await getRepositoryForMutation(fullName);
  if(!repo)throw new GitHubApiError("O repositório selecionado não pertence ao owner autorizado ou não está acessível.",404,"GITHUB_REPOSITORY_NOT_ALLOWED");
  if(repo.archived)throw new GitHubApiError("Não é possível descadastrar marcador em repositório arquivado.",409,"GITHUB_REPOSITORY_ARCHIVED");
  if(!repo.default_branch)throw new GitHubApiError("O repositório não possui branch padrão consultável.",409,"GITHUB_DEFAULT_BRANCH_MISSING");
  let current;try{current=(await request("/repos/"+fullName+"/contents/"+MARKER+"?ref="+encodeURIComponent(repo.default_branch))).data;}
  catch(error){if(error.status===404)throw new GitHubApiError("Este repositório não possui marcador para descadastrar.",409,"GITHUB_MARKER_MISSING");throw error;}
  if(current?.type!=="file"||typeof current.content!=="string"||!current.sha)throw new GitHubApiError("O marcador existente não pôde ser validado; nenhuma alteração foi feita.",409,"GITHUB_MARKER_UNREADABLE");
  let manifest;try{manifest=JSON.parse(Buffer.from(current.content,"base64").toString("utf8"));}catch{throw new GitHubApiError("O marcador existente contém JSON inválido; nenhuma alteração foi feita.",422,"GITHUB_INVALID_PROJECT_MANIFEST");}
  parseManifest(current.content,repo);
  const projectRecord={id:manifest.project.id,name:manifest.project.name,domain:manifest.project.domain,summary:manifest.project.description,role:manifest.project.repositories?.find(item=>item?.full_name===fullName)?.role||"Repositório do projeto",lifecycle:normalizeProjectLifecycle(manifest.project.lifecycle,now().getTime())};
  if(manifest?.project?.enabled===false){await updateRepositoryCatalogAfterMutation(repo,projectRecord,"disabled");return{success:true,action:"already_disabled",repository:fullName,branch:repo.default_branch,marker:MARKER,projectId:projectRecord.id,projectName:projectRecord.name,projectDomain:projectRecord.domain,projectSummary:projectRecord.summary,role:projectRecord.role};}
  manifest.project.enabled=false;
  await writeFile("/repos/"+fullName+"/contents/"+MARKER,{message:"chore(portfolio): descadastrar "+manifest.project.name,content:Buffer.from(JSON.stringify(manifest,null,2)+"\n","utf8").toString("base64"),branch:repo.default_branch,sha:current.sha});
  await updateRepositoryCatalogAfterMutation(repo,projectRecord,"disabled");
  return{success:true,action:"disabled",repository:fullName,branch:repo.default_branch,marker:MARKER,projectId:projectRecord.id,projectName:projectRecord.name,projectDomain:projectRecord.domain,projectSummary:projectRecord.summary,role:projectRecord.role};
 }
 function focalKey(fullName){
  const row=repositoryCatalogState?.payload.repositories.find(item=>item.fullName===fullName);
  return row?.markerStatus==="registered"?JSON.stringify([fullName,row.defaultBranch,row.projectId,focalRevisions.get(fullName)||0]):null;
 }
 function focalSnapshot(fullName){
  const record=focalSnapshots.get(fullName);
  return record&&record.key===focalKey(fullName)?record.snapshot:null;
 }
 async function getRepositorySnapshot(fullName){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(typeof fullName!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(fullName))throw new GitHubApiError("Repositório inválido.",400,"GITHUB_INVALID_PROJECT_REPOSITORIES");
  await loadRepositoryCatalogCache();
  const key=focalKey(fullName);
  if(!key)throw new GitHubApiError("Repositório não cadastrado no portfólio.",404,"GITHUB_REPOSITORY_NOT_IN_PORTFOLIO");
  const old=focalSnapshots.get(fullName);
  if(old?.key===key&&clock()-old.at<cacheMs)return old.snapshot;
  if(!focalPending.has(key)){
   focalPending.set(key,(async()=>{
    const snapshot=await fetchRepository(fullName);
    if(focalKey(fullName)!==key)throw new GitHubApiError("Cadastro alterado durante a consulta; o resultado não será aplicado.",409,"GITHUB_PORTFOLIO_CHANGED");
    if(snapshot.status==="ok"||old?.key!==key||old?.snapshot?.status!=="ok"){
     focalSnapshots.delete(fullName);
     while(focalSnapshots.size>=256)focalSnapshots.delete(focalSnapshots.keys().next().value);
     focalSnapshots.set(fullName,{key,at:clock(),snapshot});
    }
    logCache("focal_snapshot",{repository:fullName,status:snapshot.status});
    return snapshot;
   })().finally(()=>focalPending.delete(key)));
  }
  return focalPending.get(key);
 }
 async function hydrateMissingRepositories(payload){
  const missing=payload.projects.flatMap(project=>project.repositories).filter(repo=>repo.snapshot?.status==="not_queried");
  if(missing.length)await Promise.allSettled(missing.map(repo=>getRepositorySnapshot(repo.fullName)));
 }

 async function fetchRepository(fullName){
  let metadata;try{metadata=(await request("/repos/"+fullName)).data;}catch(error){return{fullName,status:error.status===404?"not_found_or_no_access":"unavailable",htmlUrl:"https://github.com/"+fullName,errors:[{code:error.code||"GITHUB_REQUEST_FAILED",message:error.message}]};}
  const prefix="/repos/"+fullName;
  const results=await Promise.all([settled(prefix+"/branches?per_page=100"),settled(openIssuePath(fullName)),settled(prefix+"/pulls?state=open&per_page=100"),settled(prefix+"/releases?per_page=5"),settled(prefix+"/actions/runs?per_page=1"),settled(prefix+"/commits?sha="+encodeURIComponent(metadata.default_branch)+"&per_page=1"),settled(prefix+"/issues?state=all&sort=created&direction=desc&per_page=100")]);
  const [branches,issues,pulls,releases,runs,commits,latestIssueResult]=results,errors=results.filter(x=>x.error).map(x=>x.error),asArray=x=>Array.isArray(x)?x:[];
  const openIssues=asArray(issues.data).filter(x=>!x.pull_request).map(x=>({number:x.number,title:x.title,state:x.state,url:x.html_url,updatedAt:x.updated_at,labels:(x.labels||[]).map(l=>l.name)}));
  const latestIssue=asArray(latestIssueResult.data).find(x=>!x.pull_request);
  const latestIssueState=latestIssueResult.error||(!latestIssue&&asArray(latestIssueResult.data).length===100)?"unavailable":latestIssue?"available":"empty";
  const openPulls=asArray(pulls.data).map(x=>({number:x.number,title:x.title,state:x.state,draft:x.draft,url:x.html_url,updatedAt:x.updated_at,headSha:x.head?.sha||null,baseBranch:x.base?.ref||null}));
  const run=runs.data?.workflow_runs?.[0],release=asArray(releases.data).find(x=>!x.draft&&!x.prerelease),commit=asArray(commits.data)[0];
  return{fullName,status:errors.length?"partial":"ok",htmlUrl:metadata.html_url,isPrivate:metadata.private,defaultBranch:metadata.default_branch,description:metadata.description||"",pushedAt:metadata.pushed_at,updatedAt:metadata.updated_at,branches:asArray(branches.data).map(x=>({name:x.name,sha:x.commit?.sha||null})),branchesTruncated:asArray(branches.data).length===100,latestCommit:commit?{sha:commit.sha,message:(commit.commit?.message||"").split("\n")[0],date:commit.commit?.committer?.date||commit.commit?.author?.date||null,url:commit.html_url}:null,latestIssue:latestIssue?{number:latestIssue.number,title:latestIssue.title,state:latestIssue.state,url:latestIssue.html_url,createdAt:latestIssue.created_at,updatedAt:latestIssue.updated_at}:null,latestIssueState,openIssues,openIssuesTruncated:asArray(issues.data).length===100,openPulls,openPullsTruncated:asArray(pulls.data).length===100,latestRelease:release?{tag:release.tag_name,name:release.name,publishedAt:release.published_at,draft:release.draft,prerelease:release.prerelease,url:release.html_url}:null,workflowRunState:runs.error?"unavailable":run?"available":"empty",releaseState:releases.error?"unavailable":release?"available":"empty",latestWorkflowRun:run?{id:run.id,name:run.name,event:run.event,status:run.status,conclusion:run.conclusion,createdAt:run.created_at,updatedAt:run.updated_at,headSha:run.head_sha,headBranch:run.head_branch,url:run.html_url}:null,errors};
 }

 async function getLatestIssues(repositories=[]){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(!Array.isArray(repositories))throw new GitHubApiError("Lista de repositórios inválida para consultar Issues.",400,"GITHUB_INVALID_PROJECT_REPOSITORIES");
  const fullNames=[...new Set(repositories.map(item=>item?.fullName))];
  if(fullNames.some(fullName=>{
   if(typeof fullName!=="string")return true;
   const parts=fullName.split("/");
   return parts.length!==2||parts.some(part=>!/^[-A-Za-z0-9_.]{1,100}$/.test(part))||parts[0].length>39;
  }))throw new GitHubApiError("O projeto contém uma referência de repositório inválida.",400,"GITHUB_INVALID_PROJECT_REPOSITORIES");
  return Promise.all(fullNames.map(async fullName=>{
   for(let page=1;page<=20;page++){
    const result=await request("/repos/"+fullName+"/issues?state=all&sort=created&direction=desc&per_page=100&page="+page);
    if(!Array.isArray(result.data))throw new GitHubApiError("Resposta inválida ao consultar Issues de "+fullName+".",502,"GITHUB_INVALID_LATEST_ISSUES");
    const issue=result.data.find(item=>item&&!item.pull_request);
    if(issue){
     if(!Number.isSafeInteger(issue.number)||typeof issue.title!=="string"||!["open","closed"].includes(issue.state)||typeof issue.html_url!=="string"||typeof issue.created_at!=="string"||typeof issue.updated_at!=="string")
      throw new GitHubApiError("A Issue mais recente de "+fullName+" veio incompleta.",502,"GITHUB_INCOMPLETE_LATEST_ISSUE");
     return{fullName,latestIssue:{number:issue.number,title:issue.title,state:issue.state,url:issue.html_url,createdAt:issue.created_at,updatedAt:issue.updated_at},latestIssueState:"available"};
    }
    if(!result.link.includes('rel="next"'))return{fullName,latestIssue:null,latestIssueState:"empty"};
   }
   throw new GitHubApiError("A consulta de Issues excedeu o limite de paginação para "+fullName+".",502,"GITHUB_LATEST_ISSUE_PAGINATION_LIMIT");
  }));
 }


 async function getProjectOpenIssues(repositories=[]){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  if(!Array.isArray(repositories))throw new GitHubApiError("Lista de repositórios inválida para consultar Issues abertas.",400,"GITHUB_INVALID_PROJECT_REPOSITORIES");
  const fullNames=[...new Set(repositories.map(item=>item?.fullName))];
  if(fullNames.some(fullName=>{
   if(typeof fullName!=="string")return true;
   const parts=fullName.split("/");
   return parts.length!==2||parts.some(part=>!/^[-A-Za-z0-9_.]{1,100}$/.test(part))||parts[0].length>39;
  }))throw new GitHubApiError("O projeto contém uma referência de repositório inválida.",400,"GITHUB_INVALID_PROJECT_REPOSITORIES");
  return Promise.all(fullNames.map(async fullName=>{
   const issues=[],seen=new Set();let totalOpenIssues=0;
   for(let page=1;page<=20;page++){
    const result=await request(openIssuePath(fullName,page));
    if(!Array.isArray(result.data))throw new GitHubApiError("Resposta inválida ao consultar Issues abertas de "+fullName+".",502,"GITHUB_INVALID_OPEN_ISSUES");
    for(const item of result.data){
     if(item?.pull_request)continue;
     if(!item||!Number.isSafeInteger(item.number)||item.number<=0||typeof item.title!=="string"||item.state!=="open"||typeof item.html_url!=="string"||item.html_url.toLowerCase()!==("https://github.com/"+fullName+"/issues/"+item.number).toLowerCase()||!Number.isFinite(Date.parse(item.created_at))||!Number.isFinite(Date.parse(item.updated_at)))
      throw new GitHubApiError("Uma Issue aberta de "+fullName+" veio incompleta.",502,"GITHUB_INCOMPLETE_OPEN_ISSUE");
     if(seen.has(item.number))throw new GitHubApiError("A paginação de Issues abertas mudou durante a consulta de "+fullName+". Tente novamente.",502,"GITHUB_OPEN_ISSUE_PAGE_CHANGED");
     seen.add(item.number);totalOpenIssues++;
     if(issues.length<30){
      const raw=typeof item.body==="string"?item.body:"";
      const summary=raw.replace(/<!--[\s\S]*?-->/g," ").replace(/<[^>]*>/g," ").replace(/\[([^\]]+)\]\([^)]*\)/g,"$1").replace(/https?:\/\/\S+/g," ").replace(/[`*_>#~|]/g," ").replace(/\s+/g," ").trim();
      issues.push({
       number:item.number,title:item.title,state:"open",url:item.html_url,
       createdAt:item.created_at,updatedAt:item.updated_at,
       labels:(Array.isArray(item.labels)?item.labels:[]).map(label=>typeof label?.name==="string"?label.name:"").filter(Boolean).slice(0,10),
       summary:summary?summary.slice(0,220).trim()+(summary.length>220?"…":""):"Descrição não fornecida na Issue."
      });
     }
    }
    if(!result.link.includes('rel="next"'))return{fullName,totalOpenIssues,issues,truncated:totalOpenIssues>issues.length,state:totalOpenIssues?"available":"empty"};
   }
   throw new GitHubApiError("A consulta de Issues abertas excedeu o limite de paginação para "+fullName+"; a lista não é considerada completa.",502,"GITHUB_OPEN_ISSUE_PAGINATION_LIMIT");
  }));
 }

 async function getRecentAgentComments({since,perPage=100,maxPages=5,repositories:requestedRepositories}={}){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  const current=now(),candidate=since?new Date(since):new Date(current.getTime()-6*60*60*1000);
  if(!Number.isFinite(candidate.getTime())||candidate>new Date(current.getTime()+60_000)||candidate<new Date(current.getTime()-24*60*60*1000))
   throw new GitHubApiError("Janela de consulta de eventos inválida; use um timestamp recente (máximo 24 horas).",400,"GITHUB_INVALID_AGENT_EVENT_WINDOW");
  const pageSize=Math.min(Math.max(1,Number(perPage)||100),100),pageLimit=Math.min(Math.max(1,Number(maxPages)||5),5);
  let repositories;
  if(requestedRepositories===undefined){
   const discovery=await discoverProjects();
   repositories=[...new Set(discovery.projects.flatMap(p=>p.repositories.map(r=>r.fullName)))].sort();
  }else{
   if(!Array.isArray(requestedRepositories)||requestedRepositories.length>50||
      requestedRepositories.some(name=>typeof name!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(name))||
      new Set(requestedRepositories).size!==requestedRepositories.length)
    throw new GitHubApiError("Lista de repositórios para polling inválida.",400,"GITHUB_INVALID_AGENT_EVENT_REPOSITORIES");
   repositories=[...requestedRepositories].sort();
  }
  const events=[],warnings=[];
  for(const fullName of repositories){
   let page=1,hasNext=false;
   do{
    const path="/repos/"+fullName+"/issues/comments?since="+encodeURIComponent(candidate.toISOString())+"&per_page="+pageSize+"&sort=created&direction=asc&page="+page;
    const result=await request(path);
    if(!Array.isArray(result.data))throw new GitHubApiError("Resposta inválida ao listar comentários de "+fullName+".",502,"GITHUB_INVALID_ISSUE_COMMENTS");
    hasNext=result.link.includes('rel="next"');
    for(const comment of result.data){
     const body=typeof comment.body==="string"?comment.body:"";
     if(!body.includes("<!-- AGENT_PROTOCOL_EVENT -->"))continue;
     if(!["OWNER","MEMBER","COLLABORATOR"].includes(comment.author_association))continue;
     const created=Date.parse(comment.created_at||""),updated=Date.parse(comment.updated_at||"");
     if(!Number.isFinite(created)||!Number.isFinite(updated)||Math.abs(updated-created)>5000)continue;
     const issueNumber=Number(String(comment.issue_url||"").match(/\/issues\/(\d+)$/)?.[1]);
     if(!Number.isInteger(issueNumber)||issueNumber<1)continue;
     const issue=(await request("/repos/"+fullName+"/issues/"+issueNumber)).data;
     if(issue?.pull_request)continue;
     events.push({
      headers:{"x-github-event":"issue_comment","x-github-delivery":"poll-"+String(comment.id)},
      body:{
       action:"created",
       repository:{full_name:fullName,owner:{login:OWNER}},
       issue:{number:issue.number,title:issue.title,html_url:issue.html_url},
       comment:{id:comment.id,body,author_association:comment.author_association,user:{login:comment.user?.login||""},created_at:comment.created_at,html_url:comment.html_url}
      }
     });
    }
    page++;
   }while(hasNext&&page<=pageLimit);
   if(hasNext)warnings.push({repository:fullName,code:"GITHUB_AGENT_EVENT_PAGE_LIMIT",message:"Mais comentários recentes que o limite de páginas; a próxima consulta continuará na janela sobreposta."});
  }
  events.sort((a,b)=>String(a.body.comment.created_at).localeCompare(String(b.body.comment.created_at)));
  return{source:"GitHub REST API",checkedAt:current.toISOString(),since:candidate.toISOString(),repositoryCount:repositories.length,eventCount:events.length,events,warnings};
 }
 async function getProjectHistory(projects,{sinceByRepo={}}={}){
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  const output=[];
  for(const project of projects||[]){
   const activityDays=new Map();let activityIncomplete=false;
   const localDay=value=>{const parts=new Intl.DateTimeFormat("en-CA",{timeZone:"America/Sao_Paulo",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(value));const get=type=>parts.find(part=>part.type===type)?.value||"";return get("year")+"-"+get("month")+"-"+get("day");};
   for(const reference of project.repositories||[]){
    const fullName=reference.fullName,prefix="/repos/"+fullName,meta=(await request(prefix)).data;
    const add=event=>output.push({...event,projectId:project.id,repository:fullName});
    if(meta.created_at)add({eventId:"github:repository:"+fullName+":created",occurredAt:meta.created_at,category:"repository_created",confidence:"confirmed",title:"Repositório criado",summary:"O repositório "+fullName+" foi criado no GitHub. Esta data não é tratada automaticamente como início do projeto.",sourceName:"GitHub Repository",sourceUrl:meta.html_url});
    const cursor=sinceByRepo[fullName]||"";
    let page=1,hasNext=false,commits=[];
    do{const result=await request(prefix+"/commits?"+(cursor?"since="+encodeURIComponent(cursor)+"&":"")+"per_page=100&page="+page);if(!Array.isArray(result.data))throw new GitHubApiError("Resposta inválida ao consultar commits de "+fullName+".",502,"GITHUB_INVALID_COMMIT_HISTORY");commits.push(...result.data);hasNext=result.link.includes('rel="next"');page++;}while(hasNext&&page<=11);
    const truncated=hasNext,oldest=commits.at(-1);
    if(truncated)activityIncomplete=true;
    for(const commit of commits){
     const date=commit.commit?.committer?.date||commit.commit?.author?.date;
     if(!date||!Number.isFinite(Date.parse(date)))continue;
     const day=localDay(date);
     let bucket=activityDays.get(day);
     if(!bucket){bucket={count:0,lastDate:"",url:"",sha:""};activityDays.set(day,bucket);}
     bucket.count++;
     if(!bucket.lastDate||Date.parse(date)>Date.parse(bucket.lastDate)){bucket.lastDate=date;bucket.url=commit.html_url||"";bucket.sha=commit.sha||"";}
    }
    if(!cursor&&oldest){const date=oldest.commit?.committer?.date||oldest.commit?.author?.date;if(date)add({eventId:"github:commit:"+oldest.sha,occurredAt:date,category:"project_start",confidence:truncated?"estimated":"confirmed",title:"Primeiro commit encontrado",summary:(oldest.commit?.message||"Commit inicial").split("\n")[0].slice(0,500)+(truncated?" — histórico anterior não totalmente percorrido.":" — histórico de commits percorrido até o início disponível."),sourceName:"GitHub Commit",sourceUrl:oldest.html_url,sha:oldest.sha});}
    const newest=commits[0],newestDate=newest?.commit?.committer?.date||newest?.commit?.author?.date;
    if(newest&&newestDate)add({eventId:"github:cursor:"+fullName+":"+newest.sha,occurredAt:newestDate,category:"collection_cursor",confidence:"confirmed",title:"Cursor de coleta",summary:"Controle técnico da coleta incremental; não é um marco visual.",sourceName:"GitHub Commit",sourceUrl:newest.html_url,sha:newest.sha});
    const milestones=commits.filter(c=>/\b(launch|initial|first|release|milestone|architecture|bootstrap|mvp|v[0-9]+|lançamento|inicial|primeira|marco|arquitetura|fundação)\b/i.test((c.commit?.message||"").split("\n")[0])).slice(0,8);
    for(const c of milestones){const date=c.commit?.committer?.date||c.commit?.author?.date;if(date)add({eventId:"github:commit:"+c.sha,occurredAt:date,category:"milestone",confidence:"confirmed",title:(c.commit?.message||"Marco de desenvolvimento").split("\n")[0].slice(0,160),summary:"Marco identificado pelo assunto do commit. O evento comprova alteração no código, não publicação ou homologação.",sourceName:"GitHub Commit",sourceUrl:c.html_url,sha:c.sha});}
    const issues=await request(prefix+"/issues?state=all&sort=created&direction=asc&per_page=100");
    const firstIssue=Array.isArray(issues.data)?issues.data.find(x=>!x.pull_request):null;
    if(firstIssue)add({eventId:"github:issue:"+fullName+":"+firstIssue.number,occurredAt:firstIssue.created_at,category:"first_issue",confidence:"confirmed",title:"Primeira Issue encontrada",summary:firstIssue.title,sourceName:"GitHub Issue",sourceUrl:firstIssue.html_url});
    const pulls=await request(prefix+"/pulls?state=all&sort=created&direction=asc&per_page=100");
    const firstPull=Array.isArray(pulls.data)?pulls.data[0]:null;
    if(firstPull)add({eventId:"github:pull:"+fullName+":"+firstPull.number,occurredAt:firstPull.created_at,category:"first_pull_request",confidence:"confirmed",title:"Primeiro Pull Request encontrado",summary:firstPull.title,sourceName:"GitHub Pull Request",sourceUrl:firstPull.html_url});
    const releases=await request(prefix+"/releases?per_page=100");
    let releaseRows=Array.isArray(releases.data)?releases.data:[],releaseConfidence="confirmed";
    if(releases.link.includes('rel="next"')){
     const lastLink=releases.link.match(/<([^>]+)>;\s*rel="last"/);
     const lastPage=lastLink?new URL(lastLink[1]).searchParams.get("page"):null;
     if(lastPage){const oldestPage=await request(prefix+"/releases?per_page=100&page="+encodeURIComponent(lastPage));if(Array.isArray(oldestPage.data))releaseRows=oldestPage.data;else releaseConfidence="estimated";}
     else releaseConfidence="estimated";
    }
    const release=releaseRows.filter(x=>!x.draft).sort((a,b)=>Date.parse(a.published_at||a.created_at)-Date.parse(b.published_at||b.created_at))[0]||null;
    if(release)add({eventId:"github:release:"+fullName+":"+release.id,occurredAt:release.published_at||release.created_at,category:"release",confidence:releaseConfidence,title:"Primeira release encontrada",summary:(release.name||release.tag_name||"Release")+" ("+release.tag_name+")",sourceName:"GitHub Release",sourceUrl:release.html_url});
   }
   for(const [day,bucket] of activityDays){output.push({eventId:"github:activity-day:"+project.id+":"+day,occurredAt:bucket.lastDate,category:"activity_day",confidence:"confirmed",title:"Atividade de desenvolvimento registrada",summary:"Atividade de desenvolvimento observada em "+day+".",sourceName:"GitHub Commits",sourceUrl:bucket.url||null,sha:bucket.sha||null,activeDays:1,projectId:project.id,repository:null});}
   output.push({eventId:"github:activity-coverage:"+project.id+":"+(activityIncomplete?"partial":"baseline"),occurredAt:now().toISOString(),category:"activity_coverage",confidence:activityIncomplete?"estimated":"confirmed",title:"Cobertura do histórico de commits",summary:activityIncomplete?"A coleta inicial atingiu o limite de paginação; dias ativos anteriores podem estar ausentes.":"Histórico de commits percorrido até o início disponível.",sourceName:"GitHub History Collector",projectId:project.id,repository:null});
  }
  return {events:output,checkedAt:now().toISOString(),projectCount:(projects||[]).length};
 }
 async function buildPortfolioSnapshot(){
  const started=Date.now();
  try{
   const discovery=repositoryCatalogState?discoveryFromRepositoryCatalog(await getRepositoryCatalog({force:true})):await discoverProjects(),unique=[...new Set(discovery.projects.flatMap(p=>p.repositories.map(r=>r.fullName)))];
   const pairs=await Promise.all(unique.map(async name=>[name,await fetchRepository(name)])),snapshots=Object.fromEntries(pairs);
   const payload={source:"GitHub REST API",mode:"live-read-only-auto-discovery",checkedAt:now().toISOString(),cache:"MISS",refreshRecommended:false,discovery:{file:MARKER,owner:OWNER,scannedRepositories:discovery.scannedRepositories,projectsFound:discovery.projects.length,warnings:discovery.warnings},projects:discovery.projects.map(p=>({...p,repositories:p.repositories.map(r=>({...r,snapshot:snapshots[r.fullName]||{fullName:r.fullName,status:"not_queried",errors:[]}}))}))};
   const quality=assessPortfolioSnapshot(payload),previous=cached,previousQuality=previous?assessPortfolioSnapshot(previous.payload):null;
   let persistence={written:false,reason:quality.usable?"not_attempted":"not_usable",quality:quality.quality};
   if(quality.usable){
    try{persistence=await portfolioCache.write(payload);}
    catch(error){persistence={written:false,reason:"write_error",quality:quality.quality,errorCode:error.code||"CACHE_WRITE_FAILED"};}
    if(!previous||quality.complete||!previousQuality?.complete){cached={cachedAt:Date.now(),payload};if(quality.complete)for(const fullName of unique)focalSnapshots.delete(fullName);}
   }
   const retainedPrevious=Boolean(previous&&(!quality.usable||(previousQuality?.complete&&!quality.complete)));
   const result=retainedPrevious
    ?{...previous.payload,cache:"STALE",refreshRecommended:true}
    :{...payload,cache:"MISS",refreshRecommended:false};
   logCache("refresh_complete",{
    durationMs:Date.now()-started,scannedRepositories:discovery.scannedRepositories,
    projects:quality.projects,repositories:quality.repositories,warnings:quality.warnings,
    repositoryStatuses:quality.statusCounts,quality:quality.quality,
    persisted:persistence.written===true,persistenceReason:persistence.reason,
    persistenceErrorCode:persistence.errorCode||null,retainedPrevious
   });
   return result;
  }catch(error){
   logCache("refresh_failed",{durationMs:Date.now()-started,errorCode:error.code||"GITHUB_REFRESH_FAILED"});
   throw error;
  }
 }
 function refreshPortfolio(){
  if(!refreshPromise)refreshPromise=buildPortfolioSnapshot().finally(()=>{refreshPromise=null;});
  return refreshPromise;
 }
 async function getPortfolio(_projects=[],{force=false}={}){
  const started=Date.now();
  if(!token)throw new GitHubApiError("Integração GitHub ainda não configurada no servidor.",503,"GITHUB_NOT_CONFIGURED");
  await loadPortfolioCache();
  await loadRepositoryCatalogCache();
  if(!force&&cached){
   const effectiveCachedAt=Math.max(cached.cachedAt,repositoryCatalogState?.cachedAt||0);
   const ageMs=Math.max(0,Date.now()-effectiveCachedAt),legacyWithoutMarkers=!repositoryCatalogState&&cached.payload.projects.some(p=>p.repositories.some(r=>!Object.hasOwn(r,"lifecycle"))),outcome=ageMs<cacheMs&&!legacyWithoutMarkers?"HIT":"STALE";
   if(repositoryCatalogState&&repositoryCatalogState.payload.repositories.some(r=>r.markerStatus==="registered"&&!Object.hasOwn(r,"lifecycle")))await getRepositoryCatalog({force:true});
   let payload=repositoryCatalogState?reconcilePortfolioSnapshot(cached.payload,repositoryCatalogState.payload):cached.payload;
   if(repositoryCatalogState){await hydrateMissingRepositories(payload);payload=reconcilePortfolioSnapshot(cached.payload,repositoryCatalogState.payload);}
   const quality=assessPortfolioSnapshot(payload);
   logCache("serve",{
    outcome,durationMs:Date.now()-started,ageMs,projects:quality.projects,
    repositories:quality.repositories,quality:quality.quality
   });
   return{...payload,cache:outcome,refreshRecommended:outcome==="STALE"};
  }
  logCache("serve",{outcome:force?"FORCE":"MISS",durationMs:Date.now()-started});
  return refreshPortfolio();
 }
 let logoInFlight=0;const logoWaiters=[];
 const lookupProjectLogo=createProjectLogoLookup({clock,log:logCache,read:async path=>{
  if(logoInFlight<2)logoInFlight++;
  else await new Promise(resolve=>logoWaiters.push(resolve));
  try{return (await readOnce(path,2500)).data;}
  finally{const next=logoWaiters.shift();if(next)next();else logoInFlight--;}
 }});
 async function getProjectLogo(projectId){
  if(!token)return null;
  await Promise.all([loadPortfolioCache(),loadRepositoryCatalogCache()]);
  if(repositoryCatalogState){
   const catalog=repositoryCatalogState.payload;
   const project=discoveryFromRepositoryCatalog(catalog).projects.find(p=>p.id===projectId);
   if(!project)return null;
   const branches=new Map(catalog.repositories.map(repo=>[repo.fullName,repo.defaultBranch]));
   return lookupProjectLogo({...project,repositories:project.repositories.map(repo=>({...repo,defaultBranch:branches.get(repo.fullName)}))});
  }
  const project=cached?.payload?.projects?.find(p=>p.id===projectId);
  if(!project)return null;
  return lookupProjectLogo({...project,repositories:project.repositories.map(repo=>({...repo,defaultBranch:repo.defaultBranch||repo.snapshot?.defaultBranch}))});
 }
  async function writeProjectLifecycle(projectId,input){
  if(!writeToken)throw new GitHubApiError("Credencial de escrita do GitHub indisponível. Atualize .portal-governanca.json diretamente no Git.",503,"GITHUB_WRITE_NOT_CONFIGURED");
  // Fresh discovery prevents selecting a second conflicting marker from cached metadata.
  const discover=await discoverProjects(),project=discover.projects.find(p=>p.id===projectId);
  if(!project||discover.warnings.some(w=>w.code==='GITHUB_PROJECT_METADATA_CONFLICT'&&w.message.includes('project.id '+projectId+' ')))throw new GitHubApiError("Não foi possível verificar todos os marcadores do projeto, nenhuma alteração efetuada.",409,"GITHUB_LIFECYCLE_SOURCE_UNCONFIRMED");
  const target=selectLifecycleRepository(project.repositories);
  if(!target)throw new GitHubApiError("Projeto com múltiplos marcadores: defina um único marcador canônico de ciclo de vida no Git.",409,"GITHUB_LIFECYCLE_SOURCE_CONFLICT");
  const fullName=target.fullName,repo=await getRepositoryForMutation(fullName);
  if(repo.archived||repo.default_branch!==target.defaultBranch)throw new GitHubApiError("Repositório arquivado ou branch padrão alterada.",409,"GITHUB_LIFECYCLE_SOURCE_UNCONFIRMED");
  const markerUrl="/repos/"+fullName+"/contents/"+MARKER+"?ref="+encodeURIComponent(repo.default_branch);
  const current=(await request(markerUrl)).data;
  if(current?.type!=="file"||typeof current.content!=="string"||!current.sha)throw new GitHubApiError("Marcador não confirmado.",409,"GITHUB_MARKER_UNREADABLE");
  const parsed=parseManifest(current.content,repo),raw=JSON.parse(Buffer.from(current.content,"base64").toString("utf8"));
  if(parsed?.id!==projectId||JSON.stringify(parsed.lifecycle)!==JSON.stringify(target.lifecycle??null))throw new GitHubApiError("Marcador alterado durante a consulta. Atualize o projeto antes de registrar.",409,"GITHUB_MARKER_CONFLICT");
  const lifecycle=makeLifecyclePatch(raw.project.lifecycle,input,now().getTime());
  raw.project.lifecycle=lifecycle;
  const changed=await writeFile("/repos/"+fullName+"/contents/"+MARKER,{message:"chore(portfolio): estado e fase "+projectId,content:Buffer.from(JSON.stringify(raw,null,2)+"\n","utf8").toString("base64"),branch:repo.default_branch,sha:current.sha});
  // Never mirror an uncertain write. Git remains the authoritative history.
  const verified=(await request(markerUrl)).data;
  const reread=parseManifest(verified.content,repo);
  if(reread?.id!==projectId||JSON.stringify(reread.lifecycle)!==JSON.stringify(lifecycle)||verified.sha!==changed?.content?.sha)throw new GitHubApiError("Gravação não confirmada pela releitura do Git; consulte o marcador antes de repetir.",409,"GITHUB_LIFECYCLE_READBACK");
  await updateRepositoryCatalogAfterMutation(repo,reread,"registered");
  // Force full refresh for old on-disk snapshot if catalog was not opened before.
  cached=null;cacheLoadPromise=Promise.resolve();
  return {repository:fullName,sha:changed.commit?.sha||null,lifecycle};
 }
 return{writeProjectLifecycle,getPortfolio,getRepositorySnapshot,getProjectLogo,discoverProjects,getAuthorizedProjects,getRepositoryCatalog,registerProject,quickRegisterProject,unregisterProject,getLatestIssues,getProjectOpenIssues,getRecentAgentComments,getProjectHistory};
}
