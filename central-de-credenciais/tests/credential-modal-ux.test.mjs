// @vitest-environment happy-dom
// Modal único de cadastro/edição (Issue #3): a página só localiza e
// acompanha registros; Novo/Editar/assistido/consulta abrem UM <dialog>
// nativo, sem empilhar, com foco que entra e volta ao acionador, confirmação
// contextual de descarte sem confirm() e feedback junto à linha.
// Fixtures 100% sintéticas; nenhum segredo real em nenhum lugar.
import {describe,it,expect,vi,afterEach} from "vitest";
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
const storedRecord={...baseRecord,id:"32345678-1234-4123-8123-123456789abc",name:"Token Armazenado",vaultState:"stored",vaultVersion:1,vaultItemName:"kanban-repo-read",vaultItemId:"kv-1"};
const pendingRecord={...baseRecord,id:"42345678-1234-4123-8123-123456789abc",name:"Token Pendente",vaultState:"pending",vaultVersion:0};
const unconfirmedRecord={...baseRecord,id:"52345678-1234-4123-8123-123456789abc",name:"Token Não Confirmado",vaultState:"unconfirmed",vaultVersion:0};
const withGuidance=item=>({...item,issuanceGuidance:buildIssuanceGuidance(item)});
const gatesOn={centralMetadataWritesEnabled:true,centralSecretWritesEnabled:true,openBaoVerification:{state:"verified",checkedAt:"2026-12-06T12:00:00Z"},ownerInventoryStatus:{state:"ready",write_enabled:true}};
const gatesOff={centralMetadataWritesEnabled:false,centralSecretWritesEnabled:false,openBaoVerification:{state:"connection_failed",checkedAt:"2026-12-06T12:00:00Z"},ownerInventoryStatus:{state:"unavailable",write_enabled:false}};
const pageOptions=(overrides={})=>({
 catalog:{items:[withGuidance(repoRead)],total:1,audit:[],integrity:"valid",...gatesOn},
 projects:[],contextProjectId:null,filter:{q:"",status:"",type:""},draft:null,formOpen:false,
 loading:false,error:null,message:null,saving:false,...overrides});
const dialogCount=html=>(html.match(/<dialog /g)||[]).length;

