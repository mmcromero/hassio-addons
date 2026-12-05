import {describe,expect,it} from "vitest";
import {createGithubCredentialPreset,credentialCatalogPage} from "../src/credential-catalog";

function localDate(date){
 return [date.getFullYear(),String(date.getMonth()+1).padStart(2,"0"),String(date.getDate()).padStart(2,"0")].join("-");
}
const item={
 id:"",name:"Central-Kanban-Repo-Read",type:"api_token",credentialFormat:"Fine-grained PAT",provider:"GitHub",service:"GitHub API",
 purpose:"Leitura para o Kanban",account:"mmcromero",scope:"All repositories; Actions: read-only; Contents: read-only; Issues: read-only; Metadata: read-only (automatic); Pull requests: read-only; all other permissions: no access.",
 projectIds:[],consumers:["MCP Kanban — leitura de repositórios"],environment:"produção",configLocation:"github_read_token",
 vaultItemName:"",vaultItemId:"",vaultState:"not_stored",vaultVersion:0,expiresAt:"2027-03-05",status:"active",
 responsible:"Proprietário",rotationMethod:"Substituir e revogar",revokeUrl:"https://github.com/settings/personal-access-tokens",
 notes:"Sem segredo.",createdAt:"2026-12-05T12:00:00.000Z",updatedAt:"2026-12-05T12:00:00.000Z"
};
const base={catalog:{items:[],total:0,audit:[],integrity:"valid",centralMetadataWritesEnabled:true,centralSecretWritesEnabled:true,ownerInventoryStatus:{state:"ready",write_enabled:true}},projects:[],contextProjectId:null,filter:{q:"",status:"",type:""},draft:item,formOpen:true,loading:false,error:null,message:null,saving:false,quickMode:true};

describe("cadastros GitHub preparados",()=>{
 it("preenche o Fine-grained PAT com todas as permissões definidas",()=>{
  const preset=createGithubCredentialPreset("github-repo-read");
  const expected=new Date();expected.setHours(12,0,0,0);expected.setDate(expected.getDate()+90);
  expect(preset).toMatchObject({name:"Central-Kanban-Repo-Read",credentialFormat:"Fine-grained PAT",account:"mmcromero",configLocation:"github_read_token",vaultState:"not_stored"});
  expect(preset.scope).toContain("All repositories");
  expect(preset.scope).toContain("Actions: read-only");
  expect(preset.scope).toContain("Contents: read-only");
  expect(preset.scope).toContain("Issues: read-only");
  expect(preset.scope).toContain("Metadata: read-only (automatic)");
  expect(preset.scope).toContain("Pull requests: read-only");
  expect(preset.scope).toContain("all other permissions: no access");
  expect(preset.expiresAt).toBe(localDate(expected));
  expect(preset).not.toHaveProperty("secret");
 });
 it("preenche o Classic PAT somente com repo e project e registra o acesso amplo",()=>{
  const preset=createGithubCredentialPreset("github-projects");
  expect(preset).toMatchObject({name:"Central-Kanban-Projects",credentialFormat:"Personal access token (classic)",account:"mmcromero",configLocation:"github_projects_token"});
  expect(preset.scope).toContain("Somente os scopes repo e project");
  expect(preset.scope).toContain("leitura e escrita");
  expect(preset).not.toHaveProperty("secret");
 });
 it("mostra apenas um campo visível para o segredo no fluxo preparado",()=>{
  const html=credentialCatalogPage(base);
  const quick=html.match(/<section class="credential-quick-editor">([\s\S]*?)<\/section>/)?.[1]||"";
  expect(quick).toContain('name="secret" type="password"');
  expect(quick).toContain('type="hidden" name="name" value="Central-Kanban-Repo-Read"');
  expect(quick).not.toContain('name="name" maxlength');
  expect(quick).not.toContain('name="scope" maxlength');
  expect(quick).not.toContain("<select");
  expect(quick).not.toContain("<textarea");
  expect(quick.match(/<label/g)||[]).toHaveLength(1);
 });
});
