import {describe,expect,it} from "vitest";
import {readFileSync} from "node:fs";
import {credentialCatalogPage} from "../src/credential-catalog";
import {buildIssuanceGuidance} from "../server/issuance-guidance.mjs";

const baseRecord={
 id:"12345678-1234-4123-8123-123456789abc",type:"api_token",credentialFormat:"Fine-grained PAT",
 provider:"GitHub",service:"GitHub API",account:"mmcromero",
 purpose:"Leitura de repositórios, conteúdo, Issues, Pull Requests e Actions pelo MCP Kanban.",
 scope:"All repositories; Actions: read-only; Contents: read-only; Issues: read-only; Metadata: read-only (automatic); Pull requests: read-only; all other permissions: no access.",
 projectIds:[],consumers:[],environment:"produção",configLocation:"github_read_token",
 vaultItemName:"",vaultItemId:"",vaultState:"not_stored",vaultVersion:0,expiresAt:"",status:"unknown",
 responsible:"Proprietário",rotationMethod:"",revokeUrl:"",
 notes:"Validade solicitada: 90 dias a partir da emissão. Data exata ainda não informada.",
 createdAt:"2026-12-05T12:00:00Z",updatedAt:"2026-12-05T12:00:00Z"
};
const repoRead={...baseRecord,name:"Central-Kanban-Repo-Read"};
const projects={...baseRecord,name:"Central-Kanban-Projects",credentialFormat:"Personal access token (classic)",
 purpose:"Administrar GitHub Projects V2 e vincular repositórios privados utilizados pelo MCP Kanban.",
 scope:"Somente os scopes repo e project. O scope repo concede leitura e escrita nos repositórios acessíveis à conta.",
 configLocation:"github_projects_token",
 notes:"Validade solicitada: 90 dias a partir da emissão. Data exata ainda não informada. Atenção: repo concede leitura e escrita."};
const withGuidance=item=>({...item,issuanceGuidance:buildIssuanceGuidance(item)});
const gatesOn={centralMetadataWritesEnabled:true,centralSecretWritesEnabled:true,openBaoVerification:{state:"verified",checkedAt:"2026-12-06T12:00:00Z"},ownerInventoryStatus:{state:"ready",write_enabled:true}};
const gatesOff={centralMetadataWritesEnabled:false,centralSecretWritesEnabled:false};
function page(item,catalogOverrides={},options={}){
 const record=withGuidance(item);
 return credentialCatalogPage({
  catalog:{items:[record],total:1,audit:[],integrity:"valid",...catalogOverrides},
  projects:[],contextProjectId:null,filter:{q:"",status:"",type:""},draft:record,formOpen:true,
  loading:false,error:null,message:null,saving:false,quickMode:true,...options});
}
const quickSection=html=>html.match(/<section class="credential-quick-editor">([\s\S]*?)<\/form><\/section>/)?.[1]||"";
const presetButton=(html,id)=>html.match(new RegExp('<button[^>]*data-credential-preset="'+id+'"[^>]*>'))?.[0]||"";

describe("seção de emissão no cadastro assistido",()=>{
 it("fine-grained: botão, link pré-preenchido, resumo e passos no formulário rápido",()=>{
  const html=page(repoRead,gatesOn);
  const quick=quickSection(html);
  expect(quick).toContain("Emitir credencial no GitHub");
  expect(quick).toContain("Gerar credencial no GitHub");
  const href=quick.match(/<a class="btn primary" href="([^"]+)" target="_blank" rel="noopener noreferrer">Gerar credencial no GitHub<\/a>/)?.[1]||"";
  expect(href.replaceAll("&amp;","&")).toBe(buildIssuanceGuidance(repoRead).url);
  expect(quick).toContain("90 dias solicitados");
  expect(quick).toContain("Actions, Contents, Issues, Pull requests em leitura; Metadata automático");
  expect(quick).toContain("All repositories");
  expect(quick).toContain("Documentação oficial");
  expect(quick).toContain('name="secret" type="password"');
  expect(quick).not.toMatch(/name="secret"[^>]*value=/);
  expect(quick.match(/<label/g)||[]).toHaveLength(1);
 });
 it("classic: link sem pré-preenchimento, passos manuais e aviso de escrita do repo",()=>{
  const html=page(projects,gatesOn);
  const quick=quickSection(html);
  expect(quick).toContain('href="https://github.com/settings/tokens/new" target="_blank" rel="noopener noreferrer"');
  expect(quick).toContain("Observação (Note), informe Central-Kanban-Projects");
  expect(quick).toContain("90 dias a partir da emissão");
  expect(quick).toContain("repo e project");
  expect(quick).toContain("O scope repo concede leitura e escrita nos repositórios acessíveis à conta.");
 });
 it("botão Abrir cadastro permanece habilitado com gates de cofre e metadados desligados",()=>{
  const html=page(repoRead,gatesOff);
  expect(presetButton(html,repoRead.id)).not.toMatch(/disabled/);
  const htmlOn=page(repoRead,gatesOn);
  expect(presetButton(htmlOn,repoRead.id)).not.toMatch(/disabled/);
 });
 it("envio do segredo continua gated quando o cofre não está pronto",()=>{
  const html=page(repoRead,gatesOff);
  const quick=quickSection(html);
  expect(quick).not.toContain('name="secret" type="password"');
  expect(html).toMatch(/<button class="btn primary" type="submit" form="credential-dialog-form" data-credential-submit="secret" disabled>/);
 });
 it("formulário manual não ganha seção de emissão",()=>{
  const record=withGuidance(repoRead);
  const html=credentialCatalogPage({catalog:{items:[record],total:1,audit:[],integrity:"valid",...gatesOn},projects:[],contextProjectId:null,filter:{q:"",status:"",type:""},draft:record,formOpen:true,loading:false,error:null,message:null,saving:false,quickMode:false});
  expect(html).not.toContain("credential-issuance");
  expect(html).toContain("Editar metadados da credencial");
 });
 it("fornecedor desconhecido não exibe seção de emissão e o cadastro segue normal",()=>{
  const unknown={...repoRead,provider:"GitLab",issuanceGuidance:null};
  const html=page(unknown,gatesOn);
  expect(quickSection(html)).not.toContain("credential-issuance");
  expect(quickSection(html)).toContain('name="secret" type="password"');
 });
 it("seção de emissão herda o contêiner responsivo existente do formulário rápido",()=>{
  const css=readFileSync(new URL("../src/central.css",import.meta.url),"utf8");
  expect(css).toContain("@media(max-width:600px){.credential-presets,.credential-quick-editor");
  const html=page(repoRead,gatesOn);
  expect(html).toContain('<section class="credential-quick-editor">');
  expect(quickSection(html)).toContain('<section class="credential-issuance">');
 });
});