describe("modal único — renderização por string",()=>{
 it("Nova credencial abre um único <dialog> com título inequívoco e sem formulário inline na página",()=>{
  const html=credentialCatalogPage(pageOptions({draft:null,formOpen:true,modalMode:"new"}));
  expect(dialogCount(html)).toBe(1);
  expect(html).toContain("Cadastrar nova credencial");
  expect(html).toContain('<dialog class="ds-dialog-native credential-dialog" data-credential-dialog');
  expect(html).toContain('id="credential-dialog-form"');
  expect(html).toContain('data-credential-submit="metadata"');
  expect(html).toContain("Cancelar");
  expect(html).not.toContain("credential-editor");
  expect(html).toContain("Mais detalhes");
  expect(html).toContain("Prazo em dias (opcional)");
 });
 it("Editar abre o modal com metadados pré-preenchidos e segredo nunca preenchido",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(repoRead),formOpen:true,modalMode:"edit"}));
  expect(html).toContain("Editar metadados da credencial");
  expect(html).toContain('value="Central-Kanban-Repo-Read"');
  expect(html).not.toMatch(/name="secret"[^>]*value="[^"]+"/);
  expect(html).not.toMatch(/name="secret"[^>]*value='[^']+'/);
 });
 it("cadastro assistido mostra resumo compacto, emissão e campo secreto, com submit próprio",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(repoRead),formOpen:true,modalMode:"assisted",quickMode:true}));
  expect(html).toContain("Cadastro assistido");
  expect(html).toContain("credential-quick-summary");
  expect(html).toContain("Emitir credencial no GitHub");
  expect(html).toContain('name="secret" type="password"');
  expect(html).toContain('data-credential-submit="secret"');
  expect(html).toContain("Salvar segredo no OpenBao");
 });
 it("Consultar é somente leitura: sem formulário, sem segredo, com Editar metadados e Fechar",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(storedRecord),formOpen:true,modalMode:"consult"}));
  expect(html).toContain("Consultar credencial");
  expect(html).toContain("Segredo armazenado no OpenBao (versão 1)");
  expect(html).not.toContain('id="credential-dialog-form"');
  expect(html).not.toContain('name="secret"');
  expect(html).toContain("Editar metadados");
  expect(html).toContain("Fechar");
 });
 it("ação principal da linha segue o estado do cofre",()=>{
  const html=credentialCatalogPage(pageOptions({catalog:{items:[repoRead,storedRecord,pendingRecord,unconfirmedRecord],total:4,audit:[],integrity:"valid",...gatesOn}}));
  expect(html).toContain('data-credential-assist="'+repoRead.id+'"');
  expect(html).toContain(">Gerar e cadastrar<");
  expect(html).toContain('data-credential-consult="'+storedRecord.id+'"');
  expect(html).toContain(">Consultar<");
  expect(html).toContain('data-credential-verify="'+pendingRecord.id+'"');
  expect(html).toContain('data-credential-verify="'+unconfirmedRecord.id+'"');
  expect(html).toContain(">Verificar status<");
 });
 it("feedback da linha aparece junto à ação, com variante e dispensa",()=>{
  const html=credentialCatalogPage(pageOptions({catalog:{items:[storedRecord],total:1,audit:[],integrity:"valid",...gatesOn},rowFeedback:{id:storedRecord.id,text:"Metadados atualizados.",variant:"success"}}));
  expect(html).toContain('class="credential-row-feedback credential-row-feedback--success"');
  expect(html).toContain("Metadados atualizados.");
  expect(html).toContain('data-credential-feedback-dismiss="'+storedRecord.id+'"');
 });
 it("erro de validação rende resumo, aria-invalid e erro no campo, sem fechar o modal",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(repoRead),formOpen:true,modalMode:"new",formErrors:[{field:"name",message:"Informe o nome do registro."}]}));
  expect(html).toContain("Revise os campos destacados:");
  expect(html).toContain('data-error-target="name"');
  expect(html).toContain('aria-invalid="true" aria-describedby="error-name"');
  expect(html).toContain('<p class="credential-field-error" id="error-name">Informe o nome do registro.</p>');
 });
 it("prazo em dias mostra a data resultante antes de salvar",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(repoRead),formOpen:true,modalMode:"new",validityDays:"90",daysResult:"Validade resultante: 06/03/2027"}));
  expect(html).toContain('name="validityDays"');
  expect(html).toContain('value="90"');
  expect(html).toContain("Validade resultante: 06/03/2027");
 });
 it("erro no diálogo avisa que o segredo digitado não foi preservado",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(repoRead),formOpen:true,modalMode:"assisted",quickMode:true,error:"Falha ao salvar metadados da credencial",secretAttempted:true}));
  expect(html).toContain("Falha ao salvar metadados da credencial");
  expect(html).toContain("O valor secreto não foi preservado; cole-o novamente se necessário.");
  expect(html).toContain("data-dialog-error");
 });
 it("com o modal aberto o erro pertence ao diálogo, não ao topo da página",()=>{
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(repoRead),formOpen:true,modalMode:"new",error:"Falha ao consultar o catálogo"}));
  expect(html).not.toContain("Catálogo indisponível");
  expect(html).toContain("Falha ao consultar o catálogo");
 });
 it("aviso classic aparece ANTES do link do fornecedor",()=>{
  const classic={...baseRecord,name:"Central-Kanban-Projects",credentialFormat:"Personal access token (classic)",
   purpose:"Administrar GitHub Projects V2.",scope:"Somente os scopes repo e project.",
   configLocation:"github_projects_token",
   notes:"Validade solicitada: 90 dias a partir da emissão. Data exata ainda não informada. Atenção: repo concede leitura e escrita."};
  const html=credentialCatalogPage(pageOptions({draft:withGuidance(classic),formOpen:true,modalMode:"assisted",quickMode:true}));
  const warningAt=html.indexOf("Antes de abrir o GitHub:");
  const linkAt=html.indexOf('href="https://github.com/settings/tokens/new"');
  expect(warningAt).toBeGreaterThan(-1);
  expect(linkAt).toBeGreaterThan(-1);
  expect(warningAt).toBeLessThan(linkAt);
 });
 it("CSS do modal: corpo rola sozinho, rodapé com área segura, sem overflow em 320 px",()=>{
  const css=readFileSync("src/central.css","utf8");
  expect(css).toContain(".credential-dialog[open]{display:flex;flex-direction:column");
  expect(css).toContain(".credential-dialog .ds-dialog-body{flex:1;min-height:0;overflow-y:auto");
  expect(css).toContain("env(safe-area-inset-bottom");
  expect(css).toContain("width:calc(100vw - 1rem)");
  expect(css).toContain(".credential-visually-hidden");
  expect(css).toContain(".credential-error-summary");
  expect(css).toContain(".credential-row-feedback--success");
 });
});

