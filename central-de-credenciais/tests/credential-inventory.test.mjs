import {describe,expect,it,vi} from "vitest";
import {storeOwnerCredential} from "../server/credential-inventory.mjs";

const principal="b".repeat(32);
const recordId="11111111-1111-4111-8111-111111111111";
const profileId="a".repeat(32);
const sampleInput={name:"GitHub Kanban",type:"api_token",credentialFormat:"Classic PAT",
 provider:"GitHub",service:"Kanban",purpose:"Acesso às Issues",account:"owner",
 scope:"issues:read, issues:write",projectIds:["portal-governanca"],consumers:["MCP Kanban"],
 environment:"produção",configLocation:"OpenBao",vaultItemName:"",vaultItemId:"",
 expiresAt:"2027-01-31",status:"active",responsible:"Proprietário",rotationMethod:"",
 revokeUrl:"https://github.com/settings/tokens",notes:"Primeiro caso real; valor não incluído."};

function fakeCatalog(initial=[]){
 const records=new Map(initial.map(item=>[item.id,{...item}]));
 const save=vi.fn(async input=>{
  const id=input.id||recordId;
  const old=records.get(id);
  const item={...input,id,createdAt:old?.createdAt||"2026-12-04T00:00:00.000Z",updatedAt:"2026-12-04T00:01:00.000Z"};
  records.set(id,item);
  return {item,action:old?"updated":"created"};
 });
 return {records,list:vi.fn(async()=>({items:[...records.values()]})),save};
}

function fakeOwnerInventory(steps){
 const calls=[];
 const ownerInventory=vi.fn(async request=>{
  calls.push({...request});
  const step=steps.shift();
  if(!step)throw new Error("Unexpected ownerInventory call: "+request.operation);
  if(step.operation!==request.operation)throw new Error("Expected "+step.operation+" got "+request.operation);
  if(step.error)throw step.error;
  return step.response;
 });
 return {ownerInventory,calls};
}

