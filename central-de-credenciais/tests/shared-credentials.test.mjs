// @vitest-environment happy-dom
import {describe,it,expect,vi,afterEach} from "vitest";
import {sharedRequest,sharedReceipt} from "../server/shared-credentials.mjs";
import {createSharedCatalog} from "../src/shared-catalog.ts";
import {createSharedCredentialReader} from "../clients/shared-credential.mjs";

const principal="a".repeat(32), name="github-repo-read";
const row={name,label:"GitHub · Repositórios · Leitura",provider:"github",scope:["contents:read"],version:2,apps:[{app:"app-alpha",active:true}]};
const token="synthetic-value-never-in-dom";
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const json=x=>new Response(JSON.stringify(x),{status:200,headers:{"content-type":"application/json"}});
afterEach(()=>{document.body.replaceChildren();vi.unstubAllGlobals();});

describe("shared catalog",()=>{
 it("não permite que JSON de navegador injete o dono ou altere campos desconhecidos",()=>{
  expect(sharedRequest({operation:"shared_list",principal},principal)).toBe(null);
  expect(sharedRequest({operation:"shared_grant",name,app:"app-alpha",fingerprint:"c".repeat(64),scope:["*"]},principal)).toBe(null);
  expect(sharedRequest({operation:"shared_rotate",name,expected:-1,value:token},principal)).toBe(null);
  expect(sharedRequest({operation:"shared_rotate",name,expected:2,value:token},principal)).toEqual({operation:"shared_rotate",principal,name,expected:2,value:token});
 });
 it("retorna apenas metadados e amarra recibos à versão e ao registro",()=>{
  expect(sharedReceipt({operation:"shared_list"},{writable:true,credentials:[{...row,value:token,apps:[{...row.apps[0],fingerprint:"d".repeat(64)}]}]})).toEqual({writable:true,credentials:[row]});
  const source_id="b".repeat(32);
  expect(sharedReceipt({operation:"shared_list"},{source_mapping:true,writable:true,credentials:[{...row,source_id,value:token,apps:[{...row.apps[0],fingerprint:"d".repeat(64)}]}]})).toEqual({source_mapping:true,writable:true,credentials:[{...row,source_id}]});
  expect(()=>sharedReceipt({operation:"shared_list"},{writable:true,credentials:[{...row,source_id:"invalid"}]})).toThrow();
  const cmd={operation:"shared_rotate",name,expected:2};
  expect(()=>sharedReceipt(cmd,{name,version:2})).toThrow();
  expect(()=>sharedReceipt(cmd,{name:"another",version:3})).toThrow();
  expect(sharedReceipt(cmd,{name,version:3,value:token})).toEqual({version:3});
 });
 it("percorre a troca no painel sem exibir valor recebido nem repetir gravação",async()=>{
  const calls=[];
  vi.stubGlobal("fetch",vi.fn(async(_,init)=>{const p=JSON.parse(init.body);calls.push(p);return json(p.operation==="shared_list"?{writable:true,credentials:[row]}:{version:3});}));
  const panel=createSharedCatalog();document.body.append(panel);
  panel.open=true;panel.dispatchEvent(new Event("toggle"));await tick();await tick();
  expect(panel.textContent).toContain("app-alpha");
  expect(panel.textContent).not.toContain(token);
  const rotate=[...panel.querySelectorAll("button")].find(n=>n.textContent==="Trocar valor");
  rotate.click();
  const dialog=panel.querySelector("dialog");
  dialog.querySelector("input[type=password]").value=token;
  dialog.querySelector("form").dispatchEvent(new Event("submit",{cancelable:true}));
  await tick();await tick();
  expect(calls.filter(x=>x.operation==="shared_rotate")).toEqual([{operation:"shared_rotate",name,expected:2,value:token}]);
  expect(calls.at(-1)).toEqual({operation:"shared_list"});
  expect(panel.textContent).not.toContain(token);
 });
 it("cliente consumidor não aceita transporte sem TLS ou origem com credenciais",()=>{
  const config={app:"app-alpha",ca:"fixture",cert:"fixture",key:"fixture",serverFingerprint:"b".repeat(64)};
  expect(()=>createSharedCredentialReader({...config,origin:"http://localhost"})).toThrow("SHARED_CLIENT_CONFIG");
  expect(()=>createSharedCredentialReader({...config,origin:"https://user@localhost"})).toThrow("SHARED_CLIENT_CONFIG");
  const client=createSharedCredentialReader({...config,origin:"https://localhost"});
  expect(()=>client.read("../escrita")).toThrow("SHARED_CREDENTIAL_NAME");
 });
});