// ---- Jornada real (happy-dom + main.ts) ----
const catalogWith=(items,overrides={})=>({items,total:items.length,audit:[],integrity:"valid",...overrides});
const catalogState={items:[withGuidance(repoRead),withGuidance(storedRecord),withGuidance(pendingRecord)]};
let fetchCalls=[];
function routeFetch(url,init={}){
 const href=String(url);
 fetchCalls.push({href,method:init.method||"GET"});
 if(href.includes("/api/v1/credentials/store")){
  const body=JSON.parse(init.body);
  return Promise.resolve({ok:true,json:async()=>({item:{...body.input,vaultState:"stored",vaultVersion:1},action:body.input.id?"updated":"created",vault:{state:"stored",version:1}})});
 }
 if(href.includes("/api/v1/credentials/status")){
  const body=JSON.parse(init.body);
  return Promise.resolve({ok:true,json:async()=>({item:{...catalogState.items.find(i=>i.id===body.id),status:body.status}})});
 }
 if(href.includes("/api/v1/credentials")&&(init.method==="POST")){
  const input=JSON.parse(init.body);
  const item={...input,id:input.id||"new-record-id",vaultState:"not_stored",vaultVersion:0,createdAt:"2026-12-06T12:00:00Z",updatedAt:"2026-12-06T12:00:00Z"};
  if(!catalogState.items.some(i=>i.id===item.id))catalogState.items.push(item);
  return Promise.resolve({ok:true,json:async()=>({item,action:input.id?"updated":"created"})});
 }
 return Promise.resolve({ok:true,json:async()=>catalogWith(catalogState.items,gatesOn)});
}
async function boot(){
 document.body.innerHTML='<main id="app" class="central-main"></main>';
 catalogState.items=[withGuidance(repoRead),withGuidance(storedRecord),withGuidance(pendingRecord)];
 fetchCalls=[];
 vi.resetModules();
 globalThis.fetch=vi.fn(routeFetch);
 await import("../src/main.ts");
 await vi.waitFor(()=>{expect(document.querySelector('[data-credential-new]')).not.toBeNull();});
}
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals();});
const dialog=()=>document.querySelector('[data-credential-dialog]');
const openNew=async()=>{
 document.querySelector('[data-credential-new]').click();
 await vi.waitFor(()=>{expect(dialog()).not.toBeNull();});
};

