import {describe,expect,it} from "vitest";
import {createHash} from "node:crypto";
import {kanbanCredentialContract,kanbanCredentialDefinition,kanbanCredentialMetadata,kanbanCredentialProfileId,kanbanInventoryItems,persistKanbanCredential,validateKanbanCredentialRequest} from "../server/kanban-credential-intake.mjs";
import {isAllowedPostPath} from "../server/ingress.mjs";

describe("entrada manual de credenciais Kanban G6",()=>{
 it("define PAT positivo com repo+project e PAT negativo somente project",()=>{
  expect(kanbanCredentialContract("github-pat-positive").scope).toEqual(["project","repo"]);
  expect(kanbanCredentialContract("github-pat-negative").scope).toEqual(["project"]);
  expect(kanbanCredentialDefinition("github-pat-negative").scopeLabel).toContain("sem repo");
 });
 it("gera referência estável correspondente ao caminho KV v2",()=>{
  const path="external-credentials/data/github/kanban-g6/github-pat-positive";
  expect(kanbanCredentialProfileId("github-pat-positive")).toBe(createHash("sha256").update(path).digest("hex").slice(0,32));
 });
 it("aceita somente os dois tipos autorizados, valor não vazio e expiração opcional válida",()=>{
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"ghp_synthetic_test_value",expiresAt:""})).toMatchObject({credentialId:"github-pat-positive"});
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-negative",value:"synthetic",expiresAt:"2027-01-31"}).expiresAt).toBe("2027-01-31");
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-production",value:"synthetic"})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"synthetic",extra:"x"})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:""})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"synthetic\n"})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"synthetic",expiresAt:"2027-02-31"})).toBeNull();
 });
 it("prepara metadados sem conter valor secreto",()=>{
  const metadata=kanbanCredentialMetadata("github-pat-positive","a".repeat(32),"");
  expect(metadata.vaultItemId).toBe("a".repeat(32));
  expect(metadata.notes).not.toContain("ghp_");
  expect(metadata).not.toHaveProperty("value");
 });
});


const OWNER="a".repeat(32);
const POSITIVE="github-pat-positive";
const PROFILE=kanbanCredentialProfileId(POSITIVE);
const SYNTHETIC_SECRET="synthetic-kanban-pat-never-real";
const storedRow={id:PROFILE,credential:POSITIVE,label:"PAT positivo sintético",state:"stored"};
const emptyRow={id:PROFILE,credential:POSITIVE,label:"PAT positivo sintético",state:"empty"};
const inventory=(credentials=[],write_enabled=true)=>({status:200,data:{write_enabled,credentials}});

function fakeCatalog(){
 const records=[];
 const recordId="11111111-1111-4111-8111-111111111111";
 return {
  records,
  async list(){return {items:records.map(item=>({...item}))};},
  async save(input){
   const index=records.findIndex(item=>item.id===input.id&&input.id);
   const item={...input,id:input.id||recordId,createdAt:input.createdAt||"2026-12-04T00:00:00.000Z",updatedAt:"2026-12-04T00:01:00.000Z"};
   if(index>=0)records[index]=item;else records.push(item);
   return {item,action:index>=0?"updated":"created"};
  }
 };
}
function fakeOwner(steps){
 const calls=[];
 const ownerInventory=async request=>{
  calls.push({operation:request.operation,value:request.value});
  const step=steps.shift();
  if(!step||step.operation!==request.operation)throw new Error("Unexpected owner inventory operation: "+request.operation);
  if(step.throw)throw new Error("synthetic transport failure");
  return step.response;
 };
 return {ownerInventory,calls};
}
const request=()=>({credentialId:POSITIVE,value:SYNTHETIC_SECRET,expiresAt:""});

