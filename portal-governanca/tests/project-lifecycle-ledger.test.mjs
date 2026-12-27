import {describe,it,expect,beforeEach,afterEach} from "vitest";
import {mkdtemp,rm,readFile} from "node:fs/promises";
import path from "node:path";
import os from "node:os";
import {createLedger} from "../server/ledger.mjs";
const stamp="2026-12-01T00:00:00.000Z";
const entry=(overrides={})=>({type:"project_lifecycle",projectId:"demo",title:"Estado de projeto",summary:"Operação comprovada por teste real",
 productStatus:"operation",deliveryPhase:"maintenance",environment:"HA",responsible:"Marco",sourceUrl:"https://example.test/evidence",observedAt:stamp,...overrides});
describe("estado e fase do produto no ledger canônico",()=>{
 let dir,file,ledger;
 beforeEach(async()=>{dir=await mkdtemp(path.join(os.tmpdir(),"portal-lifecycle-"));file=path.join(dir,"history.ndjson");ledger=createLedger({filePath:file});});
 afterEach(async()=>rm(dir,{recursive:true,force:true}));
 it("grava as duas dimensões e a fonte, sem transformar decisão em PASS",async()=>{
   const saved=await ledger.append(entry());
   expect(saved).toMatchObject({type:"project_lifecycle",productStatus:"operation",deliveryPhase:"maintenance",sourceUrl:"https://example.test/evidence",observedAt:stamp,status:null});
   expect((await ledger.list()).integrity).toBe("valid");
 });
 it("rejeita campo ausente, enum inválido, URL insegura e operação sem ambiente",async()=>{
   for(const override of [{projectId:""},{sourceUrl:""},{responsible:""},{observedAt:"x"},{productStatus:"PASS"},{deliveryPhase:"bogus"}])
      await expect(ledger.append(entry(override))).rejects.toMatchObject({code:"INVALID_PROJECT_LIFECYCLE"});
   await expect(ledger.append(entry({environment:""}))).rejects.toMatchObject({code:"PROJECT_OPERATION_EVIDENCE_REQUIRED"});
   await expect(ledger.append(entry({sourceUrl:"https://user:secret@example.test"}))).rejects.toMatchObject({code:"INVALID_SOURCE_URL"});
   await expect(ledger.append(entry({productStatus:"paused",deliveryPhase:"testing"}))).rejects.toMatchObject({code:"INVALID_PROJECT_LIFECYCLE_PHASE"});
   expect((await ledger.list()).total).toBe(0);
 });
 it("migração idempotente, não substitui estado já registrado, nem reabre projeto encerrado",async()=>{
   await ledger.append(entry({projectId:"manual",productStatus:"paused",deliveryPhase:"paused"}));
   await ledger.append({type:"timeline_event",eventId:"terminal",occurredAt:stamp,confidence:"confirmed",category:"project_end",sourceName:"Portal",title:"Encerrado",summary:"Decisão humana",projectId:"legacy"});
   const baseline=[entry(),entry({projectId:"manual"}),entry({projectId:"legacy"})];
   expect(await ledger.importLifecycleBaseline(baseline)).toHaveLength(1);
   expect(await ledger.importLifecycleBaseline(baseline)).toHaveLength(0);
   await expect(ledger.append(entry({projectId:"legacy"}))).rejects.toMatchObject({code:"PROJECT_ALREADY_TERMINAL"});
   const states=(await ledger.listProjectSummaries()).lifecycleRecords;
   expect(states).toHaveLength(2);
   expect(states.find(x=>x.projectId==="manual").productStatus).toBe("paused");
 });
 it("decisões mais recentes não desaparecem pelo limite de homologações",async()=>{
   await ledger.append(entry());await ledger.append(entry({projectId:"other"}));
   await ledger.append(entry({deliveryPhase:"development"}));
   for(let i=0;i<5;i++)await ledger.append({type:"homologation",status:"PASS",title:"Test",summary:"Escopo independente",projectId:"other"});
   const result=await ledger.listProjectSummaries({recordLimit:1});
   expect(result.records).toHaveLength(1);
   expect(result.totalRecords).toBe(5);
   expect(result.lifecycleRecords).toHaveLength(2);
   expect(result.lifecycleRecords.find(x=>x.projectId==="demo").deliveryPhase).toBe("development");
 });
 it("uma fase isolada preserva a evidência original do produto no resumo",async()=>{
   await ledger.append(entry());
   await ledger.append(entry({productStatus:null,deliveryPhase:"testing",environment:"",sourceUrl:"https://example.test/test-new-feature"}));
   const result=await ledger.listProjectSummaries();
   expect(result.lifecycleRecords).toHaveLength(2);
   expect(result.lifecycleRecords[0]).toMatchObject({productStatus:null,deliveryPhase:"testing"});
   expect(result.lifecycleRecords[1]).toMatchObject({productStatus:"operation",sourceUrl:"https://example.test/evidence"});
   await expect(ledger.append(entry({productStatus:null,deliveryPhase:null}))).rejects.toMatchObject({code:"INVALID_PROJECT_LIFECYCLE"});
 });
 it("a importação fornecida é restrita aos onze registros históricos comprovados",async()=>{
   const baseline=JSON.parse(await readFile(new URL("../server/migrations/project-lifecycle-20261225.json",import.meta.url),"utf8"));
   expect(baseline).toHaveLength(11);
   expect(await ledger.importLifecycleBaseline(baseline)).toHaveLength(11);
   const r=(await ledger.listProjectSummaries()).lifecycleRecords;
   expect(r.find(x=>x.projectId==="central-de-artefatos").productStatus).toBe("homologation");
   expect(r.find(x=>x.projectId==="factory-runner").productStatus).toBe("paused");
   expect(r.find(x=>x.projectId==="umdoislab-wallet").productStatus).toBe("operation");
   expect(await ledger.importLifecycleBaseline(baseline)).toHaveLength(0);
 });
 it("rejeita duplicatas de alias antes de qualquer gravação",async()=>{
   await expect(ledger.importLifecycleBaseline([entry({projectId:"artesao-digital"}),entry({projectId:"artesao_digital"})])).rejects.toMatchObject({code:"INVALID_LIFECYCLE_MIGRATION"});
   expect((await ledger.list()).total).toBe(0);
 });
});
