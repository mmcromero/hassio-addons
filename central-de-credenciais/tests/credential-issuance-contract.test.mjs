import {describe,it,expect,afterEach} from "vitest";
import {mkdtemp,rm,readFile} from "node:fs/promises";
import {createHash} from "node:crypto";
import path from "node:path";import {tmpdir} from "node:os";
import {createCredentialCatalog} from "../server/credential-catalog.mjs";
import {createMetadataDispatch} from "../server/metadata-tools.mjs";
const roots=[];afterEach(async()=>{await Promise.all(roots.splice(0).map(p=>rm(p,{recursive:true,force:true})))});
async function fixture(){const root=await mkdtemp(path.join(tmpdir(),"central-issuance-"));roots.push(root);const file=path.join(root,"catalog.json"),catalog=createCredentialCatalog({filePath:file});const dispatch=createMetadataDispatch({prepare:a=>catalog.prepare(a),status:id=>catalog.requestStatus(id)});return {root,file,catalog,dispatch};}
const digest=value=>createHash("sha256").update(JSON.stringify(value)).digest("hex");
const meta={name:"API synthetic",type:"api_key",provider:"GitHub",service:"Service",scope:"read"};
const call=(d,name,args)=>d({jsonrpc:"2.0",id:1,method:"tools/call",params:{name,arguments:args}});
const receipt=r=>JSON.parse(r.result.content[0].text);
const fineGrainedUrl="https://github.com/settings/personal-access-tokens/new?name=API%20synthetic&expires_in=90&contents=read";

describe("contrato MCP — campos opcionais de emissão",()=>{
 it("aceita issuanceUrl/issuanceSteps válidos, persiste e mantém idempotência",async()=>{
  const {catalog,dispatch}=await fixture();
  const first=receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:fineGrainedUrl,issuanceSteps:["Abrir o link oficial.","Copiar o valor."]}));
  expect(first.state).toBe("awaiting_owner");
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:fineGrainedUrl,issuanceSteps:["Abrir o link oficial.","Copiar o valor."]})).id).toBe(first.id);
  expect(receipt(await call(dispatch,"credential_request_status",{id:first.id}))).toEqual({id:first.id,state:"awaiting_owner"});
  const listed=await catalog.list();
  expect(listed.total).toBe(1);
  expect(listed.items[0].issuanceUrl).toBe(fineGrainedUrl);
  expect(listed.items[0].issuanceSteps).toEqual(["Abrir o link oficial.","Copiar o valor."]);
 });
 it("chamada antiga sem os novos campos continua válida e idempotente",async()=>{
  const {catalog,dispatch}=await fixture();
  const first=receipt(await call(dispatch,"credential_prepare",meta));
  expect(first.state).toBe("awaiting_owner");
  expect(receipt(await call(dispatch,"credential_prepare",meta)).id).toBe(first.id);
  expect((await catalog.list()).items[0]).not.toHaveProperty("issuanceUrl");
 });
 it("rejeita URL de emissão inválida sem persistir",async()=>{
  const {catalog,dispatch}=await fixture();
  for(const bad of ["javascript:alert(1)","http://github.com/settings/tokens/new","https://evil.example.com/settings/tokens/new","https://github.com/settings/tokens/new?token=abc"])
   expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:bad})).error).toBe("INVALID_ISSUANCE_URL");
  // URL oficial do GitHub com provedor divergente também é rejeitada.
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,provider:"Exemplo",issuanceUrl:fineGrainedUrl})).error).toBe("INVALID_ISSUANCE_URL");
  expect((await catalog.list()).total).toBe(0);
 });
 it("rejeita segredo em passos de emissão e URL com valor secreto",async()=>{
  const {catalog,dispatch}=await fixture();
  const fake="github_pat_"+"x".repeat(25);
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceSteps:["Cole "+fake]})).error).toBe("SECRET_LIKE_CONTENT");
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:"https://github.com/settings/tokens/new?description="+fake})).error).toBe("INVALID_ISSUANCE_URL");
  expect((await catalog.list()).total).toBe(0);
 });
 it("rejeita URL de emissão com segredo sintético percent-encoded sem persistir",async()=>{
  const {catalog,dispatch}=await fixture();
  const encoded="github%5Fpat%5F"+"x".repeat(25);
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:"https://github.com/settings/personal-access-tokens/new?description="+encoded})).error).toBe("INVALID_ISSUANCE_URL");
  expect((await catalog.list()).total).toBe(0);
 });
 it("pedido divergente somente no link de emissão entra em conflito",async()=>{
  const {dispatch}=await fixture();
  const first=receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:fineGrainedUrl}));
  expect(first.state).toBe("awaiting_owner");
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceUrl:"https://github.com/settings/tokens/new"})).error).toBe("CREDENTIAL_REQUEST_CONFLICT");
 });
 it("rejeita passos de emissão fora do formato",async()=>{
  const {catalog,dispatch}=await fixture();
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceSteps:"não-é-array"})).error).toBe("INVALID_CREDENTIAL");
  expect(receipt(await call(dispatch,"credential_prepare",{...meta,issuanceSteps:Array.from({length:11},(_,i)=>"Passo "+i)})).error).toBe("INVALID_CREDENTIAL");
  expect((await catalog.list()).total).toBe(0);
 });
});

