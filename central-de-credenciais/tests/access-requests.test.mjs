// @vitest-environment happy-dom
import {afterEach,beforeEach,expect,it,vi} from "vitest";
import {mkdtemp,readFile,rm} from "node:fs/promises";
import path from "node:path";
import {tmpdir} from "node:os";
import {createCredentialCatalog} from "../server/credential-catalog.mjs";
import {createAccessRequests,loadVaultFingerprints} from "../server/access-requests.mjs";
import {storeOwnerCredential} from "../server/credential-inventory.mjs";
import {createCredentialDelivery} from "../server/credential-delivery.mjs";
import {createMetadataDispatch} from "../server/metadata-tools.mjs";
import {createAccessRequestsPanel} from "../src/access-requests.ts";

const owner="a".repeat(32),pin="c".repeat(64),app="forja-fixture",secret="synthetic-"+"value";
const meta={name:"Teste",type:"other",provider:"Fixture",purpose:"Provar"};
const access={action:"use",credential:"teste-valor",consumer:app,purposes:["teste:usar"],agents:["Claude","Dot"]};
let root,vault,catalog,delivery,requests,dispatch,reports;

// Reproduz as regras do cofre que importam aqui: vínculo só da mesma origem, versão esperada e recusa por 409.
function createVault(){
 const profiles=new Map(),shared=new Map(),calls=[];
 return {profiles,shared,calls,failNext:null,
  async ownerInventory(input){
   if(input.operation==="inventory_register"){
    const id=Buffer.from(input.contract.credential).toString("hex").slice(-32);
    if(!profiles.has(id))profiles.set(id,{state:"empty",value:null});
    return {status:200,data:{id,state:"prepared"}};
   }
   if(input.operation==="inventory_store"){profiles.set(input.profile,{state:"stored",value:input.value});return {status:200,data:{id:input.profile,state:"stored",version:1}};}
   return {status:200,data:{write_enabled:true,credentials:[...profiles].map(([id,row])=>({id,state:row.state}))}};
  },
  async sharedCredentials(input){
   calls.push(input.operation);
   if(this.failNext===input.operation){this.failNext=null;return {status:409};}
   const row=shared.get(input.name);
   if(input.principal!==owner)return {status:409};
   if(input.operation==="shared_list")return {status:200,data:{writable:true,source_mapping:true,credentials:[...shared.values()].map(({source,...rest})=>({...rest,source_id:source,
    apps:rest.apps.map(({app,active})=>({app,active}))}))}};
   if(input.operation==="shared_link"){
    if([...shared.values()].some(other=>other.source===input.source_id&&other.name!==input.name)||
       row&&(row.source!==input.source_id||row.scope.join()!==input.scope.join()))return {status:409};
    if(!row)shared.set(input.name,{name:input.name,label:"Teste",provider:"fixture",scope:input.scope,version:1,apps:[],source:input.source_id});
    return {status:200,data:{name:input.name,state:"prepared"}};
   }
   if(!row)return {status:409};
   if(input.operation==="shared_grant"){row.apps=[...row.apps.filter(x=>x.app!==input.app),{app:input.app,active:true,fingerprint:input.fingerprint}];return {status:200,data:{name:row.name,app:input.app,active:true}};}
   if(input.operation==="shared_revoke"){row.apps.find(x=>x.app===input.app).active=false;return {status:200,data:{name:row.name,app:input.app,active:false}};}
   if(input.operation==="shared_rotate"&&input.expected===row.version){row.version++;profiles.get(row.source).value=input.value;return {status:200,data:{name:row.name,version:row.version}};}
   return {status:409};
  }};
}
const call=async(name,args)=>{const reply=await dispatch({jsonrpc:"2.0",id:1,method:"tools/call",params:{name,arguments:args}});return reply.error||JSON.parse(reply.result.content[0].text);};
const approve=(request,value)=>requests.manage(owner,{operation:"approve",id:request.id,digest:request.digest,...(value?{secret:value}:{})});
const active=async()=>(await delivery.manage(owner,{operation:"list"},true)).permissions.filter(x=>x.active&&x.available).map(x=>x.actor);

