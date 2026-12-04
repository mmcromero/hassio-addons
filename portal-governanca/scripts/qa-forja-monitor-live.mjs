import {test} from "node:test";
import assert from "node:assert/strict";
import {mkdtemp,rm,readFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {createPortalMonitor,createMonitorSimulator,checkMonitor} from "../server/forja-monitor.mjs";
import {createConfiguredPortalMonitor} from "../server/forja-monitor-live.mjs";
import {createWorkflowView} from "../server/forja-workflows.mjs";
const f=JSON.parse(await readFile(new URL("../server/forja-monitor.fixtures.json",import.meta.url),"utf8"));
const row={...f.executions_page1.items[0],project_id:null};
const run={run_id:"d".repeat(64),repository:row.repository,project_id:null,label:"oci",commit:row.commit,status:"running",phase:"oci_build_import",observation:"fresh",observed_at:f.health.observed_at,tasks:[{id:"0",label:"offline-oci-v1",position:"current",job_ids:[row.id]}],links_incomplete:true};
const wrap=items=>({items,next_cursor:null,has_more:false,gap:false,observed_at:f.health.observed_at});
const mock=createMonitorSimulator();
const transport=async(route,q)=>{
 if(route==="/v1/health")return {status:200,body:f.health};
 if(route==="/v1/executions")return {status:200,body:wrap([row])};
 if(route==="/v1/workflows")return {status:200,body:wrap([run])};
 return mock(route,q);
};
async function lab(fn){const dir=await mkdtemp(path.join(tmpdir(),"forja-live-test-"));try{await fn(path.join(dir,"live.json"),dir);}finally{await rm(dir,{recursive:true,force:true});}}
test("real profile injection uses real source-shaped data and catalogue mapping, no demo fallback",()=>lab(async file=>{
 let online=true;
 const api=createPortalMonitor({file,mode:"live",transport:(...args)=>online?transport(...args):{status:503,body:f.errors["503"]},getPortfolio:async()=>({projects:[{id:"generic-project",repositories:[{fullName:row.repository}]}]})});
 let r=await api("/api/v1/forja-monitor",new URLSearchParams({view:"workflows",project:"generic-project"}));
 assert.equal(r.status,200);assert.equal(r.body.mode,"live");assert.equal(r.body.workflowView.groups.length,1);assert.equal(r.body.workflowView.groups[0].run_id,run.run_id);assert.equal(r.body.workflowView.groups[0].linked_jobs,1);
 online=false;r=await api("/api/v1/forja-monitor",new URLSearchParams({view:"workflows"}));
 assert.equal(r.body.mode,"live");assert.equal(r.body.connection,"unavailable");assert.equal(r.body.workflowView.counts.running,0);assert.equal(r.body.workflowView.groups.length,1);
}));
test("ambiguous catalogue membership remains visible but is never assigned to two workflows",()=>{
 const other={...run,run_id:"e".repeat(64)};
 const r=createWorkflowView([row],[run,other],{strict:false,connection:"connected"});
 assert.equal(r.unlinked.length,1);assert.ok(r.groups.every(g=>g.linked_jobs===0&&g.missing_jobs===1));
});
test("strict workflow extension rejects extra fields and project claims",()=>{
 assert.equal(checkMonitor("Workflow",run),run);
 assert.throws(()=>checkMonitor("Workflow",{...run,token:"not-allowed"}));
 assert.throws(()=>checkMonitor("Workflow",{...run,project_id:"fabricated"}));
});
test("invalid explicit live config fails closed and never displays demo",()=>lab(async(file,dir)=>{
 const api=await createConfiguredPortalMonitor({configFile:path.join(dir,"absent.json")});
 const r=await api("/api/v1/forja-monitor",new URLSearchParams());
 assert.equal(r.status,503);assert.equal(r.body.error,"source_unavailable");assert.equal(r.body.mode,undefined);
 assert.throws(()=>createPortalMonitor({mode:"live"}));
}));
