import {describe,it,expect} from "vitest";
import {readOwnerInventory,reconcileVaultState} from "../server/inventory-read.mjs";
const principal="b".repeat(32);
const row={id:"a".repeat(32),credential:"api-token-primary",label:"Token sintético",state:"stored"};
const admin=data=>({ownerInventory:async()=>data});
describe("leitura de inventário da Central",()=>{
 it("preserva stored quando novas gravações estão bloqueadas",async()=>{
  const r=await readOwnerInventory(admin({status:200,data:{write_enabled:false,credentials:[row]}}),principal);
  expect(r.status.state).toBe("blocked");expect(r.items[0].state).toBe("stored");
 });
 it("distingue erro HTTP de transporte sem publicar o corpo remoto",async()=>{
  const logs=[];const r=await readOwnerInventory(admin({status:503,remoteStatus:403,data:{secret:"synthetic-never-log"}}),principal,x=>logs.push(x));
  expect(r.status).toMatchObject({code:"OPENBAO_REMOTE_REJECTED",remoteStatus:403,write_enabled:false});
  expect(JSON.stringify(logs)).not.toContain("synthetic-never-log");
 });
 it("classifica falha TLS sem divulgar mensagem",async()=>{
  const r=await readOwnerInventory({ownerInventory:async()=>{throw Object.assign(Error("synthetic-never-log"),{code:"ERR_TLS_CERT_ALTNAME_INVALID"})}},principal);
  expect(r.status.code).toBe("OPENBAO_TLS");expect(JSON.stringify(r)).not.toContain("synthetic-never-log");
 });
 it("rejeita lista inválida e principal ausente",async()=>{
  expect((await readOwnerInventory(admin({status:200,data:{write_enabled:true,credentials:[{}]}}),principal)).status.code).toBe("OPENBAO_INVENTORY_RESPONSE_INVALID");
  expect((await readOwnerInventory(null,"")).status.code).toBe("OWNER_SESSION_INVALID");
 });
 it("não perde registros confirmados por causa de perfil indisponível sem nome",async()=>{
  const r=await readOwnerInventory(admin({status:200,data:{write_enabled:true,credentials:[row,{id:"c".repeat(32),credential:"",label:"Credencial em preparação",state:"unavailable"}]}}),principal);
  expect(r.items.map(i=>i.state)).toEqual(["stored","unavailable"]);
 });
 it("preserva stored quando a leitura remota fica indisponível e marca conflito explícito",()=>{
  expect(reconcileVaultState("stored","unavailable")).toBe("stored");
  expect(reconcileVaultState("stored","unconfirmed")).toBe("stored");
  expect(reconcileVaultState("stored","empty")).toBe("unconfirmed");
  expect(reconcileVaultState("pending","empty")).toBe("pending");
  expect(reconcileVaultState("pending","unavailable")).toBe("unconfirmed");
  expect(reconcileVaultState("stored",undefined)).toBe("stored");
 });
});
