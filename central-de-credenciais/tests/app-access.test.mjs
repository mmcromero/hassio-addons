// @vitest-environment happy-dom
import {beforeEach,describe,it,expect,vi} from "vitest";
import {consumerAccessRequest,consumerAccessReceipt} from "../server/consumer-access.mjs";
import {ownerPrincipal} from "../server/external-profile-admin.mjs";
import {createAppAccessPanel} from "../src/app-access.ts";

const owner="c".repeat(32),a="a".repeat(32),b="b".repeat(32);
const listed=[
 {id:a,label:"Leitura de repositórios",audience:"central-kanban-read",state:"authorized",expires_at:1_802_000_000},
 {id:b,label:"Relatórios diários",audience:"reports",state:"stored",expires_at:1_802_000_000}
];
const json=(v,status=200)=>new Response(JSON.stringify(v),{status,headers:{"content-type":"application/json"}});
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
beforeEach(()=>{document.body.replaceChildren();vi.unstubAllGlobals();});
describe("controle de aplicativos",()=>{
 it("aceita somente o plano autenticado, sem principal fornecido pelo navegador",()=>{
  const req={socket:{remoteAddress:"172.30.32.2"},headersDistinct:{"x-remote-user-id":[owner],host:["example.test"],origin:["https://example.test"]}};
  expect(ownerPrincipal(req,true)).toBe(owner);
  expect(ownerPrincipal({...req,headersDistinct:{...req.headersDistinct,origin:["https://elsewhere.test"]}},true)).toBe(null);
  expect(ownerPrincipal({...req,socket:{remoteAddress:"127.0.0.1"}},true)).toBe(null);
  expect(consumerAccessRequest({operation:"access_list",principal:owner},owner)).toBe(null);
  expect(consumerAccessRequest({operation:"inventory_store",profile:a,value:"fixture"},owner)).toBe(null);
  expect(consumerAccessRequest({operation:"access_store",profile:a,value:"é".repeat(8192)},owner)).toBe(null);
  expect(consumerAccessRequest({operation:"access_authorize",profile:a},owner)).toEqual({operation:"access_authorize",profile:a,principal:owner});
 });
 it("filtra os recibos e vincula a mudança ao perfil solicitado",()=>{
  const r=consumerAccessReceipt("access_list",{writable:true,profiles:[{...listed[0],value:"do-not-return",fingerprint:"never-return"}]});
  expect(r.profiles).toEqual([listed[0]]);
  expect(()=>consumerAccessReceipt("access_authorize",{id:b,state:"active"},{profile:a})).toThrow();
  expect(()=>consumerAccessReceipt("access_list",{writable:true,profiles:[listed[0],listed[0]]})).toThrow();
 });
 it("agrupa dois aplicativos na mesma seção, só enviando alterações após confirmação",async()=>{
  const calls=[];
  vi.stubGlobal("fetch",vi.fn(async(_u,init)=>{const p=JSON.parse(init.body);calls.push(p);
   return json(p.operation==="access_list"?{profiles:listed,writable:true}:{changed:true});
  }));
  const root=createAppAccessPanel(()=>[]);document.body.append(root);
  root.open=true;root.dispatchEvent(new Event("toggle"));await tick();await tick();
  expect([...root.querySelectorAll("section h3")].map(n=>n.textContent)).toEqual(["Central Kanban","reports"]);
  const authorize=[...root.querySelectorAll("button")].find(n=>n.textContent==="Autorizar acesso");
  authorize.click();
  expect(calls).toEqual([{operation:"access_list"}]);
  root.querySelector("dialog form").dispatchEvent(new Event("submit",{cancelable:true}));
  await tick();await tick();
  expect(calls[1]).toEqual({operation:"access_authorize",profile:b});
  expect(calls[2]).toEqual({operation:"access_list"});
 });
 it("não mostra cadastro ativo quando o OpenBao ainda não aceita a rota",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>json({error:{message:"indisponível"}},503)));
  const root=createAppAccessPanel(()=>[]);document.body.append(root);
  root.open=true;root.dispatchEvent(new Event("toggle"));await tick();await tick();
  expect(root.textContent).toContain("Os acessos não puderam ser consultados");
  expect([...root.querySelectorAll("button")].find(n=>n.textContent==="Novo vínculo").disabled).toBe(true);
 });
});