describe("inventário genérico de credenciais no OpenBao",()=>{
 it("armazena credencial de qualquer provedor e nunca grava o segredo no catálogo",async()=>{
  const secret="synthetic-pat-value-only-for-automated-test";
  const catalog=fakeCatalog();
  const remote=fakeOwnerInventory([
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[]}}},
   {operation:"inventory_register",response:{status:200,data:{id:profileId,state:"prepared"}}},
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[{id:profileId,state:"empty"}]}}},
   {operation:"inventory_store",response:{status:200,data:{id:profileId,state:"stored",version:1}}}
  ]);
  const result=await storeOwnerCredential({catalog,externalProfileAdmin:{ownerInventory:remote.ownerInventory},principal,input:sampleInput,secret});
  expect(result.item).toMatchObject({id:recordId,vaultItemId:profileId,vaultState:"stored",vaultVersion:1});
  const register=remote.calls.find(call=>call.operation==="inventory_register");
  expect(register.contract).toMatchObject({service:"github",consumer:"owner-inventory",label:"GitHub Kanban",scope:["owner-inventory"]});
  expect(register.contract.credential).toBe("cred-11111111111141118111111111111111");
  expect(remote.calls.find(call=>call.operation==="inventory_store").value).toBe(secret);
  for(const [saved] of catalog.save.mock.calls){
   expect(saved).not.toHaveProperty("secret");
   expect(JSON.stringify(saved)).not.toContain(secret);
  }
 });

 it("recusa a gravação antes de encaminhar o segredo quando o gate do OpenBao está fechado",async()=>{
  const catalog=fakeCatalog();
  const remote=fakeOwnerInventory([
   {operation:"inventory_list",response:{status:200,data:{write_enabled:false,credentials:[]}}}
  ]);
  await expect(storeOwnerCredential({catalog,externalProfileAdmin:{ownerInventory:remote.ownerInventory},principal,input:sampleInput,secret:"synthetic-value"}))
   .rejects.toMatchObject({status:503,code:"OPENBAO_INVENTORY_NOT_READY"});
  expect(remote.calls.map(call=>call.operation)).toEqual(["inventory_list"]);
  expect(catalog.save).not.toHaveBeenCalled();
 });

 it("não sobrescreve um segredo já armazenado; rotação exige novo registro",async()=>{
  const existing={...sampleInput,id:recordId,vaultItemId:profileId,vaultState:"stored",vaultVersion:1};
  const catalog=fakeCatalog([existing]);
  const remote=fakeOwnerInventory([
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[{id:profileId,state:"stored"}]}}}
  ]);
  await expect(storeOwnerCredential({catalog,externalProfileAdmin:{ownerInventory:remote.ownerInventory},principal,input:existing,secret:"replacement-value"}))
   .rejects.toMatchObject({status:409,code:"CREDENTIAL_ALREADY_STORED"});
  expect(remote.calls.map(call=>call.operation)).toEqual(["inventory_list"]);
  expect(catalog.save).not.toHaveBeenCalled();
 });

 it("reconcilia resposta perdida consultando o estado antes de declarar falha",async()=>{
  const catalog=fakeCatalog();
  const remote=fakeOwnerInventory([
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[]}}},
   {operation:"inventory_register",response:{status:200,data:{id:profileId,state:"prepared"}}},
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[{id:profileId,state:"empty"}]}}},
   {operation:"inventory_store",error:Error("synthetic response lost")},
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[{id:profileId,state:"stored"}]}}}
  ]);
  const result=await storeOwnerCredential({catalog,externalProfileAdmin:{ownerInventory:remote.ownerInventory},principal,input:sampleInput,secret:"synthetic-reconciled-value"});
  expect(result.vault).toEqual({state:"stored",version:1});
  expect(result.item.vaultState).toBe("stored");
 });

 it("persiste a incerteza após perda de resposta e bloqueia nova gravação para o ID",async()=>{
  const catalog=fakeCatalog();
  const empty={status:200,data:{write_enabled:true,credentials:[{id:profileId,state:"empty"}]}};
  const remote=fakeOwnerInventory([
   {operation:"inventory_list",response:{status:200,data:{write_enabled:true,credentials:[]}}},
   {operation:"inventory_register",response:{status:200,data:{id:profileId,state:"prepared"}}},
   {operation:"inventory_list",response:empty},
   {operation:"inventory_store",error:Error("synthetic response lost")},
   {operation:"inventory_list",error:Error("synthetic reconciliation unavailable")},
   {operation:"inventory_list",response:empty},
  ]);
  const request={catalog,externalProfileAdmin:remote,principal,secret:"synthetic-value"};
  await expect(storeOwnerCredential({...request,input:sampleInput})).rejects
   .toMatchObject({code:"OPENBAO_CREDENTIAL_STORE_UNCONFIRMED"});
  expect(catalog.records.get(recordId)).toMatchObject({vaultState:"unconfirmed",vaultItemId:profileId});
  await expect(storeOwnerCredential({...request,input:{...sampleInput,id:recordId}})).rejects
   .toMatchObject({status:409,code:"OPENBAO_CREDENTIAL_STORE_UNCONFIRMED"});
  expect(remote.calls.filter(call=>call.operation==="inventory_store")).toHaveLength(1);
 });

 it("rejeita valores multilinha e não os encaminha",async()=>{
  const catalog=fakeCatalog();
  const remote=fakeOwnerInventory([]);
  await expect(storeOwnerCredential({catalog,externalProfileAdmin:{ownerInventory:remote.ownerInventory},principal,input:sampleInput,secret:"line-one\nline-two"}))
   .rejects.toMatchObject({status:400,code:"CREDENTIAL_SECRET_INVALID"});
  expect(remote.ownerInventory).not.toHaveBeenCalled();
 });
});