describe("jornada do modal",()=>{
 it("Nova credencial abre o diálogo (não formulário inline) e o título recebe o foco",async()=>{
  await boot();
  await openNew();
  const d=dialog();
  expect(d.open).toBe(true);
  expect(d.querySelector("#credential-dialog-title").textContent).toBe("Cadastrar nova credencial");
  expect(document.querySelector(".credential-editor")).toBeNull();
  expect(document.activeElement).toBe(d.querySelector("#credential-dialog-title"));
  expect(document.querySelectorAll("dialog").length).toBe(1);
 });
 it("enviar sem nome mostra erro inline, mantém o diálogo aberto e não chama o save",async()=>{
  await boot();
  await openNew();
  const before=fetchCalls.filter(c=>c.method==="POST").length;
  document.querySelector('[data-credential-submit="metadata"]').click();
  await vi.waitFor(()=>{expect(document.querySelector('[data-error-summary]')).not.toBeNull();});
  expect(dialog()).not.toBeNull();
  expect(dialog().open).toBe(true);
  expect(document.querySelector('input[name="name"]').getAttribute("aria-invalid")).toBe("true");
  expect(document.querySelector("#error-name").textContent).toContain("Informe o nome do registro");
  expect(fetchCalls.filter(c=>c.method==="POST").length).toBe(before);
 });
 it("salvar com nome fecha o diálogo, mostra o sucesso junto à linha e devolve o foco ao acionador",async()=>{
  await boot();
  await openNew();
  document.querySelector('input[name="name"]').value="Token Sintético de Teste";
  document.querySelector('[data-credential-submit="metadata"]').click();
  await vi.waitFor(()=>{expect(dialog()).toBeNull();});
  const feedback=document.querySelector('[data-row-feedback="new-record-id"]');
  expect(feedback).not.toBeNull();
  expect(feedback.textContent).toContain("Metadados cadastrados.");
  expect(document.activeElement).toBe(document.querySelector('[data-credential-new]'));
 });
 it("cancelar com rascunho sujo pede confirmação no mesmo diálogo; manter edição preserva os valores",async()=>{
  await boot();
  await openNew();
  document.querySelector('input[name="name"]').value="Rascunho a descartar";
  document.querySelector('[data-credential-cancel]').click();
  await vi.waitFor(()=>{expect(document.querySelector('[data-modal-confirm-view]').hidden).toBe(false);});
  expect(document.querySelectorAll("dialog").length).toBe(1);
  expect(dialog().querySelector("#credential-dialog-title").textContent).toBe("Descartar alterações?");
  document.querySelector('[data-credential-keep-editing]').click();
  expect(document.querySelector('[data-modal-confirm-view]').hidden).toBe(true);
  expect(document.querySelector('input[name="name"]').value).toBe("Rascunho a descartar");
  document.querySelector('[data-credential-cancel]').click();
  await vi.waitFor(()=>{expect(document.querySelector('[data-modal-confirm-view]').hidden).toBe(false);});
  document.querySelector('[data-credential-discard]').click();
  await vi.waitFor(()=>{expect(dialog()).toBeNull();});
  expect(fetchCalls.filter(c=>c.method==="POST").length).toBe(0);
 });
 it("cancelar sem alterações fecha direto, sem confirmação",async()=>{
  await boot();
  await openNew();
  document.querySelector('[data-credential-cancel]').click();
  await vi.waitFor(()=>{expect(dialog()).toBeNull();});
  expect(fetchCalls.filter(c=>c.method==="POST").length).toBe(0);
 });
 it("Gerar e cadastrar abre o assistido com resumo e emissão; segredo vazio é erro inline sem envio",async()=>{
  await boot();
  document.querySelector('[data-credential-assist="'+repoRead.id+'"]').click();
  await vi.waitFor(()=>{expect(dialog()).not.toBeNull();});
  expect(dialog().querySelector("#credential-dialog-title").textContent).toBe("Cadastro assistido");
  expect(dialog().querySelector(".credential-quick-summary")).not.toBeNull();
  expect(dialog().querySelector(".credential-issuance")).not.toBeNull();
  expect(dialog().querySelector('input[name="secret"]')).not.toBeNull();
  const before=fetchCalls.filter(c=>c.method==="POST").length;
  document.querySelector('[data-credential-submit="secret"]').click();
  await vi.waitFor(()=>{expect(document.querySelector("#error-secret")).not.toBeNull();});
  expect(dialog()).not.toBeNull();
  expect(fetchCalls.filter(c=>c.method==="POST").length).toBe(before);
 });
 it("Verificar status relê o catálogo e mostra o estado junto à linha, sem tratar como vazio",async()=>{
  await boot();
  document.querySelector('[data-credential-verify="'+pendingRecord.id+'"]').click();
  await vi.waitFor(()=>{expect(document.querySelector('[data-row-feedback="'+pendingRecord.id+'"]').textContent).toContain("Estado verificado:");});
  expect(document.querySelector('[data-row-feedback="'+pendingRecord.id+'"]').textContent).toContain("Aguardando gravação no OpenBao");
 });
 it("segundo envio enquanto salva é bloqueado: só um POST de metadados",async()=>{
  await boot();
  let resolveSave;
  const origRoute=routeFetch;
  globalThis.fetch=vi.fn((url,init={})=>{
   if(String(url).includes("/api/v1/credentials")&&init.method==="POST"&&!String(url).includes("/store")){
    fetchCalls.push({href:String(url),method:"POST"});
    return new Promise(res=>{resolveSave=()=>res({ok:true,json:async()=>({item:{...JSON.parse(init.body),id:"new-record-id",vaultState:"not_stored",vaultVersion:0},action:"created"})});});
   }
   return origRoute(url,init);
  });
  await openNew();
  document.querySelector('input[name="name"]').value="Token Duplo Envio";
  const form=document.querySelector('[data-credential-form]');
  form.dispatchEvent(new window.Event("submit",{bubbles:true,cancelable:true}));
  form.dispatchEvent(new window.Event("submit",{bubbles:true,cancelable:true}));
  await vi.waitFor(()=>{expect(fetchCalls.filter(c=>c.method==="POST"&&c.href.includes("/api/v1/credentials")&&!c.href.includes("/store")).length).toBe(1);});
  resolveSave();
  await vi.waitFor(()=>{expect(dialog()).toBeNull();});
 });
 it("cofre indisponível: assistido abre sem campo de segredo e com submit desabilitado",async()=>{
  document.body.innerHTML='<main id="app" class="central-main"></main>';
  catalogState.items=[withGuidance(repoRead)];
  fetchCalls=[];
  vi.resetModules();
  globalThis.fetch=vi.fn(async()=>({ok:true,json:async()=>catalogWith(catalogState.items,gatesOff)}));
  await import("../src/main.ts");
  await vi.waitFor(()=>{expect(document.querySelector('[data-credential-assist="'+repoRead.id+'"]')).not.toBeNull();});
  document.querySelector('[data-credential-assist="'+repoRead.id+'"]').click();
  await vi.waitFor(()=>{expect(dialog()).not.toBeNull();});
  expect(dialog().querySelector('input[name="secret"]')).toBeNull();
  expect(document.querySelector('[data-credential-submit="secret"]').disabled).toBe(true);
  expect(dialog().textContent).toContain("A gravação de segredos está desabilitada. Não cole o token.");
 });
 it("editar não pré-preenche o segredo",async()=>{
  await boot();
  document.querySelector('[data-credential-edit="'+repoRead.id+'"]').click();
  await vi.waitFor(()=>{expect(dialog()).not.toBeNull();});
  const secret=dialog().querySelector('input[name="secret"]');
  expect(secret).not.toBeNull();
  expect(secret.value).toBe("");
 });
});
