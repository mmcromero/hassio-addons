// @vitest-environment happy-dom
import {afterEach,describe,expect,it,vi} from "vitest";
import {readFileSync} from "node:fs";
import {URL as NodeURL} from "node:url";
import {httpsPanelUrl,withHttpsAction,withStartupAccessNotice} from "../server/access-notice.mjs";
import {deniedIngressDocument} from "../server/ingress-feedback.mjs";
import {ownerPrincipal} from "../server/external-profile-admin.mjs";

const host="home.example.test:8123";
const browserOrigin=`http://${host}`;
const owner="9".repeat(32);
const req=({method="GET",origin=browserOrigin,dest="document",accept,principal=owner,peer="172.30.32.2"}={})=>({
 method,socket:{remoteAddress:peer},headers:{"sec-fetch-dest":dest,accept},
 headersDistinct:{host:[host],origin:origin===null?[]:[origin],"x-remote-user-id":[principal]}
});

const panel="https://home.example.test:8443/app/45c28620_central_de_credenciais";
const link=`<a class="access-notice__action" href="${panel}" target="_top" rel="noreferrer">Abrir a Central por HTTPS</a>`;
describe("botão que leva ao HTTPS",()=>{
 it("aparece no 403 e na página base com o endereço exato da opção",()=>{
  const denied=deniedIngressDocument(req(),"/",panel);
  expect(denied).toContain(link);
  expect(denied.match(/<a\s/g)).toHaveLength(1);
  const shell=withHttpsAction(withStartupAccessNotice(readFileSync(new NodeURL("../index.html",import.meta.url),"utf8")),panel);
  expect(shell).toContain(link);
  expect(shell).toContain(`<body data-https-url="${panel}">`);
 });
 it("não aparece para acesso não autorizado nem com destino inválido",()=>{
  expect(deniedIngressDocument(req({origin:`https://${host}`,principal:"sem-sessao"}),"/",panel)).not.toMatch(/<a\s/);
  for(const bad of ["",undefined,"http://home.example.test/app/central","https://u:p@home.example.test/app/central","https://home.example.test/app/central?x=1",
    "https://home.example.test/app/central#x","https://home.example.test:99999/app/central","https://home.example.test/app/a\"onclick=","javascript:alert(1)"]){
   expect(httpsPanelUrl(bad)).toBe("");
   expect(deniedIngressDocument(req(),"/",bad)).not.toMatch(/<a\s/);
  }
 });
});

describe("aviso do Ingress da Central",()=>{
 it("renderiza orientação HTTPS no HTML do 403, sem script, link ou dados do pedido",()=>{
  const request=req();
  expect(ownerPrincipal(request,true,{allowMissingOrigin:true})).toBeNull();
  const html=deniedIngressDocument(request,"/");
  expect(html).toContain('<h1 id="access-notice-title">Abra a Central por HTTPS</h1>');
  expect(html).toContain("endereço HTTPS configurado");
  expect(html).not.toMatch(/<script|<a\s|<form/);
  expect(html).not.toContain(host);
  expect(html).not.toContain(owner);
 });
 it("funciona no iframe incorporado e em navegação antiga com Accept HTML",()=>{
  expect(deniedIngressDocument(req({dest:"iframe"}),"/embedded/")).toContain("Abra a Central por HTTPS");
  expect(deniedIngressDocument(req({dest:"",accept:"text/html,application/xhtml+xml"}),"/embedded")).toContain("Abra a Central por HTTPS");
 });
 it("não atribui origem ausente, estrangeira ou HTTPS à falta de TLS",()=>{
  for(const origin of [null,"http://foreign.example.test",`https://${host}`]){
   const html=deniedIngressDocument(req({origin,principal:"sem-sessao"}),"/");
   expect(html).toContain('<h1 id="access-notice-title">Acesso não autorizado</h1>');
   expect(html).not.toContain("Abra a Central por HTTPS");
  }
 });
 it("não converte API, arquivo de bundle ou escrita em navegação HTML",()=>{
  for(const p of ["/api/v1/credentials","/embedded/api/v1/credentials","/assets/app.js","/embedded/health"]){
   expect(deniedIngressDocument(req(),p)).toBeNull();
  }
  expect(deniedIngressDocument(req({method:"POST"}),"/")).toBeNull();
  expect(deniedIngressDocument(req({dest:"empty",accept:"text/html"}),"/")).toBeNull();
  expect(deniedIngressDocument(req({dest:"",accept:"application/json"}),"/")).toBeNull();
 });
 it("preserva o resultado da autorização HTTPS e de peer externo",()=>{
  expect(ownerPrincipal(req({origin:`https://${host}`}),true)).toBe(owner);
  expect(ownerPrincipal(req({origin:`https://${host}`,peer:"172.30.32.3"}),true)).toBeNull();
 });
 it("traz orientação na página base mesmo se o bundle não rodar",()=>{
  const shell=withStartupAccessNotice(readFileSync(new NodeURL("../index.html",import.meta.url),"utf8"));
  expect(shell).toMatch(/<main[^>]+id="app"[^>]*>[\s\S]*Como continuar:[\s\S]*endereço HTTPS configurado/);
  expect(shell).toMatch(/<style>[\s\S]*?\[data-access-notice\][\s\S]*?<\/style>/);
  expect(shell).not.toContain("CENTRAL_ACCESS_NOTICE");
 });
});

afterEach(()=>{vi.unstubAllGlobals();vi.resetModules();});
it("não consulta nem renderiza inventário quando o browser sabe que está em HTTP",async()=>{
 document.body.innerHTML='<main id="app">Carregando</main>';
 document.body.dataset.httpsUrl=panel;
 window.happyDOM.setURL(browserOrigin+"/");
 const fetch=vi.fn();
 vi.stubGlobal("fetch",fetch);
 await import("../src/main.ts");
 expect(document.querySelector("#app h2").textContent).toBe("Abra a Central por HTTPS");
 const button=document.querySelector("#app a");
 expect([button.href,button.target]).toEqual([panel,"_top"]);
 expect(fetch).not.toHaveBeenCalled();
});
