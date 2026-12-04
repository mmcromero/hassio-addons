import {test} from "node:test";
import assert from "node:assert/strict";
import {readFile,mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {createWorkflowView,demoWorkflowFixtures} from "../server/forja-workflows.mjs";
import {checkMonitor,createMonitorSimulator,createPortalMonitor,compactMonitorCache,createMonitorCollector,createMonitorStore} from "../server/forja-monitor.mjs";
const f=JSON.parse(await readFile(new URL("../server/forja-monitor.fixtures.json",import.meta.url),"utf8"));
const base=[...f.executions_page1.items,...f.executions_page2.items],demo=demoWorkflowFixtures(base),rows=[...base,...demo.jobs];
test("two distinct active projects and second workflow waiting for the same project",()=>{
 const result=createWorkflowView(rows,demo.runs);
 assert.deepEqual(result.counts,{running:2,waiting:1,finished:2,unlinked:6,stale:0});
 assert.equal(result.groups.filter(r=>r.project_id==="artesao-digital").length,2);
 const active=result.groups.find(r=>r.run_id===demo.runs[0].run_id);assert.equal(active.linked_jobs,2);assert.equal(active.active_jobs,1);assert.equal(active.tasks[0].position,"completed");assert.equal(active.tasks[0].refs[0].job.kind,"npm-cache");
 assert.equal(result.groups.find(r=>r.status==="waiting_for_worker").linked_jobs,0);
});
test("global and project views preserve identity; admin stays unlinked",()=>{
 const result=createWorkflowView(rows,demo.runs,{project:"artesao_digital"});
 assert.equal(result.groups.length,2);assert.equal(result.unlinked.length,0);
 assert.ok(createWorkflowView(rows,demo.runs).unlinked.some(r=>r.source==="admin"));
 assert.equal(createWorkflowView(rows,demo.runs,{project:"portal-governanca"}).groups.length,1);
});
test("no grouping by similar repository or SHA and no double assignment",()=>{
 const result=createWorkflowView(rows,demo.runs.slice(1));
 assert.ok(result.unlinked.some(r=>r.id===demo.jobs[0].id));
 assert.throws(()=>createWorkflowView(rows,[...demo.runs,{...demo.runs[0],run_id:"f".repeat(64)}]),/membership_conflict/);
 const changed=rows.map(r=>r.id===demo.jobs[0].id?{...r,commit:"f".repeat(40)}:r);
 assert.throws(()=>createWorkflowView(changed,demo.runs),/binding_mismatch/);
});
test("missing execution retains explicit reference without inventing a job",()=>{
 const result=createWorkflowView(rows.filter(j=>j.id!==demo.jobs[0].id),demo.runs);
 assert.equal(result.groups.find(r=>r.run_id===demo.runs[0].run_id).missing_jobs,1);
});
test("disconnection does not report historical workflows as currently running",()=>{
 const result=createWorkflowView(rows,demo.runs,{connection:"unavailable"});
 assert.equal(result.counts.running,0);assert.equal(result.counts.waiting,0);assert.equal(result.counts.stale,5);
});
test("demo rows conform to pinned v1 job schema, not an altered contract",()=>{
 for(const row of demo.jobs)assert.equal(checkMonitor("Execution",row).id,row.id);
});
test("stream watermark survives empty tail for events and logs",async()=>{
 const sim=createMonitorSimulator(),id=base[1].id;
 const eventPage=await sim("/v1/executions/"+id+"/events");
 const overlap=await sim("/v1/executions/"+id+"/events",new URLSearchParams({cursor:eventPage.body.next_cursor}));
 assert.equal(overlap.body.has_more,false);assert.ok(overlap.body.next_cursor);
 const tail=await sim("/v1/executions/"+id+"/events",new URLSearchParams({cursor:overlap.body.next_cursor}));
 assert.deepEqual(tail.body.items,[]);assert.equal(tail.body.next_cursor,overlap.body.next_cursor);
 const logs=await sim("/v1/executions/"+id+"/logs");
 const tailLog=await sim("/v1/executions/"+id+"/logs",new URLSearchParams({cursor:logs.body.next_cursor}));
 assert.deepEqual(tailLog.body.items,[]);assert.equal(tailLog.body.next_cursor,logs.body.next_cursor);
});

test("BFF uses the same synthetic job catalogue for both views and canonical project aliases",async()=>{
 const dir=await mkdtemp(path.join(tmpdir(),"forja-workflow-test-"));
 try{
  const route=createPortalMonitor({file:path.join(dir,"history.json")});
  const all=await route("/api/v1/forja-monitor",new URLSearchParams({view:"workflows"}));
  assert.equal(all.status,200);assert.equal(all.body.workflowView.counts.running,2);
  const jobView=await route("/api/v1/forja-monitor",new URLSearchParams());
  assert.equal(jobView.body.total,11);
  const scoped=await route("/api/v1/forja-monitor",new URLSearchParams({view:"workflows",project:"avisaqui"}));
  assert.equal(scoped.body.workflowView.groups.length,2);
  const scopedJobs=await route("/api/v1/forja-monitor",new URLSearchParams({project:"avisaqui"}));
  assert.equal(scopedJobs.body.total,2);
 }finally{await rm(dir,{recursive:true,force:true});}
});

test("cache retention removes only oldest local log segments, preserving catalogue, events and watermarks",()=>{
 const row=base[1],log=f.logs.items[0],event=f.events.items[0];
 const state={executions:[row],streams:{[row.id]:{events:[event],logs:Array.from({length:40},(_,i)=>({...log,line_id:"log:"+i,sequence:i,message:"a".repeat(1000)})),eventCursor:"event-tail",logCursor:"log-tail",gap:false}}};
 const before=structuredClone(state.executions);assert.equal(compactMonitorCache(state,10000),true);
 const stream=state.streams[row.id];assert.deepEqual(state.executions,before);assert.deepEqual(stream.events,[event]);assert.equal(stream.logCursor,"log-tail");assert.equal(stream.eventCursor,"event-tail");assert.equal(stream.gap,true);assert.ok(stream.logFloor>=0);assert.ok(Buffer.byteLength(JSON.stringify(state))<=10000);
});

test("expired log cursor after source restart must not suppress new generation",async()=>{
 const dir=await mkdtemp(path.join(tmpdir(),"forja-generation-test-")),file=path.join(dir,"history.json"),id=base[1].id;
 try{
  const store=createMonitorStore(file);
  await createMonitorCollector({store}).snapshot();
  await store.transaction(s=>{s.streams[id].logCursor="expired";s.streams[id].logFloor=999;});
  const original=createMonitorSimulator();
  const transport=async(route,q)=>{
   if(route==="/v1/executions/"+id+"/logs"&&!q.get("cursor")){
    const response=await original(route,q);response.body.items=[{...f.logs.items[0],line_id:"restart-generation:log:1",sequence:1}];return response;
   }
   return original(route,q);
  };
  const d=await createMonitorCollector({store,transport}).detail(id);
  assert.equal(d.gap,true);assert.ok(d.logs.some(l=>l.line_id==="restart-generation:log:1"));
 }finally{await rm(dir,{recursive:true,force:true});}
});
