import {describe,it,expect,afterEach} from "vitest";
import {mkdtemp,rm,readFile} from "node:fs/promises";
import path from "node:path";import {tmpdir} from "node:os";
import {createCredentialCatalog} from "../server/credential-catalog.mjs";
import {createMetadataDispatch,metadataTools} from "../server/metadata-tools.mjs";
import {initializeAssistedRequests} from "../server/assisted-initial.mjs";
const roots=[];afterEach(async()=>{await Promise.all(roots.splice(0).map(p=>rm(p,{recursive:true,force:true})))});
async function fixture(){const root=await mkdtemp(path.join(tmpdir(),"central-meta-"));roots.push(root);const file=path.join(root,"catalog.json"),catalog=createCredentialCatalog({filePath:file});const dispatch=createMetadataDispatch({prepare:a=>catalog.prepare(a),status:id=>catalog.requestStatus(id),edit:(id,p)=>catalog.changeRequest(id,p),remove:id=>catalog.removeEmpty(id,"mcp-metadata")});return {root,file,catalog,dispatch};}
const meta={name:"API synthetic",type:"api_key",provider:"Fixture",service:"Service",scope:"read"};
const call=(d,name,args)=>d({jsonrpc:"2.0",id:1,method:"tools/call",params:{name,arguments:args}});
const receipt=r=>JSON.parse(r.result.content[0].text);
describe("MCP metadados exclusivo",()=>{
 it("persiste uma solicitação, idempotência e auditoria sem OpenBao",async()=>{const {catalog,dispatch,file}=await fixture();const r=receipt(await call(dispatch,"credential_prepare",meta));expect(r.state).toBe("awaiting_owner");expect(receipt(await call(dispatch,"credential_prepare",meta)).id).toBe(r.id);expect(receipt(await call(dispatch,"credential_request_status",{id:r.id}))).toEqual({id:r.id,state:"awaiting_owner"});expect((await catalog.list()).total).toBe(1);expect(await readFile(file,"utf8")).toContain("mcp-metadata");expect(receipt(await call(dispatch,"credential_prepare",{...meta,scope:"write"})).error).toBe("CREDENTIAL_REQUEST_CONFLICT");});
 it("recusa campos de segredo, vault, alteração, e padrões secretos sem ecoar entrada",async()=>{const {catalog,dispatch}=await fixture();for(const extra of [{secret:"fixture"},{vaultItemId:"fixture"},{id:"fixture"},{status:"active"}])expect((await call(dispatch,"credential_prepare",{...meta,...extra})).error.code).toBe(-32602);const fake="github_pat_"+"x".repeat(25);const r=await call(dispatch,"credential_prepare",{...meta,notes:fake});expect(receipt(r).error).toBe("SECRET_LIKE_CONTENT");expect(JSON.stringify(r)).not.toContain(fake);expect((await catalog.list()).total).toBe(0);expect((await call(dispatch,"credential_store",{...meta})).error.code).toBe(-32602);expect(metadataTools.map(t=>t.name)).toEqual(["credential_prepare","credential_request_status","credential_edit","credential_delete"]);});
 it("não permite editar nem consultar registro manual",async()=>{const {catalog,dispatch}=await fixture();const {item}=await catalog.save(meta);expect(receipt(await call(dispatch,"credential_prepare",meta)).error).toBe("CREDENTIAL_REQUEST_CONFLICT");expect(receipt(await call(dispatch,"credential_request_status",{id:item.id})).error).toBe("CREDENTIAL_REQUEST_NOT_FOUND");});
 it("migra os dois pedidos conhecidos uma vez e preserva os existentes",async()=>{const {catalog,root}=await fixture();const marker=path.join(root,"done");await initializeAssistedRequests(catalog,marker);await initializeAssistedRequests(catalog,marker);const items=(await catalog.list()).items;expect(items.map(x=>x.configLocation).sort()).toEqual(["github_projects_token","github_read_token"]);expect(items.every(x=>x.vaultState==="not_stored"&&x.expiresAt==="")).toBe(true);});
});

it("edita e exclui solicitações vazias sem perder auditoria",async()=>{
 const {catalog,dispatch,file}=await fixture();
 const a=receipt(await call(dispatch,"credential_prepare",{...meta,name:"Cliente A",configLocation:"https://example.test/mcp"}));
 const b=receipt(await call(dispatch,"credential_prepare",{...meta,name:"Cliente B",configLocation:"https://example.test/mcp"}));
 expect(a.id).not.toBe(b.id);
 const edited=receipt(await call(dispatch,"credential_edit",{id:a.id,patch:{name:"Serviço compartilhado",consumers:["A","B"]}}));
 expect(edited.state).toBe("awaiting_owner");
 expect(receipt(await call(dispatch,"credential_delete",{id:b.id})).state).toBe("deleted");
 const listed=await catalog.list();
 expect(listed.total).toBe(1);expect(listed.items[0].consumers).toEqual(["A","B"]);
 expect(JSON.parse(await readFile(file,"utf8")).audit.at(-1).action).toBe("deleted");
 const {item}=await catalog.save({...meta,name:"Manual"});
 expect(receipt(await call(dispatch,"credential_delete",{id:item.id})).error).toBe("CREDENTIAL_REQUEST_NOT_FOUND");
 await catalog.removeEmpty(item.id);
 expect((await catalog.list()).total).toBe(1);
});

it("protege registros vinculados ao cofre e campos secretos",async()=>{
 const {catalog,dispatch}=await fixture();
 const a=receipt(await call(dispatch,"credential_prepare",meta));
 expect((await call(dispatch,"credential_edit",{id:a.id,patch:{secret:"fixture"}})).error.code).toBe(-32602);
 const item=(await catalog.list()).items[0];
 await catalog.save({...item,vaultItemId:"a".repeat(32),vaultState:"pending"});
 expect(receipt(await call(dispatch,"credential_delete",{id:a.id})).error).toBe("CREDENTIAL_HAS_SECRET");
 expect(receipt(await call(dispatch,"credential_edit",{id:a.id,patch:{name:"Novo"}})).error).toBe("CREDENTIAL_HAS_SECRET");
 await expect(catalog.removeEmpty(a.id)).rejects.toMatchObject({code:"CREDENTIAL_HAS_SECRET"});
 expect((await catalog.list()).total).toBe(1);
});
