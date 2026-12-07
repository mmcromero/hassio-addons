// @vitest-environment happy-dom
import {afterEach,describe,expect,it,vi} from "vitest";
import {readFileSync} from "node:fs";
import {URL as NodeURL} from "node:url";
import {withStartupAccessNotice} from "../server/access-notice.mjs";
import {deniedIngressDocument} from "../server/ingress-feedback.mjs";
import {ownerPrincipal} from "../server/external-profile-admin.mjs";

const host="home.example.test:8123";
const browserOrigin=`http://${host}`;
const owner="9".repeat(32);
const req=({method="GET",origin=browserOrigin,dest="document",accept,principal=owner,peer="172.30.32.2"}={})=>({
 method,socket:{remoteAddress:peer},headers:{"sec-fetch-dest":dest,accept},
 headersDistinct:{host:[host],origin:origin===null?[]:[origin],"x-remote-user-id":[principal]}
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
 window.happyDOM.setURL(browserOrigin+"/");
 const fetch=vi.fn();
 vi.stubGlobal("fetch",fetch);
 await import("../src/main.ts");
 expect(document.querySelector("#app h2").textContent).toBe("Abra a Central por HTTPS");
 expect(fetch).not.toHaveBeenCalled();
});
