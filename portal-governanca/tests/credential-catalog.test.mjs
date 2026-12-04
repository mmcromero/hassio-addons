import {afterEach,beforeEach,describe,expect,it} from "vitest";
import {mkdtemp,readFile,rm,stat,writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {createCredentialCatalog} from "../server/credential-catalog.mjs";

let directory;
let filePath;
let catalog;
beforeEach(async()=>{
 directory=await mkdtemp(path.join(tmpdir(),"portal-credentials-"));
 filePath=path.join(directory,"catalog.json");
 catalog=createCredentialCatalog({filePath,now:()=> "2026-11-29T12:00:00.000Z"});
});
afterEach(async()=>{await rm(directory,{recursive:true,force:true});});

const sample=overrides=>({
 name:"Token de integração",
 type:"api_token",
 provider:"Evolution API",
 service:"Central WhatsApp",
 purpose:"Integração do atendimento",
 account:"umdoislab",
 scope:"Envio e recebimento autorizados",
 projectIds:["portal-governanca","umdoislab"],
 consumers:["n8n / workflow Roteador Evolution","Home Assistant / Central WhatsApp"],
 environment:"produção",
 configLocation:"credential: EVOLUTION_API_TOKEN",
 vaultItemName:"Evolution API — Umdoislab",
 vaultItemId:"7a9c5c42-2d5e-4f8e-a5c1-9b4e0e5a1c21",
 expiresAt:"2027-01-31",
 status:"active",
 responsible:"Proprietário",
 rotationMethod:"Gerar token novo, atualizar consumidores e validar",
 revokeUrl:"https://example.com/account/tokens",
 notes:"Metadados de teste; valor secreto guardado no Vaultwarden.",
 ...overrides
});

describe("catálogo de credenciais",()=>{

 it("preserva a nomenclatura original e rastreia a versão no OpenBao sem guardar o segredo",async()=>{
  const created=await catalog.save(sample({credentialFormat:"Classic PAT",vaultItemId:"a".repeat(32),vaultState:"pending",vaultVersion:0}));
  expect(created.item.credentialFormat).toBe("Classic PAT");
  expect(created.item.vaultState).toBe("pending");
  const stored=await catalog.save({...created.item,vaultState:"stored",vaultVersion:1});
  expect(stored.action).toBe("vault:stored");
  expect(stored.item.vaultVersion).toBe(1);
  const listed=await catalog.list();
  expect(listed.items[0]).toMatchObject({credentialFormat:"Classic PAT",vaultState:"stored",vaultVersion:1});
  const raw=await readFile(filePath,"utf8");
  expect(raw).not.toMatch(/my-real-secret-value/);
 });

 it("aceita referência OpenBao determinística sem confundi-la com o valor do segredo",async()=>{
  const reference="a".repeat(32);
  const result=await catalog.save(sample({vaultItemId:reference}));
  expect(result.item.vaultItemId).toBe(reference);
  await expect(catalog.save(sample({vaultItemId:"g".repeat(32)}))).rejects.toThrow();
 });

 it("persiste somente metadados, com arquivo restrito e auditoria encadeada",async()=>{
  const result=await catalog.save(sample());
  expect(result.action).toBe("created");
  expect(result.item.name).toBe("Token de integração");
  expect(result.item.id).toMatch(/^[0-9a-f-]{36}$/);
  expect(result.item).not.toHaveProperty("secret");
  expect(result.item).not.toHaveProperty("password");
  const listed=await catalog.list();
  expect(listed).toMatchObject({total:1,integrity:"valid"});
  expect(listed.audit).toHaveLength(1);
  const permissions=(await stat(filePath)).mode&0o777;
  expect(permissions).toBe(0o600);
  const raw=await readFile(filePath,"utf8");
  expect(raw).toContain("Token de integração");
  expect(raw).not.toMatch(/password|secretValue|privateKey/i);
 });

 it("atualiza metadados sem trocar o ID e registra a alteração",async()=>{
  const created=await catalog.save(sample());
  const updated=await catalog.save({...sample({purpose:"Finalidade atualizada"}),id:created.item.id});
  expect(updated.action).toBe("updated");
  expect(updated.item.id).toBe(created.item.id);
  expect(updated.item.createdAt).toBe(created.item.createdAt);
  expect(updated.item.purpose).toBe("Finalidade atualizada");
  expect((await catalog.list()).audit.map(event=>event.action)).toEqual(["updated","created"]);
 });

 it("filtra credenciais por projeto, tipo e texto",async()=>{
  await catalog.save(sample());
  await catalog.save(sample({name:"Senha do painel",type:"password",provider:"Outro provedor",projectIds:["artesao-digital"],consumers:["Portal Artesão"]}));
  expect((await catalog.list({projectId:"portal-governanca"})).total).toBe(1);
  expect((await catalog.list({type:"password"})).items[0].name).toBe("Senha do painel");
  expect((await catalog.list({q:"Roteador Evolution"})).total).toBe(1);
 });

 it("rejeita campos de segredo, tokens reconhecíveis e URLs com query string",async()=>{
  await expect(catalog.save({...sample(),password:"nao-persistir"})).rejects.toMatchObject({code:"INVALID_CREDENTIAL"});
  await expect(catalog.save(sample({notes:"ghp_abcdefghijklmnopqrstuvwxyz1234567890"}))).rejects.toMatchObject({code:"SECRET_LIKE_CONTENT"});
  await expect(catalog.save(sample({revokeUrl:"https://example.com/revoke?token=abc123"}))).rejects.toThrow();
 });

 it("permite marcar situação sem executar revogação externa",async()=>{
  const created=await catalog.save(sample());
  const result=await catalog.setStatus(created.item.id,"revoked");
  expect(result.item.status).toBe("revoked");
  expect((await catalog.list()).audit[0].action).toBe("status:revoked");
 });

 it("bloqueia leitura após adulteração da cadeia de auditoria",async()=>{
  await catalog.save(sample());
  const state=JSON.parse(await readFile(filePath,"utf8"));
  state.audit[0].action="altered";
  await writeFile(filePath,JSON.stringify(state));
  await expect(catalog.list()).rejects.toMatchObject({code:"CREDENTIAL_AUDIT_INTEGRITY_FAILED"});
 });

 it("detecta alteração dos metadados mesmo quando o histórico não foi alterado",async()=>{
  await catalog.save(sample());
  const state=JSON.parse(await readFile(filePath,"utf8"));
  state.items[0].name="Registro adulterado";
  await writeFile(filePath,JSON.stringify(state));
  await expect(catalog.list()).rejects.toMatchObject({code:"CREDENTIAL_AUDIT_INTEGRITY_FAILED"});
 });

 it("restringe o histórico ao conjunto de credenciais visível no filtro de projeto",async()=>{
  await catalog.save(sample());
  await catalog.save(sample({name:"Senha de outro projeto",projectIds:["artesao-digital"]}));
  const result=await catalog.list({projectId:"portal-governanca"});
  expect(result.items).toHaveLength(1);
  expect(result.audit).toHaveLength(1);
 });

 it("rejeita arrays malformados e valores longos com aparência de segredo",async()=>{
  await expect(catalog.save(sample({projectIds:"portal-governanca"}))).rejects.toThrow();
  await expect(catalog.save(sample({notes:"a".repeat(40)}))).rejects.toMatchObject({code:"SECRET_LIKE_CONTENT"});
 });

 it("serializa gravações concorrentes sem perder registros",async()=>{
  await Promise.all([
   catalog.save(sample({name:"Credencial A"})),
   catalog.save(sample({name:"Credencial B"}))
  ]);
  expect((await catalog.list()).total).toBe(2);
 });
});
