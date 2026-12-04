// Synthetic projection for the Portal. The five pinned Forja v1 endpoints remain unchanged.
// Run IDs and physical execution IDs are different namespaces. No inferred membership.
const runId=/^[a-f0-9]{64}$/;
const executionId=/^forja-01:(executor|broker|admin):[a-f0-9]{32}$/;
const states=new Set(["planned","blocked","running","waiting_for_worker","submission_unconfirmed","failed","succeeded"]);
const priority={running:0,waiting_for_worker:1,submission_unconfirmed:2,blocked:3,planned:4,failed:5,succeeded:6};
// Canonical IDs from the verified project manifests; aliases apply only to the synthetic catalogue.
const aliases=[["artesao-digital","artesao_digital"],["avisaqui","pager-virtual"]];
export const matchesMonitorProject=(a,b)=>a===b||aliases.some(g=>g.includes(a)&&g.includes(b));
export function createWorkflowView(executions,workflows,{project=null,connection="simulated",strict=true}={}){
 const jobs=new Map();for(const row of executions){if(!executionId.test(row.id)||jobs.has(row.id))throw Error("workflow_job_identity");jobs.set(row.id,row);}
 const owner=new Map(),ids=new Set(),countsByJob=new Map();
 if(!strict)for(const run of workflows)for(const task of run.tasks||[])for(const id of task.job_ids||[])countsByJob.set(id,(countsByJob.get(id)||0)+1);
 const groups=workflows.map(run=>{
  if(!runId.test(run.run_id)||ids.has(run.run_id)||!states.has(run.status)||!Array.isArray(run.tasks)||!run.repository||(strict&&!run.project_id))throw Error("workflow_run_invalid");
  ids.add(run.run_id);const taskIds=new Set(),members=[];
  const tasks=run.tasks.map(task=>{
   if(!task.id||taskIds.has(task.id)||!["completed","current","planned","unknown"].includes(task.position)||!Array.isArray(task.job_ids))throw Error("workflow_task_invalid");
   taskIds.add(task.id);
   const refs=task.job_ids.map(id=>{
    if(!executionId.test(id)||owner.has(id))throw Error("workflow_membership_conflict");
    const job=jobs.get(id),mismatch=job&&(job.source==="admin"||job.repository!==run.repository||job.project_id!==run.project_id||job.commit!==run.commit);
    if(!strict&&(countsByJob.get(id)>1||mismatch))return {id,job:null,ambiguous:true};
    if(mismatch)throw Error("workflow_binding_mismatch");
    owner.set(id,run.run_id);
    if(job)members.push(job);
    return {id,job:job||null};
   });return {id:task.id,label:task.label,position:task.position,refs};
  });
  return {run_id:run.run_id,repository:run.repository,project_id:run.project_id,label:run.label,commit:run.commit,status:run.status,phase:run.phase,observed_at:run.observed_at,observation:connection==="unavailable"?"stale":run.observation,tasks,links_incomplete:!!run.links_incomplete,linked_jobs:members.length,missing_jobs:tasks.flatMap(t=>t.refs).filter(r=>!r.job).length,active_jobs:connection==="unavailable"?0:members.filter(j=>["starting","running","stopping"].includes(j.state)&&j.observation==="fresh").length};
 }).filter(run=>!project||(strict?matchesMonitorProject(run.project_id,project):run.project_id===project)).sort((a,b)=>priority[a.status]-priority[b.status]||a.run_id.localeCompare(b.run_id));
 const scoped=executions.filter(j=>!project||(strict?matchesMonitorProject(j.project_id,project):j.project_id===project));
 const unlinked=scoped.filter(j=>!owner.has(j.id));
 const counts={running:groups.filter(g=>g.status==="running"&&g.observation==="fresh").length,waiting:groups.filter(g=>g.status==="waiting_for_worker"&&g.observation==="fresh").length,finished:groups.filter(g=>["failed","succeeded"].includes(g.status)).length,unlinked:unlinked.length,stale:groups.filter(g=>g.observation!=="fresh").length};
 return {groups,unlinked,counts};
}
export function demoWorkflowFixtures(baseRows){
 const byId=id=>baseRows.find(r=>r.id.endsWith(id));
 const id=(source,n)=>"forja-01:"+source+":"+n.toString(16).padStart(32,"0");
 const observed="2026-12-03T14:00:00Z";
 function job(n,source,project,commit,state,kind,stage){
  const template=byId("00000000000000000000000000000006");
  return {...template,id:id(source,n),job_id:n.toString(16).padStart(32,"0"),source,repository:project==="artesao-digital"?"mmcromero/fabricacao_e_orcamentos":project==="avisaqui"?"mmcromero/pager-virtual":"mmcromero/"+project,project_id:project,issue:null,mission:null,branch:"desenvolvimento",commit,candidate_id:null,plan_sha256:null,kind,recipe:kind,stage,native_state:state,state,observation:"fresh",evidence:"pending",created_at:null,started_at:null,finished_at:null,duration_ms:null,duration_source:"unknown",observed_at:observed,exit_code:null,outcome:"pending",reason:null,tests:null,stages:[],artifacts:[]};
 }
 const a=job(21,"broker","artesao-digital","1".repeat(40),"running","oci-build","docker_buildx");
 const b=job(22,"executor","avisaqui","2".repeat(40),"running","validation","tests");
 const prepared={...job(23,"broker","artesao-digital",a.commit,"succeeded","npm-cache",null),evidence:"verified",outcome:"passed",exit_code:0};
 const task=(id,label,position,job_ids=[])=>({id,label,position,job_ids});
 const run=(key,label,repository,project_id,commit,status,phase,tasks)=>({run_id:key.repeat(64),label,repository,project_id,commit,status,phase,tasks,observation:"fresh",observed_at:observed});
 const portal=byId("00000000000000000000000000000001");
 const failed=byId("00000000000000000000000000000002");
 return {jobs:[a,b,prepared],runs:[
  run("1","Fabricação ARM64",a.repository,a.project_id,a.commit,"running","oci_build_import",[task("dependencies","Preparação das dependências","completed",[prepared.id]),task("build","Fabricação da imagem","current",[a.id]),task("validation","Validação prevista no plano simulado","planned")]),
  run("2","Validação da aplicação",b.repository,b.project_id,b.commit,"running","execute",[task("validate","Testes da aplicação","current",[b.id])]),
  run("3","Segunda fabricação",a.repository,a.project_id,"3".repeat(40),"waiting_for_worker","prepare",[task("build","Fabricação da imagem","current")]),
  run("4","Fabricação concluída",portal.repository,portal.project_id,portal.commit,"succeeded","prepare",[task("build","Fabricação da imagem","completed",[portal.id])]),
  run("5","Fabricação com falha",failed.repository,failed.project_id,failed.commit,"failed","oci_build_import",[task("build","Fabricação da imagem","current",[failed.id])])
 ]};
}
