import {test} from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,rm,readFile,writeFile,chmod,symlink,stat} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import http from "node:http";
import {once} from "node:events";
import {spawnSync} from "node:child_process";
import {checkMonitor,createMonitorSimulator,createMonitorClient,createMonitorStore,createMonitorCollector,createMonitorMockHttpTransport,createMonitorScheduler,createPortalMonitor} from "../server/forja-monitor.mjs";

const id="forja-01:broker:00000000000000000000000000000002";
const fixtures=JSON.parse(await readFile(new URL("../server/forja-monitor.fixtures.json",import.meta.url),"utf8"));
const simulator=createMonitorSimulator();
async function lab(fn){const d=await mkdtemp(path.join(tmpdir(),"portal-monitor-native-"));try{await fn(path.join(d,"history.json"),d);}finally{await rm(d,{recursive:true,force:true});}}
async function httpLab(handler,fn){const server=http.createServer(handler);server.listen(0,"127.0.0.1");await once(server,"listening");try{await fn("http://127.0.0.1:"+server.address().port+"/");}finally{server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}}
function send(res,status,body){res.writeHead(status,{"Content-Type":"application/json"});res.end(JSON.stringify(body));}

test("all 14 pinned responses validate without mutation",()=>{
 const pairs=[["Health",fixtures.health],["ExecutionPage",fixtures.executions_page1],["ExecutionPage",fixtures.executions_page2],["Execution",fixtures.detail],["EventPage",fixtures.events],["EventPage",fixtures.duplicate_event_page],["LogPage",fixtures.logs],["EventPage",fixtures.gap_page],...Object.values(fixtures.errors).map(x=>["Error",x])];
 assert.equal(pairs.length,14);for(const [schema,value] of pairs)assert.deepEqual(checkMonitor(schema,value),value);
});
test("real filesystem: collection before detail, atomic persistence, process restart",()=>lab(async file=>{
 const c=createMonitorCollector({store:createMonitorStore(file)});const s=await c.snapshot();
 assert.equal(s.executions.length,8);assert.equal(s.streams[id].events.length,1);assert.equal(s.streams[id].logs.length,1);
 assert.equal((await stat(file)).mode&0o777,0o600);
 const child=spawnSync(process.execPath,["--input-type=module","-e","import {createMonitorStore} from './server/forja-monitor.mjs'; const s=await createMonitorStore(process.argv[1]).read(); console.log(JSON.stringify({records:s.executions.length,events:s.streams[process.argv[2]].events.length}));",file,id],{cwd:new URL("../",import.meta.url),encoding:"utf8",timeout:5000});
 assert.equal(child.status,0,child.stderr);assert.deepEqual(JSON.parse(child.stdout),{records:8,events:1});
 assert.equal((await c.detail(id)).events.length,1);
}));
test("failed transaction does not replace committed history",()=>lab(async file=>{
 const store=createMonitorStore(file);await createMonitorCollector({store}).snapshot();const before=await readFile(file);
 await assert.rejects(store.transaction(s=>{s.executions=[];throw Error("intentional rollback");}));
 assert.deepEqual(await readFile(file),before);assert.equal((await store.read()).executions.length,8);
}));
test("cache refuses insecure permissions, corrupt data and symbolic links",()=>lab(async(file,dir)=>{
 const store=createMonitorStore(file);await createMonitorCollector({store}).snapshot();
 if(process.platform!=="win32"){await chmod(file,0o644);await assert.rejects(store.read());await chmod(file,0o600);}
 const saved=await readFile(file);await writeFile(file,"not-json");await assert.rejects(store.read());await writeFile(file,saved);
 if(process.platform!=="win32"){const alias=path.join(dir,"alias.json");await symlink(file,alias);await assert.rejects(createMonitorStore(alias).read());}
 assert.equal((await store.read()).executions.length,8);
}));
test("concurrent snapshots share one catalogue collection",()=>lab(async file=>{
 let calls=0;const transport=async(route,q)=>{if(route==="/v1/health")calls++;return simulator(route,q);};
 const c=createMonitorCollector({store:createMonitorStore(file),transport});const s=await Promise.all(Array.from({length:12},()=>c.snapshot()));
 assert.equal(calls,1);assert.ok(s.every(x=>x.executions.length===8));
}));
test("new job discovery and stable historical state after source disconnect",()=>lab(async file=>{
 let phase=0;
 const transport=async(route,q)=>{const r=await simulator(route,q);if(route==="/v1/executions"&&phase===0&&r.status===200)r.body.items=r.body.items.filter(x=>x.id!==fixtures.executions_page2.items[3].id);return phase===2?{status:503,body:fixtures.errors["503"]}:r;};
 const c=createMonitorCollector({store:createMonitorStore(file),transport});
 assert.equal((await c.snapshot()).executions.length,7);phase=1;assert.equal((await c.snapshot()).executions.length,8);phase=2;
 const s=await c.snapshot();assert.equal(s.executions.length,8);assert.equal(s.connection,"unavailable");assert.ok(s.executions.every(x=>x.observation==="stale"));
}));
test("expired event cursor is reconciled; duplicates stay unique",()=>lab(async file=>{
 const store=createMonitorStore(file);await createMonitorCollector({store}).snapshot();
 await store.transaction(s=>{s.streams[id].eventCursor="expired";});
 const d=await createMonitorCollector({store}).detail(id);assert.equal(d.gap,true);assert.equal(d.events.length,1);assert.ok(d.eventCursor);
}));
test("429 obeys backoff and recovers without changing execution result",()=>lab(async file=>{
 let clock=1000,calls=0,phase=0;
 const transport=async(route,q)=>{if(route==="/v1/health"){calls++;if(phase===1)return {status:429,body:fixtures.errors["429"]};}return simulator(route,q);};
 const c=createMonitorCollector({store:createMonitorStore(file),transport,clock:()=>clock});
 await c.snapshot();phase=1;assert.equal((await c.snapshot()).connection,"unavailable");assert.equal(calls,2);
 phase=0;assert.equal((await c.snapshot()).connection,"unavailable");assert.equal(calls,2);clock+=30001;
 const s=await c.snapshot();assert.equal(s.connection,"simulated");assert.equal(calls,3);assert.equal(s.executions.find(x=>x.id===id).state,"failed");
}));
test("timeout rejects and aborts transport",async()=>{
 let aborted=false;const c=createMonitorClient((_,__,{signal})=>new Promise(()=>signal.addEventListener("abort",()=>{aborted=true;})),{timeoutMs:25});
 await assert.rejects(c("/v1/health","Health"),{message:"monitor_timeout"});assert.equal(aborted,true);
});
test("actual loopback HTTP: only five GET paths; synthetic auth; no redirect or oversized response",()=>httpLab(async(req,res)=>{
 const u=new URL(req.url,"http://127.0.0.1");
 if(req.method!=="GET"||req.headers.authorization!=="Bearer synthetic-monitor-read"){send(res,403,fixtures.errors["403"]);return;}
 if(u.searchParams.has("redirect")){res.writeHead(302,{Location:"/v1/health"}).end();return;}
 if(u.searchParams.has("oversize")){res.writeHead(200,{"Content-Type":"application/json"});res.end("x".repeat(16385));return;}
 if(u.searchParams.has("wrongtype")){res.writeHead(200,{"Content-Type":"text/plain"}).end("{}");return;}
 const r=await simulator(u.pathname,u.searchParams);send(res,r.status,r.body);
},async base=>{
 assert.throws(()=>createMonitorMockHttpTransport({baseUrl:"https://example.invalid/"}),/origin/);
 assert.throws(()=>createMonitorMockHttpTransport({baseUrl:base,fixtureToken:"wrong"}),/identity/);
 const transport=createMonitorMockHttpTransport({baseUrl:base}),c=createMonitorClient(transport);
 assert.equal((await c("/v1/health","Health")).contract_version,"1.0");
 assert.equal((await c("/v1/executions","ExecutionPage")).items.length,4);
 assert.equal((await c("/v1/executions/"+id,"Execution")).id,id);
 assert.equal((await c("/v1/executions/"+id+"/events","EventPage")).items.length,1);
 assert.equal((await c("/v1/executions/"+id+"/logs","LogPage")).items.length,1);
 await assert.rejects(transport("/v1/admin",new URLSearchParams()),/route_denied/);
 await assert.rejects(c("/v1/health","Health",new URLSearchParams({redirect:"1"})));
 await assert.rejects(c("/v1/executions/"+id+"/logs","LogPage",new URLSearchParams({oversize:"1"})),/response_limit/);
 await assert.rejects(c("/v1/health","Health",new URLSearchParams({wrongtype:"1"})),/content_type/);
 const unauthorized=await fetch(base+"v1/health");assert.equal(unauthorized.status,403);
 const post=await fetch(base+"v1/health",{method:"POST",headers:{Authorization:"Bearer synthetic-monitor-read"}});assert.equal(post.status,403);
}));
test("scheduler collects without browser and stops without overlap",async()=>{
 let calls=0,concurrent=0,max=0;
 const collector={async snapshot(){calls++;concurrent++;max=Math.max(max,concurrent);await new Promise(r=>setTimeout(r,8));concurrent--;return {connection:"simulated",executions:[{state:"running"}]};}};
 const scheduler=createMonitorScheduler({collector,activeMs:5,idleMs:10});
 scheduler.start();scheduler.start();
 const deadline=Date.now()+5000;
 while(calls<2&&Date.now()<deadline)await new Promise(r=>setTimeout(r,10));
 const n=calls;await scheduler.stop();await new Promise(r=>setTimeout(r,30));
 assert.ok(n>=2,`scheduler collected only ${n} cycle(s) within 5 seconds`);assert.equal(calls,n);assert.equal(max,1);
});
test("BFF scope and response bounds",()=>lab(async file=>{
 const route=createPortalMonitor({file});
 assert.equal((await route("/api/v1/forja-monitor",new URLSearchParams({state:"bad"}))).status,400);
 assert.equal((await route("/api/v1/forja-monitor/invalid",new URLSearchParams())).status,404);
 const r=await route("/api/v1/forja-monitor",new URLSearchParams({project:"portal-governanca"}));
 assert.equal(r.body.mode,"synthetic");assert.equal(r.body.items.length,1);assert.ok(r.body.items.every(x=>x.project_id==="portal-governanca"));
}));