beforeEach(async()=>{
 root=await mkdtemp(path.join(tmpdir(),"access-requests-"));
 vault=createVault();reports=[];
 catalog=createCredentialCatalog({filePath:path.join(root,"catalog.json")});
 delivery=await createCredentialDelivery({journal:path.join(root,"delivery.sqlite"),identity:{},admin:()=>vault,
  targets:new Map([[app,{origin:new URL("https://127.0.0.1"),binding:"binding"}]])});
 requests=await createAccessRequests({journal:path.join(root,"requests.sqlite"),catalog,delivery,admin:()=>vault,
  fingerprints:new Map([[app,pin]]),report:x=>reports.push(x),
  store:x=>storeOwnerCredential({catalog,externalProfileAdmin:vault,...x})});
 dispatch=createMetadataDispatch({prepare:x=>catalog.prepare(x),status:async id=>requests.status(id)??catalog.requestStatus(id),
  edit:(id,p)=>catalog.changeRequest(id,p),remove:async id=>await requests.cancel(id)??catalog.removeEmpty(id,"mcp-metadata"),access:requests});
});
afterEach(async()=>{requests.close();delivery.close();await rm(root,{recursive:true,force:true});document.body.replaceChildren();vi.unstubAllGlobals();});

it("um pedido do agente vira um clique do proprietário: valor, vínculo, aplicativo e agentes",async()=>{
 const receipt=await call("credential_prepare",{...meta,access});
 expect(receipt).toEqual({id:expect.any(String),state:"awaiting_owner"});
 expect(await call("credential_prepare",{...meta,access})).toEqual({id:receipt.id,state:"existing"});
 expect(await call("credential_prepare",{...meta,access:{...access,agents:["Outro"]}})).toEqual({error:"CREDENTIAL_REQUEST_CONFLICT"});
 // Preparar não libera nada.
 expect(await active()).toEqual([]);expect(vault.shared.size).toBe(0);
 const [request]=await requests.list();
 expect(request).toMatchObject({id:receipt.id,needsValue:true,agents:["Claude","Dot"],item:{name:"Teste"}});
 await expect(approve(request)).rejects.toMatchObject({code:"CREDENTIAL_SECRET_REQUIRED"});
 await expect(requests.manage("b".repeat(32),{operation:"approve",id:request.id,digest:request.digest,secret})).rejects.toThrow();
 expect(await approve(request,secret)).toEqual({id:receipt.id,state:"approved"});
 expect([...vault.profiles.values()]).toEqual([{state:"stored",value:secret}]);
 expect(vault.shared.get("teste-valor")).toMatchObject({scope:["teste:usar"],apps:[{app,active:true,fingerprint:pin}]});
 expect((await active()).sort()).toEqual(["Claude","Dot"]);
 expect(await call("credential_request_status",{id:receipt.id})).toEqual({id:receipt.id,state:"stored"});
 expect(await requests.list()).toEqual([]);
 await expect(approve(request,secret)).rejects.toMatchObject({code:"ACCESS_REQUEST_DECIDED"});
 for(const file of ["requests.sqlite","delivery.sqlite","catalog.json"])expect((await readFile(path.join(root,file))).includes(secret)).toBe(false);
 expect(JSON.stringify(reports)).not.toContain(secret);
});

it("retoma depois de uma falha do cofre no meio, sem pedir o valor de novo",async()=>{
 await call("credential_prepare",{...meta,access});
 vault.failNext="shared_grant";
 await expect(approve((await requests.list())[0],secret)).rejects.toMatchObject({code:"SHARED_NOT_CONFIRMED"});
 expect(await active()).toEqual([]);
 const [again]=await requests.list();
 expect(again.needsValue).toBe(false);
 await approve(again);
 expect(await active()).toHaveLength(2);
});

it("troca o valor e retira o acesso por pedido, e o proprietário sempre decide",async()=>{
 await call("credential_prepare",{...meta,access});await approve((await requests.list())[0],secret);
 const rotate=await call("credential_prepare",{access:{action:"rotate",credential:"teste-valor"}});
 expect(rotate.state).toBe("awaiting_owner");
 await approve((await requests.list())[0],"another-"+"value");
 expect(vault.shared.get("teste-valor").version).toBe(2);
 await call("credential_prepare",{access:{action:"revoke",credential:"teste-valor",consumer:app,agents:["Dot"]}});
 expect(await active()).toHaveLength(2);
 await approve((await requests.list())[0]);
 expect(await active()).toEqual(["Claude"]);
 expect(vault.shared.get("teste-valor").apps[0].active).toBe(true);
 await call("credential_prepare",{access:{action:"revoke",credential:"teste-valor",consumer:app}});
 await approve((await requests.list())[0]);
 expect(await active()).toEqual([]);
 expect(vault.shared.get("teste-valor").apps[0].active).toBe(false);
});