describe("catálogo — omit-when-empty e importação",()=>{
 const sample={name:"Token sintético",type:"api_token",provider:"Exemplo",service:"API",purpose:"Teste",account:"conta-sintética",scope:"leitura",environment:"teste",configLocation:"fixture",status:"active",responsible:"Proprietário",notes:"Dados sintéticos; nenhum segredo."};
 it("omite campos de emissão vazios do registro normalizado",async()=>{
  const {catalog,file}=await fixture();
  const created=await catalog.save({...sample,issuanceUrl:"",issuanceSteps:[]});
  expect(created.item).not.toHaveProperty("issuanceUrl");
  expect(created.item).not.toHaveProperty("issuanceSteps");
  const raw=await readFile(file,"utf8");
  expect(raw).not.toContain("issuanceUrl");
  expect(raw).not.toContain("issuanceSteps");
  expect((await catalog.list()).items[0]).not.toHaveProperty("issuanceUrl");
 });
 it("snapshot antigo sem os novos campos importa com digest idêntico",async()=>{
  const {root}=await fixture();
  const source=path.join(root,"source.json"),target=path.join(root,"target.json");
  const original=createCredentialCatalog({filePath:source});
  await original.save(sample);
  const beforeRaw=await readFile(source,"utf8");
  expect(beforeRaw).not.toContain("issuanceUrl");
  const before=JSON.parse(beforeRaw);
  const migrated=createCredentialCatalog({filePath:target});
  const receiptImport=await migrated.importFrom(source);
  expect(receiptImport).toMatchObject({alreadyImported:false,itemCount:1,auditCount:1,integrity:"valid"});
  expect(digest(JSON.parse(await readFile(target,"utf8")))).toBe(digest(before));
  expect((await migrated.list()).items).toEqual((await original.list()).items);
  expect(await migrated.importFrom(source)).toMatchObject({alreadyImported:true,itemCount:1});
 });
 it("snapshot novo com os campos de emissão importa e preserva os campos",async()=>{
  const {root}=await fixture();
  const source=path.join(root,"source.json"),target=path.join(root,"target.json");
  const original=createCredentialCatalog({filePath:source});
  await original.save({...sample,provider:"GitHub",issuanceUrl:fineGrainedUrl,issuanceSteps:["Abrir o link oficial."]});
  const migrated=createCredentialCatalog({filePath:target});
  const receiptImport=await migrated.importFrom(source);
  expect(receiptImport).toMatchObject({alreadyImported:false,itemCount:1,auditCount:1,integrity:"valid"});
  const item=(await migrated.list()).items[0];
  expect(item.issuanceUrl).toBe(fineGrainedUrl);
  expect(item.issuanceSteps).toEqual(["Abrir o link oficial."]);
 });
 it("adicionar orientação a registro existente preserva ID e cadeia de auditoria",async()=>{
  const {catalog}=await fixture();
  const created=await catalog.save({...sample,provider:"GitHub"});
  const updated=await catalog.save({...created.item,issuanceUrl:fineGrainedUrl,issuanceSteps:["Abrir o link oficial."]});
  expect(updated.item.id).toBe(created.item.id);
  expect(updated.action).toBe("updated");
  const listed=await catalog.list();
  expect(listed.total).toBe(1);
  expect(listed.audit).toHaveLength(2);
  expect(listed.integrity).toBe("valid");
 });
});
