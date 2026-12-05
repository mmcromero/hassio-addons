import {afterEach,describe,it,expect} from "vitest";
import {mkdtemp,readFile,rm,writeFile,symlink} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {createCredentialCatalog} from "../server/credential-catalog.mjs";
let directory;
afterEach(async()=>{if(directory)await rm(directory,{recursive:true,force:true});directory=null;});
const sample={name:"Token sintético",type:"api_token",credentialFormat:"Bearer token",provider:"Exemplo",service:"API",purpose:"Teste de importação",account:"conta-sintética",scope:"leitura",projectIds:["central-de-credenciais"],consumers:["teste automatizado"],environment:"teste",configLocation:"fixture",vaultItemName:"",vaultItemId:"",expiresAt:"",status:"active",responsible:"Proprietário",rotationMethod:"manual",revokeUrl:"",notes:"Dados sintéticos; nenhum segredo."};
async function setup(){directory=await mkdtemp(path.join(tmpdir(),"central-catalog-import-"));return {source:path.join(directory,"source.json"),target:path.join(directory,"target.json")};}
describe("migração do catálogo",()=>{
 it("preserva IDs, metadados e cadeia de auditoria; repetição idempotente",async()=>{
  const {source,target}=await setup();const original=createCredentialCatalog({filePath:source});const created=await original.save(sample);const before=await original.list();
  const migrated=createCredentialCatalog({filePath:target});const receipt=await migrated.importFrom(source);const after=await migrated.list();
  expect(receipt).toMatchObject({alreadyImported:false,itemCount:1,auditCount:1,integrity:"valid"});
  expect(after.items).toEqual(before.items);expect(after.audit).toEqual(before.audit);expect(after.items[0].id).toBe(created.item.id);
  expect(await migrated.importFrom(source)).toMatchObject({alreadyImported:true,itemCount:1,auditCount:1});
 });
 it("não sobrescreve catálogo de destino que já contém outros dados",async()=>{
  const {source,target}=await setup();await createCredentialCatalog({filePath:source}).save(sample);await createCredentialCatalog({filePath:target}).save({...sample,name:"Destino independente"});
  await expect(createCredentialCatalog({filePath:target}).importFrom(source)).rejects.toMatchObject({code:"CREDENTIAL_IMPORT_DESTINATION_NOT_EMPTY",status:409});
 });
 it("rejeita origem com auditoria adulterada",async()=>{
  const {source,target}=await setup();await createCredentialCatalog({filePath:source}).save(sample);
  const state=JSON.parse(await readFile(source,"utf8"));state.items[0].name="Alterado sem atualizar auditoria";await writeFile(source,JSON.stringify(state),{mode:0o600});
  await expect(createCredentialCatalog({filePath:target}).importFrom(source)).rejects.toMatchObject({code:"CREDENTIAL_AUDIT_INTEGRITY_FAILED"});
 });
 it("rejeita origem simbólica",async()=>{
  const {source,target}=await setup();await createCredentialCatalog({filePath:source}).save(sample);const link=path.join(directory,"link.json");await symlink(source,link);
  await expect(createCredentialCatalog({filePath:target}).importFrom(link)).rejects.toThrow();
 });
});
