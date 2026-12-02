import {describe,expect,it} from "vitest";
import {credentialCatalogPage} from "../src/credential-catalog";

const project={id:"portal-governanca",name:"Portal de Governança",domain:"Tecnologia",summary:"Gestão de portfólio",repositories:[]};
const item={
 id:"7a9c5c42-2d5e-4f8e-a5c1-9b4e0e5a1c21",name:"Token Evolution",type:"api_token",provider:"Evolution API",service:"Central WhatsApp",
 purpose:"Integração",account:"umdoislab",scope:"Envio",projectIds:["portal-governanca"],consumers:["n8n — Roteador Evolution"],
 environment:"produção",configLocation:"EVOLUTION_API_TOKEN",vaultItemName:"Evolution API — Umdoislab",vaultItemId:"",
 expiresAt:"2027-01-31",status:"active",responsible:"Proprietário",rotationMethod:"Gerar e substituir",revokeUrl:"",notes:"Somente metadados.",
 createdAt:"2026-11-29T10:00:00.000Z",updatedAt:"2026-11-29T10:00:00.000Z"
};
const base={catalog:{items:[item],total:1,audit:[],integrity:"valid"},projects:[project],contextProjectId:null,filter:{q:"",status:"",type:""},draft:null,formOpen:false,loading:false,error:null,message:null,saving:false};

describe("tela do catálogo de credenciais",()=>{
 it("informa que o armazenamento ativo OpenBao está em preparação e proíbe segredos no Portal",()=>{
  const html=credentialCatalogPage(base);
  expect(html).toContain("Gerenciador ativo OpenBao em preparação.");
  expect(html).toContain("Armazenamento ativo ainda indisponível. Registre somente metadados. Não cole valores secretos aqui.");
  expect(html).toContain("O Portal ainda não lê nem grava segredos no OpenBao.");
  expect(html).not.toContain("Vaultwarden");
  expect(html).not.toContain('href="/cofre/"');
  expect(credentialCatalogPage({...base,formOpen:true})).toContain("Este formulário não armazena senhas, tokens, chaves ou códigos.");
  expect(html).not.toMatch(/name="(password|token|secret|privateKey)"/i);
  expect(html).not.toContain('type="password"');
 });
 it("mostra metadados, projetos e consumidores sem mostrar valores secretos",()=>{
  const html=credentialCatalogPage(base);
  expect(html).toContain("Token Evolution");
  expect(html).toContain("Portal de Governança");
  expect(html).toContain("n8n — Roteador Evolution");
  expect(html).toContain("EVOLUTION_API_TOKEN");
 });
 it("escapa conteúdo dinâmico antes de renderizar",()=>{
  const html=credentialCatalogPage({...base,catalog:{...base.catalog,items:[{...item,name:'<img src=x onerror=alert(1)>'}]}});
  expect(html).not.toContain('<img src=x');
  expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;");
 });
 it("permite relacionar múltiplos projetos e consumidores no formulário",()=>{
  const html=credentialCatalogPage({...base,formOpen:true});
  expect(html).toContain('name="projectIds"');
  expect(html).toContain('name="consumers"');
 });
});
