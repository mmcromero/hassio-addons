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
 it("mantém o campo de segredo desabilitado quando o OpenBao não está disponível",()=>{
  const html=credentialCatalogPage({...base,formOpen:true});
  expect(html).toContain("OpenBao ainda não está inicializado, deslacrado ou disponível.");
  expect(html).toContain('name="secret" type="password"');
  expect(html).toMatch(/name="secret" type="password"[^>]*disabled/);
  expect(html).not.toContain("Vaultwarden");
  expect(html).not.toContain('href="/cofre/"');
 });
 it("habilita o input de segredo no intake owner-only e mostra o aviso de swap sem bloquear",()=>{
  const catalog={...base.catalog,ownerInventoryStatus:{state:"ready",write_enabled:true,risk_state:"SWAP_DETECTED"}};
  const html=credentialCatalogPage({...base,catalog,formOpen:true});
  expect(html).toContain('name="secret" type="password"');
  expect(html).not.toMatch(/name="secret" type="password"[^>]*disabled/);
  expect(html).toContain("uso de swap no OpenBao");
  expect(html).toContain("cadastro manual permanece habilitado");
 });
 it("bloqueia a entrada de PAT enquanto relê um catálogo que antes permitia gravação",()=>{
  const catalog={...base.catalog,kanbanManualVaultEnabled:true,kanbanVaultItems:[]};
  const html=credentialCatalogPage({...base,catalog,loading:true});
  expect(html.match(/data-kanban-secret[^>]*disabled/g)).toHaveLength(2);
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