describe("persistência owner-only dos PATs Kanban G6",()=>{
 it.each([true,false])("reconcilia resposta perdida com stored e write_enabled=%s",async writeEnabled=>{
  const catalog=fakeCatalog();
  const owner=fakeOwner([
   {operation:"inventory_list",response:inventory()},
   {operation:"inventory_register",response:{status:200,data:{id:PROFILE,state:"prepared"}}},
   {operation:"inventory_list",response:inventory([emptyRow])},
   {operation:"inventory_store",response:{status:503,error:"ADMIN_UNAVAILABLE_RECONCILE"}},
   {operation:"inventory_list",response:inventory([storedRow],writeEnabled)}
  ]);
  const diagnostics=[];
  const payload=request();
  const result=await persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload,onDiagnostic:e=>diagnostics.push(e)});
  expect(result).toMatchObject({credentialId:POSITIVE,state:"stored",version:1,recoveredAfterAmbiguousResponse:true});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list","inventory_register","inventory_list","inventory_store","inventory_list"]);
  expect(owner.calls.filter(call=>call.operation==="inventory_store")).toHaveLength(1);
  expect(payload.value).toBe("");
  expect(catalog.records[0]).toMatchObject({vaultState:"stored",vaultVersion:1,status:"active"});
  expect(JSON.stringify(result)).not.toContain(SYNTHETIC_SECRET);
  expect(JSON.stringify(catalog.records)).not.toContain(SYNTHETIC_SECRET);
  expect(JSON.stringify(diagnostics)).not.toContain(SYNTHETIC_SECRET);
 });
 it("não reenvia quando o item já estava armazenado",async()=>{
  const catalog=fakeCatalog();
  const owner=fakeOwner([{operation:"inventory_list",response:inventory([storedRow])}]);
  const payload=request();
  const result=await persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload});
  expect(result).toMatchObject({state:"stored",version:1,alreadyStored:true});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list"]);
  expect(payload.value).toBe("");
  expect(catalog.records[0]).toMatchObject({vaultState:"stored",vaultVersion:1});
 });
 it("bloqueia perfil indisponível identificado apenas pela referência",async()=>{
  const catalog=fakeCatalog();
  const row={id:PROFILE,credential:"",label:"Credencial em preparação",state:"unavailable"};
  expect(kanbanInventoryItems([row])).toMatchObject([{credentialId:POSITIVE,state:"unavailable"}]);
  const owner=fakeOwner([{operation:"inventory_list",response:inventory([row])}]);
  await expect(persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload:request()}))
   .rejects.toMatchObject({code:"KANBAN_CREDENTIAL_STATE_UNAVAILABLE",stage:"inventory_list_before"});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list"]);
 });
 it("recupera uma preparação cuja resposta se perdeu",async()=>{
  const catalog=fakeCatalog();
  const owner=fakeOwner([
   {operation:"inventory_list",response:inventory()},
   {operation:"inventory_register",response:{status:503,error:"ADMIN_UNAVAILABLE_RECONCILE"}},
   {operation:"inventory_list",response:inventory([emptyRow])},
   {operation:"inventory_store",response:{status:200,data:{state:"stored",version:1}}}
  ]);
  const result=await persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload:request()});
  expect(result).toMatchObject({state:"stored",version:1,recoveredAfterAmbiguousResponse:false});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list","inventory_register","inventory_list","inventory_store"]);
 });
 it("reprepara um perfil unconfirmed antes de enviar o PAT",async()=>{
  const catalog=fakeCatalog();
  const unconfirmedRow={...emptyRow,state:"unconfirmed"};
  const owner=fakeOwner([
   {operation:"inventory_list",response:inventory([unconfirmedRow])},
   {operation:"inventory_register",response:{status:200,data:{id:PROFILE,state:"prepared"}}},
   {operation:"inventory_list",response:inventory([emptyRow])},
   {operation:"inventory_store",response:{status:200,data:{state:"stored",version:1}}}
  ]);
  const result=await persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload:request()});
  expect(result).toMatchObject({state:"stored",version:1});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list","inventory_register","inventory_list","inventory_store"]);
 });
 it("confirma stored para o PAT negativo se outra tentativa gravou durante a preparação",async()=>{
  const credentialId="github-pat-negative";
  const profileId=kanbanCredentialProfileId(credentialId);
  const catalog=fakeCatalog();
  const owner=fakeOwner([
   {operation:"inventory_list",response:inventory()},
   {operation:"inventory_register",response:{status:200,data:{id:profileId,state:"prepared"}}},
   {operation:"inventory_list",response:inventory([{id:profileId,credential:credentialId,state:"stored"}])}
  ]);
  const payload={...request(),credentialId};
  await expect(persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload}))
   .resolves.toMatchObject({credentialId,state:"stored",version:1,alreadyStored:true});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list","inventory_register","inventory_list"]);
  expect(payload.value).toBe("");
 });
 it("não declara sucesso quando a releitura confirma que o valor continua vazio",async()=>{
  const catalog=fakeCatalog();
  const owner=fakeOwner([
   {operation:"inventory_list",response:inventory()},
   {operation:"inventory_register",response:{status:200,data:{id:PROFILE,state:"prepared"}}},
   {operation:"inventory_list",response:inventory([emptyRow])},
   {operation:"inventory_store",response:{status:503,error:"ADMIN_UNAVAILABLE_RECONCILE"}},
   {operation:"inventory_list",response:inventory([emptyRow])}
  ]);
  const payload=request();
  await expect(persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload}))
   .rejects.toMatchObject({status:503,code:"KANBAN_CREDENTIAL_STORE_UNCONFIRMED",stage:"inventory_store"});
  expect(payload.value).toBe("");
  expect(catalog.records[0]).toMatchObject({vaultState:"pending"});
  expect(JSON.stringify(catalog.records)).not.toContain(SYNTHETIC_SECRET);
 });
 it("não envia valor se o inventário não estiver liberado",async()=>{
  const catalog=fakeCatalog();
  const owner=fakeOwner([{operation:"inventory_list",response:inventory([],false)}]);
  const payload=request();
  await expect(persistKanbanCredential({catalog,ownerInventory:owner.ownerInventory,principal:OWNER,payload}))
   .rejects.toMatchObject({status:503,code:"KANBAN_OPENBAO_NOT_READY"});
  expect(owner.calls.map(call=>call.operation)).toEqual(["inventory_list"]);
  expect(payload.value).toBe("");
 });
 it("aceita somente a rota POST exata do intake manual",()=>{
  expect(isAllowedPostPath("/api/v1/credentials/kanban-manual")).toBe(true);
  expect(isAllowedPostPath("/api/v1/credentials/kanban-manual/extra")).toBe(false);
 });
});