it("libera outro agente em credencial existente sem pedir valor nem ampliar finalidade",async()=>{
 const first=await call("credential_prepare",{...meta,access:{...access,agents:["Claude"]}});
 await approve((await requests.list())[0],secret);
 await call("credential_prepare",{access:{...access,agents:["Muse"]}});
 const [request]=await requests.list();
 expect(request).toMatchObject({needsValue:false,item:null});
 await approve(request);
 expect((await active()).sort()).toEqual(["Claude","Muse"]);
 await call("credential_prepare",{access:{...access,credentialId:first.id,agents:["Dot"]}});
 await approve((await requests.list())[0]);
 expect(await active()).toHaveLength(3);
 await call("credential_prepare",{access:{...access,purposes:["teste:apagar"]}});
 await expect(approve((await requests.list())[0])).rejects.toMatchObject({code:"ACCESS_SCOPE_CONFLICT"});
 // Uma credencial nova não pode tomar o identificador de outra; o valor nem chega ao cofre.
 await call("credential_prepare",{...meta,name:"Outra",access});
 const other=(await requests.list()).find(x=>x.item?.name==="Outra");
 await expect(approve(other,secret)).rejects.toMatchObject({code:"ACCESS_NAME_CONFLICT"});
 expect(vault.profiles.size).toBe(1);
});

it("recusa pedido malformado, aplicativo desconhecido e campos que o agente não pode escolher",async()=>{
 for(const bad of [{...access,consumer:"desconhecido"},{...access,fingerprint:pin},{...access,agents:[]},{...access,agents:["a b"]},{...access,purposes:["x","x"]},
   {...access,action:"approve"},{action:"rotate",credential:"teste-valor",value:"x"},{...access,credentialId:"x"},null,"use"])
  expect(await call("credential_prepare",{access:bad})).toEqual({error:"INVALID_CREDENTIAL"});
 expect(await call("credential_prepare",{...meta,access:{action:"rotate",credential:"x"}})).toEqual({error:"INVALID_CREDENTIAL"});
 expect((await call("credential_prepare",{name:"só nome",access})).code).toBe(-32602);
 expect((await call("credential_prepare",{...meta,secret,access})).code).toBe(-32602);
 expect(await requests.list()).toEqual([]);expect((await catalog.list()).total).toBe(0);
});

it("o que é aprovado é o que foi mostrado; recusar e cancelar encerram sem deixar cadastro vazio",async()=>{
 const receipt=await call("credential_prepare",{...meta,access});
 const [seen]=await requests.list();
 await call("credential_edit",{id:receipt.id,patch:{purpose:"Outra coisa"}});
 await expect(approve(seen,secret)).rejects.toMatchObject({code:"ACCESS_REQUEST_CHANGED"});
 const [fresh]=await requests.list();
 expect(await requests.manage(owner,{operation:"deny",id:fresh.id,digest:fresh.digest})).toEqual({id:receipt.id,state:"denied"});
 expect(await call("credential_request_status",{id:receipt.id})).toEqual({id:receipt.id,state:"closed"});
 expect((await catalog.list()).total).toBe(0);
 const second=await call("credential_prepare",{...meta,access});
 expect(await call("credential_delete",{id:second.id})).toEqual({id:second.id,state:"deleted"});
 expect((await catalog.list()).total).toBe(0);expect(await requests.list()).toEqual([]);
 expect(vault.calls).toEqual([]);
});

it("sem certificado provisionado o aplicativo não aparece como liberável",async()=>{
 expect(await loadVaultFingerprints(root,[app])).toEqual(new Map());
});

