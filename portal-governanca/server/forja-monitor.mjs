import {readFile,mkdir,open,rename,unlink,lstat} from "node:fs/promises";
import {randomUUID} from "node:crypto";
import {constants as fsConstants} from "node:fs";
import path from "node:path";
import {tmpdir} from "node:os";
import {fileURLToPath} from "node:url";
import {createWorkflowView,demoWorkflowFixtures,matchesMonitorProject} from "./forja-workflows.mjs";
const root=path.dirname(fileURLToPath(import.meta.url));
const contract=JSON.parse(await readFile(path.join(root,"forja-monitor.openapi.json"),"utf8"));
const fixtures=JSON.parse(await readFile(path.join(root,"forja-monitor.fixtures.json"),"utf8"));
const workflowContract=JSON.parse(await readFile(path.join(root,"forja-monitor.workflows.json"),"utf8"));
const schemas={...contract.components.schemas,...workflowContract.components.schemas};
const baseRows=[...fixtures.executions_page1.items,...fixtures.executions_page2.items];
const demo=demoWorkflowFixtures(baseRows);
const live=new Set(["queued","starting","running","stopping"]);
const maxBytes=20*1024*1024;
const maxPages=64;
const clone=x=>structuredClone(x);
function valid(s,v){
 if(s.$ref)return valid(schemas[s.$ref.split("/").at(-1)],v);
 if(s.anyOf)return s.anyOf.some(x=>valid(x,v));
 if("const" in s&&v!==s.const)return false;
 if(s.enum&&!s.enum.includes(v))return false;
 if(s.type==="null")return v===null;
 if(s.type==="object"){
  if(!v||typeof v!=="object"||Array.isArray(v))return false;
  if((s.required||[]).some(k=>!Object.hasOwn(v,k)))return false;
  return Object.entries(v).every(([k,x])=>Object.hasOwn(s.properties||{},k)?valid(s.properties[k],x):s.additionalProperties!==false);
 }
 if(s.type==="array")return Array.isArray(v)&&v.length<=500&&v.every(x=>valid(s.items,x));
 if(s.type==="string")return typeof v==="string"&&v.length<=(s.maxLength||4096)&&(!s.pattern||new RegExp(s.pattern).test(v))&&(!s.format||(s.format==="date-time"&&Number.isFinite(Date.parse(v))&&/T.*(?:Z|[+-]\d\d:\d\d)$/.test(v)));
 if(s.type==="integer")return Number.isSafeInteger(v)&&(s.minimum===undefined||v>=s.minimum);
 if(s.type==="boolean")return typeof v==="boolean";
 return true;
}
export function checkMonitor(name,value){
 if(!schemas[name]||!valid(schemas[name],value))throw Error("monitor_invalid_response");
 const entries=name==="Execution"?[value]:name==="ExecutionPage"?value.items:[];
 for(const row of entries)if(row.id!==[row.instance,row.source,row.job_id].join(":"))throw Error("monitor_identity_mismatch");
 if(value?.items?.length>50)throw Error("monitor_page_limit");
 if(value?.has_more&&!value.next_cursor)throw Error("monitor_cursor_missing");
 if(name==="LogPage"&&Buffer.byteLength(JSON.stringify(value))>16384)throw Error("monitor_log_limit");
 if(name!=="LogPage"&&Buffer.byteLength(JSON.stringify(value))>256*1024)throw Error("monitor_response_limit");
 return value;
}
const err=(status)=>({status,body:clone(fixtures.errors[String(status)]||{error:"invalid_request",message:"Consulta inválida",retry_after_seconds:null})});
export function createMonitorSimulator({scenario="normal"}={}){
 const rows=scenario==="workflow-demo"?[...baseRows,...demo.jobs]:baseRows;
 return async (route,query=new URLSearchParams())=>{
  if(scenario==="unavailable")return err(503);
  if(scenario==="unauthorized")return err(401);
  if(scenario==="forbidden")return err(403);
  if(scenario==="rate_limited")return err(429);
  const cursor=query.get("cursor"), limit=Number(query.get("limit")||50);
  if(!Number.isInteger(limit)||limit<1||limit>50)return err(400);
  if(route==="/v1/health")return {status:200,body:clone(fixtures.health)};
  if(route==="/v1/executions"){
   const filtered=rows.filter(r=>["source","project_id","repository","state"].every(k=>!query.has(k)||query.get(k)===r[k]));
   const size=Math.min(limit,4), key=JSON.stringify([...query].filter(([k])=>k!=="cursor").sort()), cursors=new Map();
   for(let n=size;n<filtered.length;n+=size)cursors.set("mock:"+Buffer.from(key+":"+n).toString("base64url"),n);
   if(cursor&&!cursors.has(cursor))return err(410);
   const start=cursor?cursors.get(cursor):0,end=start+size,more=end<filtered.length;
   return {status:200,body:clone({items:filtered.slice(start,end),next_cursor:more?"mock:"+Buffer.from(key+":"+end).toString("base64url"):null,has_more:more,gap:false,observed_at:fixtures.health.observed_at})};
  }
  const match=/^\/v1\/executions\/(forja-01:(?:executor|broker|admin):[a-f0-9]{32})(?:\/(events|logs))?$/.exec(route);
  if(!match)return err(404);
  const row=rows.find(x=>x.id===match[1]);if(!row)return err(404);
  if(!match[2])return {status:200,body:clone(row.id===fixtures.detail.id?fixtures.detail:row)};
  // A stream watermark survives its last page and every empty tail; catalogue cursor semantics are unchanged.
  const watermark="mock-tail:"+Buffer.from(row.id+":"+match[2]).toString("base64url");
  const empty={items:[],next_cursor:watermark,has_more:false,gap:false,observed_at:fixtures.health.observed_at};
  if(cursor===watermark)return {status:200,body:clone(empty)};
  if(scenario==="gap"&&!cursor)return {status:200,body:clone({...fixtures.gap_page,next_cursor:watermark})};
  if(match[2]==="events"&&row.id===fixtures.events.items[0].execution_id){
   if(cursor&&cursor!==fixtures.events.next_cursor)return err(410);
   return {status:200,body:clone(cursor?{...fixtures.duplicate_event_page,next_cursor:watermark}:fixtures.events)};
  }
  if(cursor)return err(410);
  return {status:200,body:clone(match[2]==="logs"&&row.id===fixtures.events.items[0].execution_id?{...fixtures.logs,next_cursor:watermark}:empty)};
 };
}
export function createMonitorClient(transport,{timeoutMs=4000}={}){
 if(!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>4000)throw Error("monitor_timeout_invalid");
 return async (route,schema,query=new URLSearchParams())=>{
  const abort=new AbortController();let timer;
  try{
   const response=await Promise.race([
    Promise.resolve().then(()=>transport(route,query,{signal:abort.signal})),
    new Promise((_,reject)=>{timer=setTimeout(()=>{abort.abort();reject(Object.assign(Error("monitor_timeout"),{status:503}));},timeoutMs);})
   ]);
   if(!response||!Number.isSafeInteger(response.status))throw Error("monitor_invalid_response");
   if(response.status!==200){checkMonitor("Error",response.body);throw Object.assign(Error(response.body.error),{status:response.status,retryAfter:response.body.retry_after_seconds});}
   return checkMonitor(schema,response.body);
  }finally{clearTimeout(timer);}
 };
}
// Local HTTP test adapter only. No network destination or real credential is accepted from the Portal UI.
export function createMonitorMockHttpTransport({baseUrl,fixtureToken="synthetic-monitor-read",fetchImpl=fetch}){
 const base=new URL(baseUrl);
 if(base.protocol!=="http:"||base.hostname!=="127.0.0.1"||!base.port||base.pathname!=="/"||base.username||base.password||base.search||base.hash)throw Error("monitor_mock_origin_invalid");
 if(fixtureToken!=="synthetic-monitor-read")throw Error("monitor_mock_identity_invalid");
 const routePattern=/^\/v1\/(?:health|executions(?:\/forja-01:(?:executor|broker|admin):[a-f0-9]{32}(?:\/(?:events|logs))?)?)$/;
 return async (route,query=new URLSearchParams(),{signal}={})=>{
  if(!routePattern.test(route))throw Error("monitor_route_denied");
  const url=new URL(route,base);url.search=query.toString();
  const response=await fetchImpl(url,{method:"GET",redirect:"error",signal,cache:"no-store",headers:{Accept:"application/json",Authorization:"Bearer "+fixtureToken}});
  if(!/^application\/json(?:;|$)/i.test(response.headers.get("content-type")||""))throw Error("monitor_content_type");
  const cap=route.endsWith("/logs")?16384:256*1024;
  const declared=response.headers.get("content-length");
  if(declared!==null&&(!/^\d+$/.test(declared)||Number(declared)>cap)){await response.body?.cancel();throw Error("monitor_response_limit");}
  if(!response.body)throw Error("monitor_invalid_response");
  const reader=response.body.getReader(),chunks=[];let bytes=0;
  try{for(;;){const {done,value}=await reader.read();if(done)break;bytes+=value.byteLength;if(bytes>cap)throw Error("monitor_response_limit");chunks.push(Buffer.from(value));}}
  catch(e){await reader.cancel().catch(()=>{});throw e;}
  finally{reader.releaseLock();}
  const body=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(Buffer.concat(chunks)));
  return {status:response.status,body};
 };
}
function empty(){return {version:1,health:null,executions:[],workflows:[],streams:{},lastSync:null,catalogGap:false};}
export function compactMonitorCache(state,limit=maxBytes){
 if(!Number.isSafeInteger(limit)||limit<1024||limit>maxBytes)throw Error("monitor_cache_budget_invalid");
 const bytes=()=>Buffer.byteLength(JSON.stringify(state));
 if(bytes()<=limit)return false;
 const liveIds=new Set(state.executions.filter(r=>live.has(r.state)).map(r=>r.id));
 const order=Object.entries(state.streams).sort(([a,sa],[b,sb])=>Number(liveIds.has(a))-Number(liveIds.has(b))||String(sa.collectedAt||"").localeCompare(String(sb.collectedAt||""))||a.localeCompare(b));
 for(const [,stream] of order){
  while(stream.logs.length&&bytes()>limit){
   const removed=stream.logs.splice(0,Math.max(1,Math.ceil(stream.logs.length/2)));
   stream.logFloor=Math.max(stream.logFloor??-1,...removed.map(l=>l.sequence));
   stream.gap=true;stream.retention=true;
  }
  if(bytes()<=limit)return true;
 }
 if(bytes()>limit)throw Error("monitor_storage_limit");
 return true;
}
function verifyStore(data){
 if(data?.version!==1||!Array.isArray(data.executions)||!data.streams||typeof data.streams!=="object"||Array.isArray(data.streams))throw Error("monitor_store_invalid");
 if(data.health)checkMonitor("Health",data.health);
 if(data.workflows!==undefined){if(!Array.isArray(data.workflows)||data.workflows.length>3200)throw Error("monitor_store_invalid");for(const w of data.workflows)checkMonitor("Workflow",w);}
 for(const r of data.executions)checkMonitor("Execution",r);
 for(const [id,v] of Object.entries(data.streams)){
  if(!/^forja-01:(executor|broker|admin):[a-f0-9]{32}$/.test(id)||!Array.isArray(v.events)||!Array.isArray(v.logs))throw Error("monitor_store_invalid");
  for(const e of v.events){checkMonitor("Event",e);if(e.execution_id!==id)throw Error("monitor_event_identity");}
  for(const l of v.logs)checkMonitor("Log",l);
 }
 return data;
}
export function createMonitorStore(file){
 let queue=Promise.resolve();
 const directory=path.dirname(file);
 async function checkDirectory(){
  const st=await lstat(directory);
  if(!st.isDirectory()||st.isSymbolicLink()||(st.mode&0o077)||(process.getuid&&st.uid!==process.getuid()))throw Error("monitor_store_directory_invalid");
 }
 async function load(){
  let handle;
  try{await checkDirectory();handle=await open(file,fsConstants.O_RDONLY|fsConstants.O_NOFOLLOW);const st=await handle.stat();if(!st.isFile()||st.size>maxBytes||(st.mode&0o077)||(process.getuid&&st.uid!==process.getuid()))throw Error("monitor_store_invalid");return verifyStore(JSON.parse(await handle.readFile("utf8")));}
  catch(e){if(e.code==="ENOENT")return empty();throw e;}
  finally{if(handle)await handle.close();}
 }
 async function save(state){
  verifyStore(state);compactMonitorCache(state);const bytes=JSON.stringify(state);if(Buffer.byteLength(bytes)>maxBytes)throw Error("monitor_storage_limit");
  await mkdir(directory,{recursive:true,mode:0o700});await checkDirectory();
  const tmp=file+"."+randomUUID()+".tmp";let h;
  try{h=await open(tmp,"wx",0o600);await h.writeFile(bytes);await h.sync();await h.close();h=null;await rename(tmp,file);const dir=await open(path.dirname(file),"r");try{await dir.sync();}finally{await dir.close();}}
  finally{if(h)await h.close();await unlink(tmp).catch(e=>{if(e.code!=="ENOENT")throw e;});}
 }
 return {read:load,transaction(fn){const task=queue.then(async()=>{const s=await load();const value=await fn(s);await save(s);return value;});queue=task.catch(()=>{});return task;}};
}
function mergeUnique(previous,next,key){
 const map=new Map(previous.map(x=>[x[key],x]));for(const item of next){
  const old=map.get(item[key]);if(old&&JSON.stringify(old)!==JSON.stringify(item))throw Error("monitor_event_conflict");
  map.set(item[key],item);
 }return [...map.values()].sort((a,b)=>a.sequence-b.sequence);
}
async function pages(client,route,schema,initial=null){
 let cursor=initial;const seen=new Set();const items=[];let gap=false,last=null;
 for(let n=0;n<maxPages;n++){
  const q=new URLSearchParams({limit:"50"});if(cursor)q.set("cursor",cursor);
  const p=await client(route,schema,q);items.push(...p.items);gap ||= p.gap;last=p.next_cursor;
  if(!p.has_more)return {items,gap,cursor:last};
  if(seen.has(last)||last===cursor)throw Error("monitor_cursor_loop");seen.add(last);cursor=last;
 }throw Error("monitor_page_budget");
}
async function readStream(client,id,prior){
 const stream=clone(prior||{events:[],logs:[],eventCursor:null,logCursor:null,gap:false});
 const route="/v1/executions/"+id;
 async function collect(kind,schema,key,cursorKey){
  let page;try{page=await pages(client,route+"/"+kind,schema,stream[cursorKey]);}catch(e){if(e.status!==410)throw e;stream.gap=true;if(kind==="logs")delete stream.logFloor;page=await pages(client,route+"/"+kind,schema);}
  if(kind==="logs"&&page.gap)delete stream.logFloor;
  if(kind==="events"&&page.items.some(x=>x.execution_id!==id))throw Error("monitor_event_identity");
  const items=kind==="logs"&&Number.isSafeInteger(stream.logFloor)?page.items.filter(l=>l.sequence>stream.logFloor):page.items;
  stream[kind]=mergeUnique(stream[kind],items,key);stream[cursorKey]=page.cursor;stream.gap ||= page.gap;
 }
 await collect("events","EventPage","event_id","eventCursor");await collect("logs","LogPage","line_id","logCursor");
 return stream;
}
export function createMonitorCollector({store,transport=createMonitorSimulator(),now=()=>new Date().toISOString(),clock=Date.now,mode="synthetic"}){
 if(!["synthetic","live"].includes(mode))throw Error("monitor_mode_invalid");
 const connection=mode==="live"?"connected":"simulated";
 const client=createMonitorClient(transport);let inFlight=null,backoffUntil=0,failures=0;
 function defer(e){if(e.status===429||e.status===503||(mode==="live"&&(!e.status||[401,403].includes(e.status)))){failures=Math.min(failures+1,4);const seconds=Math.max(e.retryAfter||0,Math.min(60,Math.max(5,5*2**(failures-1))));backoffUntil=clock()+seconds*1000;}}
 function recovered(){failures=0;backoffUntil=0;}
 function refresh(){
  if(inFlight)return inFlight;
  inFlight=store.transaction(async state=>{
   const health=await client("/v1/health","Health");if(health.contract_version!=="1.0")throw Error("incompatible_contract");
   let p;try{p=await pages(client,"/v1/executions","ExecutionPage");}catch(e){if(e.status!==410)throw e;p=await pages(client,"/v1/executions","ExecutionPage");p.gap=true;}
   const old=new Map(state.executions.map(r=>[r.id,r]));
   for(const r of p.items){const prev=old.get(r.id);if(!prev||Date.parse(r.observed_at)>=Date.parse(prev.observed_at))old.set(r.id,r);}
   for(const r of old.values())if(!p.items.some(x=>x.id===r.id))r.observation="stale";
   state.executions=[...old.values()];state.health=health;state.lastSync=now();state.catalogGap=Boolean(state.catalogGap||p.gap);
   if(mode==="live"){
    let w;try{w=await pages(client,"/v1/workflows","WorkflowPage");}catch(e){if(e.status!==410)throw e;w=await pages(client,"/v1/workflows","WorkflowPage");w.gap=true;}
    const previous=new Map((state.workflows||[]).map(r=>[r.run_id,{...r,observation:"stale"}]));
    for(const row of w.items){const old=previous.get(row.run_id);if(!old||Date.parse(row.observed_at)>=Date.parse(old.observed_at))previous.set(row.run_id,row);}
    state.workflows=[...previous.values()];state.catalogGap ||= w.gap;
   }
   // Collect independently of the details view. Bound work and prioritize rows never collected.
   const eligible=p.items.filter(row=>row.observation==="fresh"&&(!state.streams[row.id]||state.streams[row.id].collectionError||state.streams[row.id].observedAt!==row.observed_at||live.has(row.state)));
   eligible.sort((a,b)=>Number(!live.has(a.state))-Number(!live.has(b.state))||(state.streams[a.id]?.collectedAt||"").localeCompare(state.streams[b.id]?.collectedAt||""));
   const deadline=clock()+3500;
   for(const row of eligible.slice(0,8)){
    if(clock()>=deadline)break;
    const prior=state.streams[row.id];
    try{state.streams[row.id]={...await readStream(client,row.id,prior),observedAt:row.observed_at,collectedAt:now(),collectionError:false};}
    catch(e){state.streams[row.id]={...(prior||{events:[],logs:[],eventCursor:null,logCursor:null,gap:false}),collectedAt:now(),collectionError:true};defer(e);if(backoffUntil>clock())break;}
   }
   if(backoffUntil<=clock())recovered();compactMonitorCache(state);return clone(state);
  }).finally(()=>{inFlight=null;});return inFlight;
 }
 async function snapshot(){
  try{if(clock()<backoffUntil)throw Error("monitor_backoff");return {...await refresh(),connection,mode};}
  catch(e){defer(e);const s=await store.read();return {...s,executions:s.executions.map(r=>({...r,observation:"stale"})),workflows:(s.workflows||[]).map(r=>({...r,observation:"stale"})),connection:"unavailable",mode};}
 }
 async function detail(id){
  try{if(clock()<backoffUntil)throw Error("monitor_backoff");return await store.transaction(async s=>{
   const route="/v1/executions/"+id;
   const row=await client(route,"Execution");
   if(row.id!==id)throw Error("monitor_identity_mismatch");
   const stream={...await readStream(client,id,s.streams[id]),observedAt:row.observed_at,collectedAt:now(),collectionError:false};
   const previous=s.executions.findIndex(x=>x.id===id);
   if(previous<0)s.executions.push(row);else if(Date.parse(row.observed_at)>=Date.parse(s.executions[previous].observed_at))s.executions[previous]=row;
   s.streams[id]=stream;compactMonitorCache(s);return {mode,connection,execution:previous<0?row:s.executions[previous],...clone(stream)};
  });}catch(e){defer(e);if(e.status===404)throw e;const s=await store.read();const row=s.executions.find(r=>r.id===id);if(!row)throw e;return {mode,connection:"unavailable",execution:{...row,observation:"stale"},...(s.streams[id]||{events:[],logs:[],gap:false})};}
 }
 return {snapshot,detail};
}
// Scheduler prepared for an explicitly started synthetic lab. Runtime activation is not implied.
export function createMonitorScheduler({collector,activeMs=5000,idleMs=30000,onError=()=>{}}){
 let stopped=true,timer=null,inFlight=null;
 async function tick(){
  if(stopped)return;
  let delay=idleMs;
  try{const s=await collector.snapshot();if(s.connection!=="unavailable"&&s.executions.some(r=>live.has(r.state)))delay=activeMs;}
  catch{onError("monitor_poll_failed");}
  finally{if(!stopped){timer=setTimeout(()=>{inFlight=tick();},delay);timer.unref?.();}}
 }
 return {start(){if(!stopped)return;stopped=false;inFlight=tick();},async stop(){stopped=true;clearTimeout(timer);await inFlight;}};
}
export function createPortalMonitor({file,mode="synthetic",transport,getPortfolio=async()=>({projects:[]}),scheduled=false}={}){
 if(!["synthetic","live"].includes(mode))throw Error("monitor_mode_invalid");
 if(mode==="live"&&(!file||typeof transport!=="function"))throw Error("monitor_live_profile_required");
 const target=file||process.env.PORTAL_FORJA_MOCK_STORE||(process.env.NODE_ENV==="development"?path.join(tmpdir(),"portal-forja-mock-"+(process.getuid?.()??"local"),"history.json"):"/data/portal-cache/forja-monitor-mock-v1.json");
 const store=createMonitorStore(target),collector=createMonitorCollector({store,transport:transport||createMonitorSimulator({scenario:"workflow-demo"}),mode});
 let latest=null;
 const scheduler=scheduled?createMonitorScheduler({collector:{async snapshot(){latest=await collector.snapshot();return latest;}}}):null;
 scheduler?.start();
 async function projectMap(){
  try{const data=await getPortfolio(),map=new Map();for(const p of data.projects||[])for(const r of p.repositories||[]){const repo=r.fullName||r.full_name;if(typeof repo!=="string"||typeof p.id!=="string")continue;const key=repo.toLowerCase();map.set(key,map.has(key)&&map.get(key)!==p.id?null:p.id);}return map;}catch{return new Map();}
 }
 function bind(rows,map){return rows.map(r=>({...r,project_id:r.repository?map.get(r.repository.toLowerCase())||null:null}));}
 return async function monitorRoute(pathname,query){
  if(pathname==="/api/v1/forja-monitor"){
   const project=query.get("project")||null,state=query.get("state")||null,source=query.get("source")||null;
   if(project&&!/^[a-z0-9_-]{1,120}$/.test(project)||state&&!["queued","starting","running","stopping","succeeded","failed","cancelled","unknown"].includes(state)||source&&!["executor","broker","admin"].includes(source))return err(400);
   const s=scheduled?(latest||await collector.snapshot()):await collector.snapshot();
   const map=mode==="live"?await projectMap():null;
   const executions=map?bind(s.executions,map):s.executions;
   const workflows=map?bind(s.workflows||[],map):demo.runs;
   const view=query.get("view")||"jobs";
   if(!["jobs","workflows"].includes(view))return err(400);
   const workflowView=createWorkflowView(executions,workflows,{project,connection:s.connection,strict:mode!=="live"});
   const rows=executions.filter(r=>(!project||(mode==="live"?r.project_id===project:matchesMonitorProject(r.project_id,project)))&&(!state||r.state===state)&&(!source||r.source===source));
   const ordered=rows.sort((a,b)=>Date.parse(b.observed_at)-Date.parse(a.observed_at)||a.id.localeCompare(b.id));
   const offset=Number(query.get("offset")||0);if(!Number.isSafeInteger(offset)||offset<0)return err(400);
   const common={mode:s.mode,connection:s.connection,health:s.health,lastSync:s.lastSync,catalogGap:Boolean(s.catalogGap),streamIssues:Object.values(s.streams).filter(x=>x.collectionError).length};
   if(view==="workflows"){
    const groups=workflowView.groups,unlinked=workflowView.unlinked;
    return {status:200,body:{...common,items:[],total:groups.length,active:workflowView.counts.running,workflowView:{counts:workflowView.counts,groups:groups.slice(offset,offset+50),unlinked:unlinked.slice(0,50),unlinkedTotal:unlinked.length}}};
   }
   return {status:200,body:{...common,items:ordered.slice(offset,offset+50),total:ordered.length,active:ordered.filter(r=>["starting","running","stopping"].includes(r.state)&&r.observation==="fresh").length}};
  }
  const match=/^\/api\/v1\/forja-monitor\/(forja-01:(?:executor|broker|admin):[a-f0-9]{32})$/.exec(pathname);
  if(!match)return err(404);
  try{const d=await collector.detail(match[1]);if(mode==="live")d.execution=bind([d.execution],await projectMap())[0];return {status:200,body:d};}catch(e){return err(e.status===404?404:503);}
 };
}
