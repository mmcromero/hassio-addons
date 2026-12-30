import '@mmcromero/ds-tokens/css';
import '@mmcromero/ds-components/styles.css';
import '@mmcromero/ds-components';
import './styles.css';
import './central.css';
import {createCredentialAccessDetail} from './credential-access-detail';
import {createAccessRequestsPanel} from './access-requests';
import {createCredentialDeliveryPanel} from './credential-delivery';
import {createSharedCatalog} from './shared-catalog';
import {createAppAccessPanel} from './app-access';
import {OPENBAO_PANEL_PATH,vaultSummary} from "./vault-summary.mjs";
import {accessNoticeMarkup} from '../server/access-notice.mjs';
import {getCredentialCatalog,saveCredential,storeCredential,deleteCredential,setCredentialStatus as updateCredentialStatusApi,type CredentialCatalog,type CredentialRecord,type CredentialInput,type CredentialStatus,type Project} from './api/client';
import {credentialCatalogPage,vaultStateLabel,type CredentialFilter,type CredentialModalMode,type CredentialRowFeedback,type CredentialFieldError} from './credential-catalog';
import {createOpenBaoClientIdentity,configureOpenBaoConnection,type OpenBaoClientIdentity} from './api/client';
const main=document.querySelector<HTMLElement>('#app')!;
const contextProjectId=null;
let credentialsSnapshot: CredentialCatalog | null = null;
const appAccessPanel=createAppAccessPanel(()=>credentialsSnapshot?.ownerInventoryItems??[]);
const sharedCatalog=createSharedCatalog();
const credentialDeliveryPanel=createCredentialDeliveryPanel();
const accessRequestsPanel=createAccessRequestsPanel(async text=>{await loadCredentials();announceLive(text);});
let credentialsLoading = false;
let credentialsRequestVersion = 0;
let credentialsError: string | null = null;
let credentialsMessage: string | null = null;
let credentialsSaving = false;
let credentialsDraft: CredentialRecord | null = null;
let credentialsFormOpen = false;
let credentialsQuickPreset: string | null = null;
let credentialsFilter: CredentialFilter = { q: '', status: '', type: '' };
let openBaoIdentity:OpenBaoClientIdentity|null=null;
let openBaoIdentityLoading=false;
let openBaoIdentityError:string|null=null;
let openBaoConnectionLoading=false;
let openBaoConnectionConfigured=false;
let openBaoConnectionError:string|null=null;
let openBaoConnectionFingerprint:string|null=null;
// Estado do modal único (Issue #3): modo, acionador para retorno de foco,
// baseline do rascunho para a confirmação de descarte, feedback da linha
// e o rascunho em edição (preserva o digitado entre re-renders; o valor
// secreto nunca é guardado em estado).
let credentialsModalMode:CredentialModalMode|null=null;
let credentialsModalTrigger:{kind:"new"|"edit"|"preset"|"assist"|"consult"|"verify",id?:string}|null=null;
let credentialsModalBaseline:Record<string,string>|null=null;
let credentialsModalScrollY=0;
let credentialsWorkingDraft:CredentialRecord|null=null;
let credentialsFormErrors:CredentialFieldError[]=[];
let credentialsSecretAttempted=false;
let credentialsSecretFilled=false;
let credentialsRowFeedback:CredentialRowFeedback|null=null;
let credentialsValidityDays="";
let credentialsDaysResult:string|null=null;
let credentialsVerifyingId:string|null=null;
let modalFocusSelector:string|null=null;
let liveRegion:HTMLElement|null=null;
type CentralView="catalogo"|"solicitacoes"|"acessos"|"cofre"|"atividade";
const views:Record<CentralView,string>={catalogo:"Credenciais",solicitacoes:"Solicitações",acessos:"Acessos",cofre:"Cofre",atividade:"Atividade"};
let activeView:CentralView=Object.hasOwn(views,location.hash.slice(1))?location.hash.slice(1) as CentralView:"catalogo";
let navigation:HTMLElement|null=null;
let navigationOpen=false;
let refreshAvailable=false;
let backgroundRead=false;
let contextualCredential:CredentialRecord|null=null;
function ensureNavigation(){
 if(navigation?.isConnected)return;
 navigation=document.querySelector("#central-navigation");
 if(!navigation){navigation=document.createElement("nav");navigation.id="central-navigation";navigation.className="central-navigation";navigation.setAttribute("aria-label","Navegação principal");main.before(navigation);}
 navigation.innerHTML='<button type="button" class="btn central-menu-toggle" aria-expanded="false" aria-controls="central-menu">Menu · <span data-current-view></span></button><div id="central-menu" class="central-menu">'+Object.entries(views).map(([id,label])=>'<button type="button" data-central-nav="'+id+'">'+label+(id==="solicitacoes"?'<span class="central-request-count" aria-label="Pendentes">0</span>':'')+'</button>').join("")+'<button class="btn central-refresh" type="button" data-central-refresh>Atualizar</button><p class="central-refresh-status" role="status" aria-live="polite"></p></div>';
 navigation.querySelector(".central-menu-toggle")?.addEventListener("click",()=>{navigationOpen=!navigationOpen;syncNavigation();});
 navigation.addEventListener("keydown",e=>{if(e.key==="Escape"&&navigationOpen){navigationOpen=false;syncNavigation();navigation?.querySelector<HTMLElement>(".central-menu-toggle")?.focus();}});
 navigation.querySelectorAll<HTMLButtonElement>("[data-central-nav]").forEach(button=>button.addEventListener("click",()=>{
  contextualCredential=null; switchView(button.dataset.centralNav as CentralView,true);
 }));
 navigation.querySelector("[data-central-refresh]")?.addEventListener("click",()=>{if(!credentialsFormOpen&&!accessRequestsPanel.editing())void loadCredentials();});
 const header=document.querySelector<HTMLElement>(".central-header");
 if(header&&typeof ResizeObserver!=="undefined")new ResizeObserver(()=>document.documentElement.style.setProperty("--central-header-height",header.offsetHeight+"px")).observe(header);
}
function pendingCount(catalog:CredentialCatalog|null){
 if(!catalog)return 0;
 const requested=new Set((catalog.accessRequests||[]).map(r=>r.item?.id));
 return (catalog.accessRequests||[]).length+catalog.items.filter(item=>!requested.has(item.id)&&!["revoked","compromised"].includes(item.status)&&item.vaultState!=="stored").length;
}
function syncNavigation(count=pendingCount(credentialsSnapshot)){
 if(!navigation)return;
 navigation.dataset.open=String(navigationOpen);
 navigation.querySelector(".central-menu-toggle")?.setAttribute("aria-expanded",String(navigationOpen));
 const current=navigation.querySelector("[data-current-view]");if(current)current.textContent=views[activeView];
 navigation.querySelectorAll<HTMLElement>("[data-central-nav]").forEach(b=>{if(b.dataset.centralNav===activeView)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");});
 const badge=navigation.querySelector(".central-request-count");if(badge)badge.textContent=String(count);
 const status=navigation.querySelector(".central-refresh-status");if(status)status.textContent=credentialsLoading?"Atualizando…":refreshAvailable?"Há alterações. Atualize quando quiser.":"";
}
function showView(){
 main.querySelectorAll<HTMLElement>("[data-central-view]").forEach(panel=>{panel.hidden=panel.dataset.centralView!==activeView;});
 syncNavigation();
}
function renderContextualAccess(){
 const host=main.querySelector<HTMLElement>("[data-contextual-access]");
 if(!host)return;
 host.replaceChildren();
 sharedCatalog.hidden=credentialDeliveryPanel.hidden=!!contextualCredential;
 if(contextualCredential)host.append(createCredentialAccessDetail(contextualCredential,()=>{contextualCredential=null;switchView("catalogo",true);}));
}
function switchView(view:CentralView,focus=false){
 if(credentialsFormOpen||accessRequestsPanel.editing()||document.querySelector("dialog[open]"))return;
 activeView=view;navigationOpen=false;
 if(location.hash!=="#"+view)history.replaceState(null,"","#"+view);
 showView();
 if(view==="acessos")renderContextualAccess();
 if(focus){window.scrollTo(0,0);main.querySelector<HTMLElement>('[data-central-view="'+view+'"] h2')?.setAttribute("tabindex","-1");main.querySelector<HTMLElement>('[data-central-view="'+view+'"] h2')?.focus({preventScroll:true});}
}



function projects():Project[]{return [...new Set((credentialsSnapshot?.items||[]).flatMap(item=>item.projectIds))].map(id=>({id,name:id,domain:'',summary:'',repositories:[]}));}

// Lê os metadados do formulário do modal a partir do DOM. O valor secreto
// NÃO é incluído aqui: quem envia lê o campo diretamente no submit, e
// quem preserva o rascunho registra apenas se havia algo digitado.
function readCredentialInput(form:HTMLFormElement){
 const data=new FormData(form);
 const consumers=String(data.get('consumers')||'').split(/\r?\n/).map(value=>value.trim()).filter(Boolean);
 const formIssuanceSteps=data.getAll('issuanceSteps').map(value=>String(value)).filter(Boolean);
 const input:CredentialInput={
  id:String(data.get('id')||''),
  name:String(data.get('name')||''),
  type:String(data.get('type')||'password') as CredentialInput['type'],
  credentialFormat:String(data.get('credentialFormat')||''),
  provider:String(data.get('provider')||''),
  service:String(data.get('service')||''),
  purpose:String(data.get('purpose')||''),
  account:String(data.get('account')||''),
  scope:String(data.get('scope')||''),
  projectIds:[...new Set([...data.getAll('projectIds').map(value=>String(value)),...String(data.get('projectIdsExtra')||'').split(',').map(v=>v.trim())].filter(Boolean))],
  consumers,
  environment:String(data.get('environment')||''),
  configLocation:String(data.get('configLocation')||''),
  vaultItemName:String(data.get('vaultItemName')||credentialsDraft?.vaultItemName||''),
  vaultItemId:String(data.get('vaultItemId')||credentialsDraft?.vaultItemId||''),
  expiresAt:String(data.get('expiresAt')||''),
  status:String(data.get('status')||'active') as CredentialStatus,
  responsible:String(data.get('responsible')||''),
  rotationMethod:String(data.get('rotationMethod')||''),
  revokeUrl:String(data.get('revokeUrl')||''),
  notes:String(data.get('notes')||''),
  issuanceUrl:String(data.get('issuanceUrl')||credentialsDraft?.issuanceUrl||''),
  issuanceSteps:formIssuanceSteps.length?formIssuanceSteps:(credentialsDraft?.issuanceSteps||[])
 };
 const secretInput=form.querySelector<HTMLInputElement>('[name="secret"]');
 return {input,secretFilled:!!(secretInput&&secretInput.value)};
}
function serializeModalForm(form:HTMLFormElement):Record<string,string>{
 const data=new FormData(form);
 const out:Record<string,string>={};
 const multi:Record<string,string[]>={};
 for(const [key,value] of data.entries()){
  if(key==="secret")continue;
  (multi[key]=multi[key]||[]).push(String(value));
 }
 for(const [key,values] of Object.entries(multi))out[key]=values.join("\n");
 const secretInput=form.querySelector<HTMLInputElement>('[name="secret"]');
 out.__secretFilled=secretInput&&secretInput.value?"1":"0";
 return out;
}
function isModalDirty(){
 const dialog=main.querySelector('[data-credential-dialog]');
 const form=dialog?.querySelector<HTMLFormElement>('[data-credential-form]');
 if(!form||!credentialsModalBaseline)return false;
 return JSON.stringify(serializeModalForm(form))!==JSON.stringify(credentialsModalBaseline);
}
function captureWorkingDraft(){
 const form=main.querySelector<HTMLFormElement>('[data-credential-form]');
 if(!form||!credentialsFormOpen)return;
 const {input,secretFilled}=readCredentialInput(form);
 credentialsSecretFilled=secretFilled;
 const timestamp=new Date().toISOString();
 credentialsWorkingDraft={
  ...input,
  id:input.id||'',
  issuanceGuidance:credentialsWorkingDraft?.issuanceGuidance||credentialsDraft?.issuanceGuidance,
  createdAt:credentialsWorkingDraft?.createdAt||credentialsDraft?.createdAt||timestamp,
  updatedAt:timestamp
 } as CredentialRecord;
}
function localISODate(d:Date){
 const p=(x:number)=>String(x).padStart(2,"0");
 return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate());
}
function formatShortDate(iso:string){
 return new Intl.DateTimeFormat("pt-BR",{dateStyle:"short"}).format(new Date(iso+"T12:00:00"));
}
// Prazo em dias → data aceita pelo contrato (expiresAt continua sendo a
// data enviada; o campo de dias é só um auxiliar e não altera o contrato).
function computeDaysResult(days:string):string|null{
 const n=Number(days);
 if(!days||!Number.isInteger(n)||n<1||n>366)return null;
 const d=new Date();d.setDate(d.getDate()+n);
 return "Validade resultante: "+formatShortDate(localISODate(d))+" ("+n+" dias a partir de hoje).";
}
function validateModalForm(form:HTMLFormElement):CredentialFieldError[]{
 const errors:CredentialFieldError[]=[];
 const name=form.querySelector<HTMLInputElement>('[name="name"]');
 if(name&&!name.value.trim())errors.push({field:"name",message:"Informe o nome do registro."});
 const secret=form.querySelector<HTMLInputElement>('[name="secret"]');
 if(secret&&!secret.disabled&&secret.required&&!secret.value)errors.push({field:"secret",message:"Insira o valor secreto."});
 const days=form.querySelector<HTMLInputElement>('[data-validity-days]');
 if(days&&days.value){const n=Number(days.value);if(!Number.isInteger(n)||n<1||n>366)errors.push({field:"validityDays",message:"Informe um prazo de 1 a 366 dias."});}
 return errors;
}
function showDialog(dialog:HTMLDialogElement){
 if(dialog.open)return;
 if(typeof dialog.showModal==="function"){try{dialog.showModal();return;}catch{/* cai para o atributo open */}}
 dialog.setAttribute("open","");
}
function clearModalState(){
 credentialsFormOpen=false;credentialsModalMode=null;credentialsModalTrigger=null;
 credentialsDraft=null;credentialsWorkingDraft=null;credentialsQuickPreset=null;
 credentialsFormErrors=[];credentialsSecretAttempted=false;credentialsSecretFilled=false;
 credentialsModalBaseline=null;credentialsValidityDays="";credentialsDaysResult=null;
 modalFocusSelector=null;
}
function focusRowTrigger(trigger:{kind:string,id?:string}|null){
 if(!trigger)return;
 let el:HTMLElement|null=null;
 if(trigger.kind==="new")el=main.querySelector('[data-credential-new]');
 else if(trigger.id){
  if(trigger.kind==="edit")el=main.querySelector('[data-credential-edit="'+trigger.id+'"]');
  else if(trigger.kind==="assist")el=main.querySelector('[data-credential-assist="'+trigger.id+'"]')||main.querySelector('[data-credential-preset="'+trigger.id+'"]');
  else if(trigger.kind==="preset")el=main.querySelector('[data-credential-preset="'+trigger.id+'"]')||main.querySelector('[data-credential-assist="'+trigger.id+'"]');
  else if(trigger.kind==="consult")el=main.querySelector('[data-credential-consult="'+trigger.id+'"]');
  else if(trigger.kind==="verify")el=main.querySelector('[data-credential-verify="'+trigger.id+'"]');
 }
 (el||main.querySelector('[data-credential-new]'))?.focus();
}
function restoreModalReturnFocus(trigger:{kind:string,id?:string}|null,scrollY:number){
 window.scrollTo(0,scrollY);
 focusRowTrigger(trigger);
}
function ensureLiveRegion(){
 if(liveRegion?.isConnected)return liveRegion;
 liveRegion=document.querySelector('#credential-live-status');
 if(!liveRegion){
  liveRegion=document.createElement("p");
  liveRegion.id="credential-live-status";
  liveRegion.className="credential-visually-hidden";
  liveRegion.setAttribute("role","status");
  document.body.append(liveRegion);
 }
 return liveRegion;
}
// Anúncio educado (polite) do resultado, em região viva persistente fora
// do diálogo e fora do innerHTML reconstruído; o atraso evita colisão com
// o anúncio do foco restaurado (DS-STD-FEEDBACK §4.5).
function announceLive(text:string){
 const region=ensureLiveRegion();
 region.textContent="";
 window.setTimeout(()=>{region.textContent=text;},400);
}
function showConfirmView(){
 const dialog=main.querySelector('[data-credential-dialog]');
 if(!dialog)return;
 const formView=dialog.querySelector('[data-modal-form-view]');
 const confirmView=dialog.querySelector('[data-modal-confirm-view]');
 const title=dialog.querySelector('#credential-dialog-title');
 if(!formView||!confirmView||!title)return;
 formView.setAttribute("hidden","");
 confirmView.removeAttribute("hidden");
 title.textContent="Descartar alterações?";
 confirmView.querySelector<HTMLButtonElement>('[data-credential-keep-editing]')?.focus();
}
function hideConfirmView(){
 const dialog=main.querySelector('[data-credential-dialog]');
 if(!dialog)return;
 const formView=dialog.querySelector('[data-modal-form-view]');
 const confirmView=dialog.querySelector('[data-modal-confirm-view]');
 const title=dialog.querySelector<HTMLElement>('#credential-dialog-title');
 if(!formView||!confirmView||!title)return;
 confirmView.setAttribute("hidden","");
 formView.removeAttribute("hidden");
 title.textContent=title.dataset.modalTitle||title.textContent||"";
 title.focus();
}
function closeDialogElement(dialog:HTMLDialogElement){
 if(typeof dialog.close==="function")dialog.close();
 else dialog.removeAttribute("open");
 // Ambientes sem evento close (ex.: DOM simulado): garantir o tratamento
 // quando o diálogo já não está aberto.
 if(!dialog.open)handleDialogClosed();
}
function requestModalClose(){
 const dialog=main.querySelector<HTMLDialogElement>('[data-credential-dialog]');
 if(!dialog||credentialsSaving)return;
 if(isModalDirty()){showConfirmView();return;}
 closeDialogElement(dialog);
}
// Ponto único de limpeza após fechamento iniciado pelo usuário (X, Escape
// limpo, clique no backdrop limpo, Cancelar limpo ou Descartar confirmado).
// Idempotente: um segundo disparo (evento close assíncrono) não re-renderiza.
function handleDialogClosed(){
 if(!credentialsFormOpen&&!credentialsModalMode)return;
 const trigger=credentialsModalTrigger;
 const scrollY=credentialsModalScrollY;
 clearModalState();
 render();
 restoreModalReturnFocus(trigger,scrollY);
}
function openModal(mode:CredentialModalMode,record:CredentialRecord|null,trigger:{kind:"new"|"edit"|"preset"|"assist"|"consult",id?:string}){
 credentialsModalMode=mode;
 credentialsModalTrigger=trigger;
 credentialsModalScrollY=window.scrollY;
 credentialsDraft=record;
 credentialsWorkingDraft=null;
 credentialsQuickPreset=mode==="assisted"&&record?record.id:null;
 credentialsFormOpen=true;
 credentialsFormErrors=[];
 credentialsSecretAttempted=false;
 credentialsModalBaseline=null;
 credentialsValidityDays="";
 credentialsDaysResult=null;
 modalFocusSelector=null;
 render();
}
function syncDialog(activeFieldName:string|null){
 const dialog=main.querySelector<HTMLDialogElement>('[data-credential-dialog]');
 if(!dialog||!credentialsFormOpen)return;
 showDialog(dialog);
 const form=dialog.querySelector<HTMLFormElement>('[data-credential-form]');
 if(form&&credentialsModalBaseline===null)credentialsModalBaseline=serializeModalForm(form);
 let target:HTMLElement|null=null;
 if(modalFocusSelector){target=dialog.querySelector<HTMLElement>(modalFocusSelector);modalFocusSelector=null;}
 else if(activeFieldName){target=dialog.querySelector<HTMLElement>('[name="'+activeFieldName+'"]');}
 if(!target)target=dialog.querySelector<HTMLElement>('#credential-dialog-title');
 target?.focus();
}
async function loadCredentials() {
  const requestVersion = ++credentialsRequestVersion;
  credentialsLoading = true;
  credentialsError = null;
  if(!credentialsSnapshot)render();else syncNavigation();
  try {
    const result = await getCredentialCatalog(undefined);
    if (requestVersion === credentialsRequestVersion) credentialsSnapshot = result;
  } catch (error) {
    if (requestVersion === credentialsRequestVersion) {
      credentialsError = error instanceof Error ? error.message : 'Falha ao consultar o catálogo de credenciais';
    }
  } finally {
    if (requestVersion === credentialsRequestVersion) {
      credentialsLoading = false;refreshAvailable=false;
      render();
    }
  }
}

async function saveCredentialForm(form: HTMLFormElement) {
  if (credentialsSaving) return;
  // Validação inline antes de enviar: o erro fica no diálogo (resumo +
  // campo), sem fechar e sem perder o digitado.
  const validationErrors = validateModalForm(form);
  if (validationErrors.length) {
    credentialsFormErrors = validationErrors;
    captureWorkingDraft();
    modalFocusSelector = '[name="' + validationErrors[0].field + '"]';
    render();
    return;
  }
  credentialsFormErrors = [];
  const {input,secretFilled}=readCredentialInput(form);
  const data = new FormData(form);
  const secretInput = form.querySelector<HTMLInputElement>('[name="secret"]');
  let secret = String(data.get('secret') || '');
  credentialsSecretFilled = secretFilled;
  const timestamp = new Date().toISOString();
  const submittedRecord = {
    ...input,
    id: input.id || '',
    issuanceGuidance: credentialsDraft?.issuanceGuidance,
    createdAt: credentialsDraft?.createdAt || timestamp,
    updatedAt: timestamp
  } as CredentialRecord;
  credentialsDraft = submittedRecord;
  credentialsWorkingDraft = submittedRecord;
  credentialsSaving = true;
  credentialsFormOpen = true;
  credentialsError = null;
  credentialsMessage = null;
  credentialsSecretAttempted = false;
  render();
  let savedId: string | null = null;
  let savedOk = false;
  try {
    if (secret) {
      // Resolve the catalogue ID before sending a value, so retrying this form
      // reconciles the same record even if the response from the Central is lost.
      if (!input.id) {
        const {item} = await saveCredential(input);
        input.id = item.id;
        credentialsDraft = item;
        credentialsWorkingDraft = item;
      }
      const result = await storeCredential(input, secret);
      credentialsMessage = 'Credencial cadastrada e segredo armazenado no OpenBao (versão ' + result.vault.version + '). O valor não será exibido.';
      savedId = input.id;
    } else {
      const result = await saveCredential(input);
      credentialsMessage = result.action === 'created'
        ? 'Metadados cadastrados. O segredo ainda não foi armazenado no OpenBao.'
        : 'Metadados da credencial atualizados.';
      savedId = result.item.id;
    }
    savedOk = true;
    // A renderização do sucesso precisa ver saving=false, senão o gate de
    // escrita desabilita os botões da página (e o foco não volta ao
    // acionador, pois botão desabilitado não recebe foco).
    credentialsSaving = false;
    const trigger = credentialsModalTrigger;
    const scrollY = credentialsModalScrollY;
    const successMessage = credentialsMessage;
    clearModalState();
    if (savedId && successMessage) credentialsRowFeedback = {id: savedId, text: successMessage, variant: "success"};
    try {
      credentialsSnapshot = await getCredentialCatalog(undefined);
    } catch {
      credentialsSnapshot = null;
      credentialsError = 'Metadados salvos, mas a atualização da lista falhou. Use Atualizar catálogo.';
    }
    render();
    restoreModalReturnFocus(trigger, scrollY);
    if (successMessage) announceLive(successMessage);
  } catch (error) {
    credentialsError = error instanceof Error ? error.message : 'Falha ao salvar metadados da credencial';
    // O segredo digitado não é preservado entre re-renders; avisar no diálogo.
    credentialsSecretAttempted = credentialsSecretFilled;
    modalFocusSelector = '[data-dialog-error]';
  } finally {
    secret = '';
    if (secretInput) secretInput.value = '';
    credentialsSaving = false;
    if (!savedOk) render();
  }
}

async function confirmEmptyRequest(item:CredentialRecord):Promise<boolean>{
 const dialog=document.createElement("dialog");dialog.className="ds-dialog-native credential-dialog";dialog.setAttribute("aria-label","Cancelar solicitação");
 const header=document.createElement("header");header.className="ds-dialog-header";
 const title=document.createElement("h2");title.textContent="Cancelar solicitação?";header.append(title);
 const body=document.createElement("div");body.className="ds-dialog-body";
 const text=document.createElement("p");text.textContent="Cancelar “"+item.name+"” remove somente o cadastro vazio. Nenhum valor no cofre será apagado.";body.append(text);
 const footer=document.createElement("footer");footer.className="ds-dialog-footer";
 const cancel=document.createElement("button");cancel.type="button";cancel.className="btn";cancel.textContent="Manter";
 const ok=document.createElement("button");ok.type="button";ok.className="btn primary";ok.textContent="Cancelar solicitação";footer.append(cancel,ok);
 dialog.append(header,body,footer);main.append(dialog);
 return new Promise(resolve=>{let accepted=false;dialog.addEventListener("close",()=>{dialog.remove();resolve(accepted);},{once:true});cancel.onclick=()=>dialog.close();ok.onclick=()=>{accepted=true;dialog.close();};dialog.showModal();cancel.focus();});
}
async function removeCredentialRecord(id:string){
  if(credentialsLoading||credentialsSaving)return;
  const item=credentialsSnapshot?.items.find(x=>x.id===id);
  if(!item||!await confirmEmptyRequest(item))return;
  credentialsLoading=true;credentialsError=null;credentialsMessage=null;credentialsRowFeedback=null;render();
  try{
    await deleteCredential(id);
    credentialsMessage='Cadastro excluído.';
    try{credentialsSnapshot=await getCredentialCatalog(undefined);}catch{credentialsSnapshot=null;credentialsError='Cadastro excluído; atualize o catálogo.';}
  }catch(error){credentialsError=error instanceof Error?error.message:'Falha ao excluir cadastro.';}
  finally{credentialsLoading=false;render();if(credentialsMessage)announceLive(credentialsMessage);}
}
async function changeCredentialStatus(id: string, status: CredentialStatus) {
  credentialsLoading = true;
  credentialsError = null;
  credentialsMessage = null;
  credentialsRowFeedback = null;
  render();
  try {
    await updateCredentialStatusApi(id, status);
    credentialsMessage = 'Situação atualizada somente no catálogo. Nenhuma ação de rotação ou revogação foi executada no provedor.';
    credentialsRowFeedback = {id, text: credentialsMessage, variant: "success"};
    try {
      credentialsSnapshot = await getCredentialCatalog(undefined);
    } catch {
      credentialsSnapshot = null;
      credentialsError = 'Situação salva, mas a atualização da lista falhou. Use Atualizar catálogo.';
    }
  } catch (error) {
    credentialsError = error instanceof Error ? error.message : 'Falha ao atualizar a situação da credencial';
  } finally {
    credentialsLoading = false;
    render();
    if (credentialsRowFeedback) {
      focusRowTrigger({kind: "edit", id});
      announceLive(credentialsRowFeedback.text);
    }
  }
}

// "Verificar status" relê o catálogo e mostra o estado do cofre junto à
// linha, sem tratar o registro como vazio quando a gravação não confirmou.
async function verifyCredentialStatus(id: string) {
  if (credentialsVerifyingId) return;
  credentialsVerifyingId = id;
  credentialsRowFeedback = {id, text: "Verificando estado no cofre…", variant: "info"};
  render();
  try {
    await loadCredentials();
  } finally {
    credentialsVerifyingId = null;
  }
  const fresh = credentialsSnapshot?.items.find(item => item.id === id);
  credentialsRowFeedback = fresh
    ? {id, text: "Estado verificado: " + vaultStateLabel(fresh) + ".", variant: "info"}
    : {id, text: "Estado verificado: registro não encontrado no catálogo atualizado.", variant: "error"};
  render();
  focusRowTrigger({kind: "verify", id});
  announceLive(credentialsRowFeedback.text);
}


async function prepareOpenBaoIdentity(){
 if(openBaoIdentityLoading)return;
 openBaoIdentityLoading=true;openBaoIdentityError=null;render();
 try{const result=await createOpenBaoClientIdentity();openBaoIdentity=result.identity;await loadCredentials();}
 catch(error){openBaoIdentityError=error instanceof Error?error.message:"Não foi possível preparar a identidade mTLS.";}
 finally{openBaoIdentityLoading=false;render();}
}
function renderVaultSummary(detailsOpen:boolean):HTMLElement{
 const panel=document.createElement("section");panel.className="credential-identity-panel credential-vault-summary";panel.setAttribute("aria-labelledby","credential-vault-title");
 const status=document.createElement("div");status.setAttribute("role","status");
 const tag=document.createElement("p");tag.className="eyebrow";tag.textContent="COFRE";
 const title=document.createElement("h2");title.id="credential-vault-title";
 const description=document.createElement("p");
 const view=vaultSummary(credentialsSnapshot?.ownerInventoryStatus,credentialsSnapshot?.openBaoVerification,{loading:credentialsLoading,checked:Boolean(credentialsSnapshot),failed:Boolean(credentialsError)});
 panel.dataset.vaultTone=view.tone;title.textContent=view.title;description.textContent=view.description;status.append(tag,title,description);panel.append(status);
 if(view.showLink){
  const link=document.createElement("a");link.href=OPENBAO_PANEL_PATH;link.target="_top";link.className="btn primary";link.textContent="Abrir cofre";panel.append(link);
 }
 const details=document.createElement("details");details.className="credential-vault-details";details.open=detailsOpen;
 const summary=document.createElement("summary");summary.textContent="Detalhes da conexão";
 details.append(summary,renderOpenBaoIdentityPanel());
 const risk=credentialsSnapshot?.ownerInventoryStatus?.risk_state;
 if(view.tone==="success"&&risk==="SWAP_DETECTED"){
  const warning=document.createElement("p");warning.textContent="O host está usando swap. O cadastro manual continua disponível, mas credenciais em memória podem ir para o disco.";details.append(warning);
 }else if(view.tone==="success"&&(risk==="MONITOR_UNAVAILABLE"||risk==="MONITOR_STALE")){
  const warning=document.createElement("p");warning.textContent="O monitor de memória não está atualizado. O cadastro manual continua disponível.";details.append(warning);
 }
 const diagnostic=credentialsSnapshot?.ownerInventoryStatus;
 if(diagnostic?.code){
  const note=document.createElement("p");note.className="repo-detail";note.textContent="Diagnóstico: "+diagnostic.code+(diagnostic.remoteStatus?" (HTTP "+diagnostic.remoteStatus+")":"");details.append(note);
 }
 panel.append(details);return panel;
}
function renderOpenBaoIdentityPanel():HTMLElement{
 const panel=document.createElement("section");panel.className="credential-identity-panel";
 const heading=document.createElement("div");heading.innerHTML='<p class="eyebrow">INTEGRAÇÃO COM O COFRE</p><h2>Identidade mTLS da Central</h2><p>A Central terá certificado próprio. A chave privada permanece no volume deste add-on; somente o certificado público será apresentado ao OpenBao para confiança.</p>';
 panel.append(heading);
 const description=heading.querySelector("p:last-child");
 if(description)description.textContent="Verificação da identidade persistida e da conexão autenticada com o OpenBao.";
 const verification=credentialsSnapshot?.openBaoVerification;
 const state=credentialsLoading?"checking":credentialsError?"unknown":verification?.state||"unknown";
 const states:Record<string,string>={checking:"Verificando identidade e conexão…",verified:"Identidade mTLS válida. Conexão autenticada com o OpenBao confirmada.",identity_missing:"Identidade mTLS ainda não criada.",identity_invalid:"Identidade mTLS inválida ou incompleta. Não gere outra identidade.",configuration_missing:"Identidade existente. Falta configurar a confiança do servidor OpenBao.",configuration_invalid:"Configuração mTLS inválida. Não substitua certificados.",connection_failed:"Identidade local válida, mas a conexão autenticada com o OpenBao não foi confirmada.",unknown:"Não foi possível confirmar o estado mTLS."};
 const status=document.createElement("p");status.setAttribute("role","status");status.textContent=states[state]||states.unknown;status.style.fontWeight="600";if(state==="verified")status.style.color="var(--ds-color-success, #166534)";panel.append(status);
 if(!credentialsLoading&&!credentialsError&&verification?.checkedAt){const checked=document.createElement("p");checked.className="repo-detail";checked.textContent="Última verificação: "+new Date(verification.checkedAt).toLocaleString("pt-BR");panel.append(checked);}
 if(state==="verified"&&verification?.expiresAt){const validity=document.createElement("p");validity.className="repo-detail";validity.textContent="Certificado da Central válido até "+new Date(verification.expiresAt).toLocaleDateString("pt-BR")+". "+(credentialsSnapshot?.ownerInventoryStatus?.write_enabled?"Cadastro de segredos habilitado.":"Cadastro de segredos bloqueado.");panel.append(validity);}
 const refresh=document.createElement("button");refresh.type="button";refresh.className="btn";refresh.textContent="Verificar conexão mTLS";refresh.disabled=credentialsLoading||credentialsSaving||credentialsFormOpen||openBaoIdentityLoading||openBaoConnectionLoading;refresh.addEventListener("click",()=>void loadCredentials());panel.append(refresh);
 if(state!=="identity_missing"&&state!=="configuration_missing")return panel;
 const action=document.createElement("button");action.type="button";action.className="btn primary";action.disabled=openBaoIdentityLoading;action.textContent=openBaoIdentityLoading?"Preparando…":openBaoIdentity||state==="configuration_missing"?"Consultar certificado público":"Gerar identidade mTLS própria";action.addEventListener("click",()=>void prepareOpenBaoIdentity());panel.append(action);
 if(openBaoIdentityError){const error=document.createElement("p");error.className="credential-form-warning";error.setAttribute("role","alert");error.textContent=openBaoIdentityError;panel.append(error);}
 if(openBaoIdentity){
  const facts=document.createElement("p");facts.className="repo-detail";facts.textContent="Fingerprint SHA-256: "+openBaoIdentity.fingerprint+" · Validade até "+openBaoIdentity.expiresAt;panel.append(facts);
  const label=document.createElement("label");label.textContent="Certificado público (não contém a chave privada)";const field=document.createElement("textarea");field.readOnly=true;field.rows=7;field.value=openBaoIdentity.certificate;field.setAttribute("aria-label","Certificado público mTLS da Central");label.append(field);panel.append(label);
  const copy=document.createElement("button");copy.type="button";copy.className="btn";copy.textContent="Copiar certificado público";copy.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(openBaoIdentity!.certificate);copy.textContent="Certificado copiado";}catch{field.focus();field.select();copy.textContent="Selecione e copie o certificado";}});panel.append(copy);
  const instructions=document.createElement("p");instructions.textContent="Abra o cofre e use “Configuração do cofre” para cadastrar este certificado público. Depois copie o certificado público do OpenBao e cole abaixo.";panel.append(instructions);
  const connectionForm=document.createElement("form");connectionForm.className="openbao-connection-form";
  const serverLabel=document.createElement("label");serverLabel.textContent="Certificado público do servidor OpenBao";
  const serverField=document.createElement("textarea");serverField.rows=7;serverField.required=true;serverField.maxLength=8192;serverField.setAttribute("aria-label","Certificado público do servidor OpenBao");serverLabel.append(serverField);connectionForm.append(serverLabel);
  const configure=document.createElement("button");configure.type="submit";configure.className="btn primary";configure.disabled=openBaoConnectionLoading||openBaoConnectionConfigured;configure.textContent=openBaoConnectionLoading?"Configurando…":openBaoConnectionConfigured?"Conexão configurada":"Configurar conexão mTLS";connectionForm.append(configure);
  connectionForm.addEventListener("submit",async event=>{event.preventDefault();if(!serverField.value.trim())return;openBaoConnectionLoading=true;openBaoConnectionError=null;render();try{const result=await configureOpenBaoConnection(serverField.value);openBaoConnectionConfigured=result.configured;openBaoConnectionFingerprint=result.serverFingerprint;await loadCredentials();}catch(error){openBaoConnectionError=error instanceof Error?error.message:"Não foi possível configurar a conexão mTLS.";}finally{openBaoConnectionLoading=false;render();}});
  panel.append(connectionForm);
  if(openBaoConnectionError){const error=document.createElement("p");error.setAttribute("role","alert");error.textContent=openBaoConnectionError;panel.append(error);}
  if(openBaoConnectionConfigured){const state=document.createElement("p");state.textContent="Certificado do servidor salvo. Impressão digital: "+openBaoConnectionFingerprint+". Depois de cadastrar o certificado público da Central no OpenBao, use “Verificar conexão mTLS”.";panel.append(state);}
 }
 return panel;
}
function renderMetadataMcpPanel():HTMLElement{
 const panel=document.createElement("section");panel.className="credential-identity-panel";
 const title=document.createElement("h2");title.textContent="Cadastro assistido por IA";panel.append(title);
 const status=credentialsSnapshot?.metadataMcp;
 const messages:Record<string,string>={
   MCP_STDIO_QUALIFICATION_READY:"Servidor MCP local qualificado. O túnel dedicado ainda não foi ativado.",
   MCP_TUNNEL_DISABLED:"Conexão MCP desativada.",MCP_TUNNEL_ID_REQUIRED:"Informe o ID do túnel dedicado nas configurações deste aplicativo.",
   MCP_TUNNEL_CREDENTIAL_MISSING:"Arquivo /config/tunnel-api-key não encontrado.",
   MCP_TUNNEL_CREDENTIAL_SOURCE_SYMLINK:"O caminho /config/tunnel-api-key é um link simbólico; é necessário um arquivo regular.",
   MCP_TUNNEL_CREDENTIAL_SOURCE_NOT_REGULAR:"O caminho /config/tunnel-api-key não aponta para um arquivo regular.",
   MCP_TUNNEL_CREDENTIAL_SOURCE_OWNER_INVALID:"O arquivo de origem não pertence ao root.",
   MCP_TUNNEL_CREDENTIAL_SOURCE_PERMISSIONS_INVALID:"Permissões da origem inválidas. São aceitos somente 0600 ou 0400.",
   MCP_TUNNEL_CREDENTIAL_SOURCE_SIZE_INVALID:"O arquivo de origem está vazio ou excede 4096 bytes.",
   MCP_TUNNEL_CREDENTIAL_SOURCE_READ_FAILED:"Não foi possível inspecionar o arquivo de origem.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_CLEAR_FAILED:"Não foi possível limpar a cópia anterior da credencial.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_NOT_REGULAR:"O destino da cópia não é um arquivo regular.",
   MCP_TUNNEL_CREDENTIAL_COPY_FAILED:"Falha ao copiar a credencial para o armazenamento privado.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_OWNER_FAILED:"Não foi possível atribuir a cópia ao usuário interno da Central.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_PERMISSIONS_FAILED:"Não foi possível aplicar permissão 0600 à cópia privada.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_MISSING:"A cópia privada não foi encontrada após a preparação.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_READ_FAILED:"Não foi possível validar a cópia privada.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_SYMLINK:"A cópia privada foi identificada como link simbólico e foi rejeitada.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_OWNER_INVALID:"A cópia privada não pertence ao usuário interno da Central.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_PERMISSIONS_INVALID:"A cópia privada não está com permissão 0600.",
   MCP_TUNNEL_CREDENTIAL_DESTINATION_SIZE_INVALID:"O tamanho da cópia privada não corresponde ao arquivo de origem.",
   MCP_TUNNEL_CREDENTIAL_CONFIGURATION_INVALID:"A configuração interna da preparação da credencial está incompleta.",
   MCP_TUNNEL_CREDENTIAL_PREPARATION_FAILED:"Falha inesperada ao preparar a credencial. Consulte o log sanitizado.",
   MCP_TUNNEL_INTERNAL_TOKEN_INVALID:"Não foi possível preparar a comunicação interna do MCP.",
   MCP_TUNNEL_STARTING:"Iniciando o OpenAI Secure MCP Tunnel.",
   MCP_TUNNEL_CONTROL_PLANE_READY:"A OpenAI aceitou a credencial e entregou os metadados do túnel; aguardando disponibilidade do servidor MCP.",
   MCP_TUNNEL_READY:"Túnel ativo. Ferramentas MCP disponíveis para descoberta no ChatGPT.",
   MCP_TUNNEL_REQUEST_RECEIVED:"Túnel ativo; o ChatGPT já enviou uma solicitação.",
   MCP_TUNNEL_CONTROL_PLANE_AUTH_REJECTED:"O control plane recusou a autenticação. O arquivo local passou pela validação; verificar API key e Service Account no projeto OpenAI.",
   MCP_TUNNEL_CONTROL_PLANE_ACCESS_DENIED:"O control plane recusou a operação por autorização/permissão. Conferir escopo Tunnels Read/Use e o projeto do túnel.",
   MCP_TUNNEL_NOT_FOUND:"O control plane não encontrou o Tunnel ID informado. Conferir se ele pertence ao projeto configurado.",
   MCP_TUNNEL_CONTROL_PLANE_RATE_LIMITED:"O control plane aplicou limite de requisições.",
   MCP_TUNNEL_CONTROL_PLANE_UNAVAILABLE:"O cliente não conseguiu alcançar o control plane. Verificar conectividade, DNS e disponibilidade.",
   MCP_TUNNEL_CLIENT_ERROR:"O cliente do túnel registrou um erro. Consulte o log sanitizado do aplicativo.",
   MCP_TUNNEL_CLIENT_WARNING:"O cliente do túnel registrou um aviso. Consulte o log sanitizado do aplicativo.",
   MCP_TUNNEL_BINARY_UNAVAILABLE:"Cliente OpenAI Secure MCP Tunnel não encontrado no pacote.",
   MCP_TUNNEL_PROCESS_ERROR:"Falha ao iniciar o cliente do túnel. Consulte os logs do aplicativo.",
   MCP_TUNNEL_PROCESS_EXITED:"O cliente do túnel foi encerrado. Consulte os logs do aplicativo.",
   MCP_TUNNEL_MODE_INVALID:"Modo de transporte MCP inválido."
  };
  const info=document.createElement("p");info.setAttribute("role","status");info.textContent=messages[status?.tunnelState||""]||"Estado do MCP ainda não disponível.";panel.append(info);
  const credentialMessages:Record<string,string>={prepared:"Credencial runtime: arquivo original aceito e cópia privada preparada. A autenticação na OpenAI ainda não foi testada.",validated:"Credencial runtime: arquivo e cópia local validados. A aceitação pela OpenAI depende da resposta do control plane.",missing:"Credencial runtime: arquivo /config/tunnel-api-key ausente.",source_symlink:"Credencial runtime: a origem é um link simbólico; use um arquivo regular.",source_not_regular:"Credencial runtime: a origem não é um arquivo regular.",source_owner_invalid:"Credencial runtime: o proprietário do arquivo de origem não é root.",source_permissions_invalid:"Credencial runtime: a origem precisa ter permissão 0600 ou 0400.",source_size_invalid:"Credencial runtime: a origem está vazia ou excede 4096 bytes.",source_read_failed:"Credencial runtime: não foi possível ler os metadados da origem.",destination_clear_failed:"Credencial runtime: não foi possível remover a cópia anterior.",destination_not_regular:"Credencial runtime: o destino da cópia não é um arquivo regular.",copy_failed:"Credencial runtime: a cópia para /data/central falhou.",destination_owner_failed:"Credencial runtime: não foi possível atribuir a cópia ao usuário central.",destination_permissions_failed:"Credencial runtime: não foi possível aplicar 0600 à cópia.",destination_missing:"Credencial runtime: a cópia privada não foi encontrada.",destination_read_failed:"Credencial runtime: não foi possível validar a cópia privada.",destination_symlink:"Credencial runtime: a cópia privada é um link simbólico.",destination_owner_invalid:"Credencial runtime: a cópia não pertence ao usuário central.",destination_permissions_invalid:"Credencial runtime: a cópia não está em 0600.",destination_size_invalid:"Credencial runtime: o tamanho da cópia não confere.",configuration_invalid:"Credencial runtime: configuração interna incompleta.",preparation_failed:"Credencial runtime: falha inesperada na preparação."};
  if(status?.credentialState){const credential=document.createElement("p");credential.setAttribute("role","status");credential.textContent=credentialMessages[status.credentialState]||"Credencial runtime: "+status.credentialState;panel.append(credential);}
  if(status?.clientErrorCode){const diagnostic=document.createElement("p");diagnostic.className="repo-detail";diagnostic.textContent="Código do cliente: "+status.clientErrorCode;panel.append(diagnostic);}
  const tools=document.createElement("p");tools.textContent="O agente prepara o pedido com credential_prepare e acompanha com credential_request_status. Nenhuma ferramenta acessa valores secretos nem libera acesso.";panel.append(tools);
 if(status?.tunnelId){const id=document.createElement("p");id.textContent="Tunnel ID: "+status.tunnelId;panel.append(id);}
 const native=status?.universal;
 if(native){const line=document.createElement("p");line.setAttribute("role","status");line.textContent="MCP Universal (rede privada): "+(native.connected?"conectado":native.ready?"disponível; aguardando consulta":native.mode==="qualification"?"desativado":native.tunnelState==="MCP_NATIVE_CREDENTIAL_REQUIRED"?"credencial técnica não provisionada":"indisponível");panel.append(line);}
 return panel;
}
function bindRecordActions(root:ParentNode){
  root.querySelectorAll<HTMLButtonElement>('[data-credential-preset]').forEach(button => {
    button.addEventListener('click', () => {
      const presetId=button.dataset.credentialPreset;
      const existing=credentialsSnapshot?.items.find(item=>item.id===presetId);
      if(!presetId||!existing)return;
      openModal("assisted",existing,{kind:"preset",id:presetId});
    });
  });
  root.querySelector<HTMLElement>('[data-credential-new]')?.addEventListener('click', () => {
    openModal("new",null,{kind:"new"});
  });
  root.querySelectorAll<HTMLButtonElement>('[data-credential-assist]').forEach(button => {
    button.addEventListener('click', () => {
      const item=credentialsSnapshot?.items.find(entry=>entry.id===button.dataset.credentialAssist);
      if(!item)return;
      openModal("assisted",item,{kind:"assist",id:item.id});
    });
  });
  root.querySelectorAll<HTMLButtonElement>('[data-credential-consult]').forEach(button => {
    button.addEventListener('click', () => {
      const item=credentialsSnapshot?.items.find(entry=>entry.id===button.dataset.credentialConsult);
      if(!item)return;
      openModal("consult",item,{kind:"consult",id:item.id});
    });
  });
  root.querySelectorAll<HTMLButtonElement>('[data-credential-verify]').forEach(button => {
    button.addEventListener('click', () => {
      const id=button.dataset.credentialVerify;
      if(id)void verifyCredentialStatus(id);
    });
  });
  root.querySelectorAll<HTMLButtonElement>('[data-credential-feedback-dismiss]').forEach(button => {
    button.addEventListener('click', () => {
      const id=button.dataset.credentialFeedbackDismiss;
      credentialsRowFeedback=null;
      render();
      if(id)focusRowTrigger({kind:"edit",id});
    });
  });
  root.querySelectorAll<HTMLButtonElement>('[data-credential-edit]').forEach(button => {
    button.addEventListener('click', () => {
      const item = credentialsSnapshot?.items.find(entry => entry.id === button.dataset.credentialEdit);
      if (!item) return;
      openModal("edit",item,{kind:"edit",id:item.id});
    });
  });
  root.querySelectorAll<HTMLButtonElement>('[data-credential-access]').forEach(button=>button.addEventListener("click",()=>{
   const item=credentialsSnapshot?.items.find(x=>x.id===button.dataset.credentialAccess);if(!item)return;
   contextualCredential=item;switchView("acessos",true);
  }));
  root.querySelectorAll<HTMLButtonElement>('[data-credential-delete],[data-credential-cancel-request]').forEach(button=>{button.addEventListener('click',()=>{const id=button.dataset.credentialDelete||button.dataset.credentialCancelRequest;if(id)void removeCredentialRecord(id);});});
   root.querySelectorAll<HTMLButtonElement>('[data-credential-status]').forEach(button => {
    button.addEventListener('click', () => {
      const id = button.dataset.credentialId;
      const status = button.dataset.credentialStatus as CredentialStatus | undefined;
      if (id && status) void changeCredentialStatus(id,status);
    });
  });
}
function render(){
 // Antes de reconstruir o DOM, preservar o rascunho em edição e o campo
 // com foco, para restaurar ambos depois (o diálogo é recriado).
 const vaultDetailsOpen=main.querySelector<HTMLDetailsElement>(".credential-vault-details")?.open===true;
 const metadataDetailsOpen=main.querySelector<HTMLDetailsElement>("[data-credential-mcp-details]")?.open===true;
 const activeField=document.activeElement instanceof HTMLElement
  ?(document.activeElement.getAttribute("name")||null):null;
 captureWorkingDraft();
 main.innerHTML=credentialCatalogPage({catalog:credentialsSnapshot,projects:projects(),contextProjectId,filter:credentialsFilter,draft:credentialsWorkingDraft||credentialsDraft,formOpen:credentialsFormOpen,loading:credentialsLoading,error:credentialsError,message:credentialsMessage,saving:credentialsSaving,quickMode:credentialsQuickPreset!==null,modalMode:credentialsModalMode??undefined,rowFeedback:credentialsRowFeedback,formErrors:credentialsFormErrors,validityDays:credentialsValidityDays,daysResult:credentialsDaysResult,secretAttempted:credentialsSecretAttempted,verifyingId:credentialsVerifyingId});
 const vault=main.querySelector<HTMLElement>('[data-central-view="cofre"]');
 if(vault){vault.append(renderVaultSummary(vaultDetailsOpen),appAccessPanel);const diagnostic=document.createElement("details");diagnostic.className="credential-vault-details";diagnostic.open=metadataDetailsOpen;diagnostic.dataset.credentialMcpDetails="true";const heading=document.createElement("summary");heading.textContent="Detalhes do cadastro assistido";diagnostic.append(heading,renderMetadataMcpPanel());vault.append(diagnostic);}
 const requests=main.querySelector<HTMLElement>('[data-central-view="solicitacoes"]');
 if(requests){accessRequestsPanel.update(credentialsSnapshot?.accessRequests??[]);requests.querySelector(".intro")?.after(accessRequestsPanel.element);}
 const accesses=main.querySelector<HTMLElement>('[data-central-view="acessos"]');
 if(accesses)accesses.append(sharedCatalog,credentialDeliveryPanel);
 ensureNavigation();
 showView();
 if(activeView==="acessos")renderContextualAccess();
 ensureLiveRegion();
   main.querySelector<HTMLElement>('[data-credential-refresh]')?.addEventListener('click', () => void loadCredentials());
  bindRecordActions(main);
  // Ciclo de vida do diálogo: Escape (cancel), clique no backdrop, X,
  // Cancelar, confirmação de descarte, envio, validade em dias e foco.
  const dialog=main.querySelector<HTMLDialogElement>('[data-credential-dialog]');
  if(dialog){
    dialog.addEventListener('cancel',event=>{
      if(credentialsSaving||isModalDirty()){event.preventDefault();if(!credentialsSaving)showConfirmView();}
    });
    dialog.addEventListener('close',()=>{handleDialogClosed();});
    dialog.addEventListener('click',event=>{
      if(event.target!==dialog||credentialsSaving)return;
      if(isModalDirty()){showConfirmView();return;}
      closeDialogElement(dialog);
    });
    dialog.querySelector('[data-credential-close]')?.addEventListener('click',()=>{requestModalClose();});
    dialog.querySelector('[data-credential-cancel]')?.addEventListener('click',()=>{requestModalClose();});
    dialog.querySelector('[data-credential-keep-editing]')?.addEventListener('click',()=>{hideConfirmView();});
    dialog.querySelector('[data-credential-discard]')?.addEventListener('click',()=>{closeDialogElement(dialog);});
    dialog.querySelectorAll('[data-error-target]').forEach(link=>{
      link.addEventListener('click',()=>{
        const field=dialog.querySelector<HTMLElement>('[name="'+(link as HTMLElement).dataset.errorTarget+'"]');
        field?.focus();
      });
    });
    const credentialForm=dialog.querySelector<HTMLFormElement>('[data-credential-form]');
    credentialForm?.addEventListener('submit',event=>{
      event.preventDefault();
      void saveCredentialForm(credentialForm);
    });
    // Limpar o erro do campo ao corrigi-lo, sem re-render (o diálogo vivo).
    credentialForm?.addEventListener('input',event=>{
      const target=event.target instanceof HTMLElement?event.target:null;
      if(!target)return;
      const field=target.getAttribute("name");
      if(!field)return;
      dialog.querySelector('#error-'+field)?.remove();
      target.removeAttribute("aria-invalid");
      target.removeAttribute("aria-describedby");
      dialog.querySelector('[data-error-target="'+field+'"]')?.closest("li")?.remove();
      if(!dialog.querySelector('[data-error-summary] li'))dialog.querySelector('[data-error-summary]')?.remove();
      credentialsFormErrors=credentialsFormErrors.filter(issue=>issue.field!==field);
    });
    const daysInput=dialog.querySelector<HTMLInputElement>('[data-validity-days]');
    const dateInput=dialog.querySelector<HTMLInputElement>('input[name="expiresAt"]');
    const daysResult=dialog.querySelector('[data-validity-result]');
    daysInput?.addEventListener('input',()=>{
      credentialsValidityDays=daysInput.value;
      credentialsDaysResult=computeDaysResult(daysInput.value);
      if(daysResult)daysResult.textContent=credentialsDaysResult||"";
      const n=Number(daysInput.value);
      if(dateInput&&Number.isInteger(n)&&n>=1&&n<=366){
        const d=new Date();d.setDate(d.getDate()+n);
        dateInput.value=localISODate(d);
      }
    });
    dateInput?.addEventListener('change',()=>{
      if(!daysInput||!daysInput.value)return;
      daysInput.value="";
      credentialsValidityDays="";
      credentialsDaysResult=null;
      if(daysResult)daysResult.textContent="";
    });
  }
  const credentialFilterForm = main.querySelector<HTMLFormElement>('[data-credential-filter]');
  credentialFilterForm?.addEventListener('submit', event => {
    event.preventDefault();
    const data = new FormData(credentialFilterForm);
    credentialsFilter = {q:String(data.get('q')||''),status:String(data.get('status')||''),type:String(data.get('type')||'')};
    if (!credentialsFormOpen) render();
  });


 // A verificação do OpenBao e o gate de escrita no cofre bloqueiam somente
 // o envio do segredo no formulário rápido; Abrir cadastro permanece
 // habilitado para que a orientação de emissão seja consultada sem o cofre.
 if(credentialsLoading||credentialsError||credentialsSnapshot?.openBaoVerification?.state!=="verified"||credentialsSnapshot?.ownerInventoryStatus?.write_enabled!==true){main.querySelectorAll<HTMLButtonElement>('[data-credential-submit="secret"]').forEach(b=>b.disabled=true);}
 // O gate de escrita de metadados não desabilita Abrir cadastro (a emissão
 // não precisa do cofre); o botão só pausa durante carregamento/salvamento.
 if(credentialsLoading||credentialsSaving){main.querySelectorAll<HTMLButtonElement>('[data-credential-preset]').forEach(b=>b.disabled=true);}
 if(credentialsLoading||credentialsSaving||credentialsSnapshot?.centralMetadataWritesEnabled!==true){main.querySelectorAll<HTMLButtonElement>('[data-credential-new],[data-credential-edit],[data-credential-delete],[data-credential-cancel-request],[data-credential-status],[data-credential-submit="metadata"],[data-credential-submit="secret"]').forEach(b=>b.disabled=true);const note=document.createElement('p');note.setAttribute('role','status');note.textContent='Alterações no catálogo estão pausadas durante a migração. A consulta permanece disponível.';main.prepend(note);}
 syncDialog(activeField);
}
function updateKeyedRows(current:HTMLElement,next:HTMLElement){
 const existing=new Map([...current.children].map(el=>[(el as HTMLElement).dataset.rowKey,el as HTMLElement]));
 const wanted=new Set([...next.children].map(el=>(el as HTMLElement).dataset.rowKey));
 for(const [key,el] of existing)if(!wanted.has(key))el.remove();
 let previous:HTMLElement|null=null;
 for(const fresh of [...next.children] as HTMLElement[]){
  const key=fresh.dataset.rowKey;const old=existing.get(key);
  let currentNode=old;
  if(old){const oldCopy=old.cloneNode(true) as HTMLElement;oldCopy.querySelectorAll("details[open]").forEach(d=>d.removeAttribute("open"));if(!oldCopy.isEqualNode(fresh)){
   const oldOpen=[...old.querySelectorAll<HTMLDetailsElement>("details")].map(d=>d.open);
   fresh.querySelectorAll<HTMLDetailsElement>("details").forEach((d,i)=>d.open=!!oldOpen[i]);
   old.replaceWith(fresh);bindRecordActions(fresh);currentNode=fresh;
  }}else{current.insertBefore(fresh,previous?previous.nextSibling:current.firstChild);bindRecordActions(fresh);currentNode=fresh;}
  if(currentNode&&(previous?previous.nextSibling!==currentNode:current.firstChild!==currentNode))current.insertBefore(currentNode,previous?previous.nextSibling:current.firstChild);
  previous=currentNode||previous;
 }
}
let lastInteraction=0;
for(const event of ["pointerdown","pointermove","keydown","touchstart","scroll"])document.addEventListener(event,()=>{lastInteraction=Date.now();},{passive:true});
function safeToPatch(){return !credentialsFormOpen&&!accessRequestsPanel.editing()&&!document.querySelector("dialog[open]")&&!main.contains(document.activeElement)&&!main.matches(":hover")&&Date.now()-lastInteraction>1500;}
function patchBackground(latest:CredentialCatalog){
 if(!credentialsSnapshot||!safeToPatch())return false;
 if(latest.centralMetadataWritesEnabled!==credentialsSnapshot.centralMetadataWritesEnabled||latest.centralSecretWritesEnabled!==credentialsSnapshot.centralSecretWritesEnabled||latest.ownerInventoryStatus?.write_enabled!==credentialsSnapshot.ownerInventoryStatus?.write_enabled||activeView==="acessos"||activeView==="cofre")return false;
 const detached=document.createElement("div");detached.innerHTML=credentialCatalogPage({catalog:latest,projects:projects(),contextProjectId,filter:credentialsFilter,draft:null,formOpen:false,loading:false,error:null,message:null,saving:false,rowFeedback:credentialsRowFeedback,verifyingId:credentialsVerifyingId});
 const y=window.scrollY;
 for(const selector of [".credential-list","[data-central-view=solicitacoes] .credential-presets:not(.access-requests) .credential-preset-list",".credential-audit"]){
  const target=main.querySelector<HTMLElement>(selector),next=detached.querySelector<HTMLElement>(selector);
  if(target&&next)updateKeyedRows(target,next);
 }
 const currentMetrics=main.querySelector(".credential-metrics"),newMetrics=detached.querySelector(".credential-metrics");
 if(currentMetrics&&newMetrics&&!currentMetrics.isEqualNode(newMetrics))currentMetrics.replaceWith(newMetrics);
 const count=main.querySelector("[data-catalog-count]"),nextCount=detached.querySelector("[data-catalog-count]");if(count&&nextCount&&count.textContent!==nextCount.textContent)count.textContent=nextCount.textContent;
 accessRequestsPanel.update(latest.accessRequests??[]);
 credentialsSnapshot=latest;window.scrollTo(0,y);return true;
}
async function refreshWhenIdle(){
 if(backgroundRead||credentialsLoading||credentialsSaving||credentialsFormOpen||accessRequestsPanel.editing()||document.querySelector("dialog[open]")||document.visibilityState!=="visible")return;
 backgroundRead=true;const version=credentialsRequestVersion;
 try{const latest=await getCredentialCatalog(undefined);if(version!==credentialsRequestVersion||credentialsLoading)return;
  // Compare metadata, request IDs/digests, and audit IDs, not changing probe timestamps.
  const changes=(c:CredentialCatalog|null)=>JSON.stringify([c?.items,c?.accessRequests,c?.audit?.map(e=>e.id)]);
  refreshAvailable=changes(latest)!==changes(credentialsSnapshot);
  if(refreshAvailable&&patchBackground(latest))refreshAvailable=false;
  syncNavigation(pendingCount(latest));
 }catch{/* visual state is left intact; explicit refresh reports failures */}
 finally{backgroundRead=false;}
}
if(window.location.protocol==="http:"){
 // Markup is constant and shared with the no-bundle HTML and the 403 page.
 main.innerHTML=accessNoticeMarkup("http","h2",document.body.dataset.httpsUrl);
}else{
 render();void loadCredentials();
 window.addEventListener("focus",refreshWhenIdle);
 window.setInterval(refreshWhenIdle,60000);
}