const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
it("na tela, o botão mostra que está trabalhando, bloqueia o segundo clique e não guarda o valor",async()=>{
 await call("credential_prepare",{...meta,access});
 const list=await requests.list();
 const sent=[],messages=[];let release;
 vi.stubGlobal("fetch",vi.fn(async(_,init)=>{sent.push(JSON.parse(init.body));await new Promise(resolve=>{release=resolve;});
  return new Response(JSON.stringify({id:list[0].id,state:"approved"}),{status:200});}));
 const panel=createAccessRequestsPanel(async text=>{messages.push(text);panel.update([]);});
 document.body.append(panel.element);
 panel.update([]);expect(panel.element.hidden).toBe(true);
 panel.update(list);expect(panel.element.hidden).toBe(false);
 for(const text of ["Teste",app,"Claude, Dot","Provar · teste:usar"])expect(panel.element.textContent).toContain(text);
 const [submit,deny]=panel.element.querySelectorAll("button"),field=panel.element.querySelector("input");
 expect([submit.textContent,deny.textContent]).toEqual(["Salvar e liberar","Recusar"]);
 submit.click();await tick();
 expect(sent).toEqual([]);expect(panel.element.textContent).toContain("Digite o valor.");
 field.value=secret;expect(panel.editing()).toBe(true);
 panel.update(list);expect(field.isConnected).toBe(true);
 submit.click();submit.click();await tick();
 expect(sent).toHaveLength(1);
 expect(sent[0]).toEqual({operation:"approve",id:list[0].id,digest:list[0].digest,secret});
 expect([submit.textContent,submit.disabled,deny.disabled]).toEqual(["Liberando…",true,true]);
 release();await tick();await tick();
 expect(messages).toEqual(["Acesso liberado."]);expect(field.value).toBe("");
 expect(panel.element.hidden).toBe(true);expect(panel.editing()).toBe(false);
});
it("na tela, um erro continua visível e o botão volta",async()=>{
 await call("credential_prepare",{access:{action:"revoke",credential:"teste-valor",consumer:app}});
 const list=await requests.list();
 vi.stubGlobal("fetch",vi.fn(async()=>new Response(JSON.stringify({error:{code:"SHARED_NOT_CONFIRMED",message:"O cofre não confirmou."}}),{status:409})));
 const panel=createAccessRequestsPanel(async()=>panel.update([{...list[0],digest:"novo"}]));
 document.body.append(panel.element);panel.update(list);
 panel.element.querySelector("button").click();await tick();await tick();
 expect(panel.element.textContent).toContain("O cofre não confirmou.");
 expect([...panel.element.querySelectorAll("button")].map(x=>[x.textContent,x.disabled])).toEqual([["Retirar acesso",false],["Recusar",false]]);
});

it("proprietário autoriza acesso no cadastro já armazenado, sem segredo novo; MCP não expõe operação direta",async()=>{
 const first=await call("credential_prepare",{...meta,access:{...access,agents:["Claude"]}});
 await approve((await requests.list())[0],secret);
 const direct={operation:"direct_use",access:{...access,credentialId:first.id,agents:["Dot"]}};
 await expect(requests.manage("b".repeat(32),direct)).rejects.toThrow();
 expect(await active()).toEqual(["Claude"]);
 expect(await requests.manage(owner,direct)).toEqual({changed:true});
 expect((await active()).sort()).toEqual(["Claude","Dot"]);
 expect(vault.shared.get("teste-valor").version).toBe(1);
 expect(await requests.list()).toEqual([]);
 await expect(requests.manage(owner,{...direct,access:{...direct.access,credential:"alias-conflitante"}})).rejects.toMatchObject({code:"ACCESS_NAME_CONFLICT"});
 expect(vault.shared.size).toBe(1);
 expect(await call("direct_use",direct)).toMatchObject({code:-32602,message:"Tool not allowed"});
});


it("aprovação de vínculo existente com origem comprovada não tenta recriar vínculo e não altera o escopo",async()=>{
 const first=await call("credential_prepare",{...meta,access:{...access,agents:["Claude"]}});
 await approve((await requests.list())[0],secret);
 vault.failNext="shared_link";
 const receipt=await call("credential_prepare",{access:{...access,credentialId:first.id,agents:["Dot"]}});
 const [pending]=await requests.list();expect(pending.needsValue).toBe(false);
 const before=vault.calls.filter(x=>x==="shared_link").length;
 await approve(pending);
 expect(vault.calls.filter(x=>x==="shared_link").length).toBe(before);
 expect(await active()).toEqual(["Claude","Dot"]);
 expect(await call("credential_request_status",{id:receipt.id})).toMatchObject({state:"stored"});
 expect(vault.shared.get("teste-valor").scope).toEqual(["teste:usar"]);
});
