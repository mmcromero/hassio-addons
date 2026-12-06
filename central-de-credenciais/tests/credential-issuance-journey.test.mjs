// @vitest-environment happy-dom
// Jornada real do cadastro assistido: importa o entrypoint da UI (main.ts),
// renderiza com o catálogo via fetch mockado e clica em "Abrir cadastro".
// Os imports do design system resolvem via vitest.config.ts para o fonte
// TypeScript e stub de CSS, sem depender dos artefatos de build (dist/).
import {describe,it,expect,vi,afterEach} from "vitest";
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
const projects={...baseRecord,id:"22345678-1234-4123-8123-123456789abc",name:"Central-Kanban-Projects",credentialFormat:"Personal access token (classic)",
 purpose:"Administrar GitHub Projects V2 e vincular repositórios privados utilizados pelo MCP Kanban.",
 scope:"Somente os scopes repo e project. O scope repo concede leitura e escrita nos repositórios acessíveis à conta.",
 configLocation:"github_projects_token",
 notes:"Validade solicitada: 90 dias a partir da emissão. Data exata ainda não informada. Atenção: repo concede leitura e escrita."};
const withGuidance=item=>({...item,issuanceGuidance:buildIssuanceGuidance(item)});
const catalogWith=overrides=>({
 items:[withGuidance(repoRead),withGuidance(projects)],total:2,audit:[],integrity:"valid",...overrides
});
const gatesOn={centralMetadataWritesEnabled:true,centralSecretWritesEnabled:true,openBaoVerification:{state:"verified",checkedAt:"2026-12-06T12:00:00Z"},ownerInventoryStatus:{state:"ready",write_enabled:true}};
const gatesOff={centralMetadataWritesEnabled:false,centralSecretWritesEnabled:false,openBaoVerification:{state:"connection_failed",checkedAt:"2026-12-06T12:00:00Z"},ownerInventoryStatus:{state:"unavailable",write_enabled:false}};

async function boot(catalog){
 document.body.innerHTML='<main id="app" class="central-main"></main>';
 vi.resetModules();
 globalThis.fetch=vi.fn(async()=>({ok:true,json:async()=>catalog}));
 await import("../src/main.ts");
 await vi.waitFor(()=>{expect(document.querySelector('[data-credential-preset="'+repoRead.id+'"]')).not.toBeNull();});
}
async function clickPreset(id){
 const button=document.querySelector('[data-credential-preset="'+id+'"]');
 expect(button).not.toBeNull();
 button.click();
 await vi.waitFor(()=>{expect(document.querySelector(".credential-quick-editor")).not.toBeNull();});
}
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals();});

describe("jornada do cadastro assistido",()=>{
 it("clique em Abrir cadastro abre o formulário rápido (não o manual) com seção de emissão",async()=>{
  await boot(catalogWith(gatesOn));
  await clickPreset(repoRead.id);
  expect(document.querySelector(".credential-editor")).toBeNull();
  const quick=document.querySelector(".credential-quick-editor");
  expect(quick).not.toBeNull();
  expect(quick.querySelector(".credential-issuance")).not.toBeNull();
  expect(quick.querySelector('a[href^="https://github.com/settings/personal-access-tokens/new"]').textContent).toBe("Gerar credencial no GitHub");
  expect(quick.querySelector('a[href^="https://github.com/settings/personal-access-tokens/new"]').getAttribute("target")).toBe("_blank");
  expect(quick.querySelector('a[href^="https://github.com/settings/personal-access-tokens/new"]').getAttribute("rel")).toBe("noopener noreferrer");
  const secret=quick.querySelector('input[name="secret"]');
  expect(secret).not.toBeNull();
  expect(secret.value).toBe("");
  expect(secret.disabled).toBe(false);
  expect(quick.querySelector('.credential-quick-form button[type="submit"]').disabled).toBe(false);
 });
 it("com gates desligados, Abrir cadastro continua habilitado e abre a emissão sem campo de segredo",async()=>{
  await boot(catalogWith(gatesOff));
  const button=document.querySelector('[data-credential-preset="'+repoRead.id+'"]');
  expect(button).not.toBeNull();
  expect(button.disabled).toBe(false);
  await clickPreset(repoRead.id);
  const quick=document.querySelector(".credential-quick-editor");
  expect(quick.querySelector(".credential-issuance")).not.toBeNull();
  expect(quick.querySelector('input[name="secret"]')).toBeNull();
  expect(quick.querySelector('.credential-quick-form button[type="submit"]').disabled).toBe(true);
 });
 it("clique no segundo PAT abre o formulário rápido classic sem pré-preenchimento",async()=>{
  await boot(catalogWith(gatesOn));
  await clickPreset(projects.id);
  const quick=document.querySelector(".credential-quick-editor");
  expect(quick.querySelector(".credential-issuance")).not.toBeNull();
  const link=quick.querySelector('a[href="https://github.com/settings/tokens/new"]');
  expect(link).not.toBeNull();
  expect(link.textContent).toBe("Gerar credencial no GitHub");
  expect(quick.textContent).toContain("O scope repo concede leitura e escrita");
 });
});
