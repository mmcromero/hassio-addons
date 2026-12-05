import '@mmcromero/ds-tokens/css';
import '@mmcromero/ds-components/styles.css';
import '@mmcromero/ds-components';
import './styles.css';
import './central.css';
import {getCredentialCatalog,saveCredential,storeCredential,setCredentialStatus as updateCredentialStatusApi,type CredentialCatalog,type CredentialRecord,type CredentialInput,type CredentialStatus,type Project} from './api/client';
import {credentialCatalogPage,type CredentialFilter} from './credential-catalog';
import {metadataMcpAction,createOpenBaoClientIdentity,configureOpenBaoConnection,type OpenBaoClientIdentity} from './api/client';
const main=document.querySelector<HTMLElement>('#app')!;
const contextProjectId=null;
let credentialsSnapshot: CredentialCatalog | null = null;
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


function projects():Project[]{return [...new Set((credentialsSnapshot?.items||[]).flatMap(item=>item.projectIds))].map(id=>({id,name:id,domain:'',summary:'',repositories:[]}));}
async function loadCredentials() {
  const requestVersion = ++credentialsRequestVersion;
  credentialsLoading = true;
  credentialsError = null;
  render();
  try {
    const result = await getCredentialCatalog(undefined);
    if (requestVersion === credentialsRequestVersion) credentialsSnapshot = result;
  } catch (error) {
    if (requestVersion === credentialsRequestVersion) {
      credentialsError = error instanceof Error ? error.message : 'Falha ao consultar o catálogo de credenciais';
    }
  } finally {
    if (requestVersion === credentialsRequestVersion) {
      credentialsLoading = false;
      render();
    }
  }
}

async function saveCredentialForm(form: HTMLFormElement) {
  if (credentialsSaving) return;
  const data = new FormData(form);
  const consumers = String(data.get('consumers') || '').split(/\r?\n/).map(value => value.trim()).filter(Boolean);
  const input: CredentialInput = {
    id: String(data.get('id') || ''),
    name: String(data.get('name') || ''),
    type: String(data.get('type') || 'password') as CredentialInput['type'],
    credentialFormat: String(data.get('credentialFormat') || ''),
    provider: String(data.get('provider') || ''),
    service: String(data.get('service') || ''),
    purpose: String(data.get('purpose') || ''),
    account: String(data.get('account') || ''),
    scope: String(data.get('scope') || ''),
    projectIds: [...new Set([...data.getAll('projectIds').map(value => String(value)),...String(data.get('projectIdsExtra')||'').split(',').map(v=>v.trim())].filter(Boolean))],
    consumers,
    environment: String(data.get('environment') || ''),
    configLocation: String(data.get('configLocation') || ''),
    vaultItemName: String(data.get('vaultItemName') || credentialsDraft?.vaultItemName || ''),
    vaultItemId: String(data.get('vaultItemId') || credentialsDraft?.vaultItemId || ''),
    expiresAt: String(data.get('expiresAt') || ''),
    status: String(data.get('status') || 'active') as CredentialStatus,
    responsible: String(data.get('responsible') || ''),
    rotationMethod: String(data.get('rotationMethod') || ''),
    revokeUrl: String(data.get('revokeUrl') || ''),
    notes: String(data.get('notes') || '')
  };
  const secretInput = form.querySelector<HTMLInputElement>('[name="secret"]');
  let secret = String(data.get('secret') || '');
  const timestamp = new Date().toISOString();
  credentialsDraft = {
    ...input,
    id: input.id || '',
    createdAt: credentialsDraft?.createdAt || timestamp,
    updatedAt: timestamp
  } as CredentialRecord;
  credentialsSaving = true;
  credentialsFormOpen = true;
  credentialsError = null;
  credentialsMessage = null;
  render();
  try {
    if (secret) {
      // Resolve the catalogue ID before sending a value, so retrying this form
      // reconciles the same record even if the response from the Central is lost.
      if (!input.id) {
        const {item} = await saveCredential(input);
        input.id = item.id;
        credentialsDraft = item;
      }
      const result = await storeCredential(input, secret);
      credentialsMessage = 'Credencial cadastrada e segredo armazenado no OpenBao (versão ' + result.vault.version + '). O valor não será exibido.';
    } else {
      const result = await saveCredential(input);
      credentialsMessage = result.action === 'created'
        ? 'Metadados cadastrados. O segredo ainda não foi armazenado no OpenBao.'
        : 'Metadados da credencial atualizados.';
    }
    credentialsDraft = null;
    credentialsFormOpen = false;
    credentialsQuickPreset = null;
    try {
      credentialsSnapshot = await getCredentialCatalog(undefined);
    } catch {
      credentialsSnapshot = null;
      credentialsError = 'Metadados salvos, mas a atualização da lista falhou. Use Atualizar catálogo.';
    }
  } catch (error) {
    credentialsError = error instanceof Error ? error.message : 'Falha ao salvar metadados da credencial';
  } finally {
    secret = '';
    if (secretInput) secretInput.value = '';
    credentialsSaving = false;
    render();
  }
}

async function changeCredentialStatus(id: string, status: CredentialStatus) {
  credentialsLoading = true;
  credentialsError = null;
  credentialsMessage = null;
  render();
  try {
    await updateCredentialStatusApi(id, status);
    credentialsMessage = 'Situação atualizada somente no catálogo. Nenhuma ação de rotação ou revogação foi executada no provedor.';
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
  }
}


async function prepareOpenBaoIdentity(){
 if(openBaoIdentityLoading)return;
 openBaoIdentityLoading=true;openBaoIdentityError=null;render();
 try{const result=await createOpenBaoClientIdentity();openBaoIdentity=result.identity;await loadCredentials();}
 catch(error){openBaoIdentityError=error instanceof Error?error.message:"Não foi possível preparar a identidade mTLS.";}
 finally{openBaoIdentityLoading=false;render();}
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
  const instructions=document.createElement("p");instructions.textContent="Depois de cadastrar este certificado no painel owner-only do OpenBao, copie o certificado público do servidor OpenBao e cole abaixo. O endereço interno é fixo e validado: https://45c28620-openbao:18447.";panel.append(instructions);
  const connectionForm=document.createElement("form");connectionForm.className="openbao-connection-form";
  const serverLabel=document.createElement("label");serverLabel.textContent="Certificado público do servidor OpenBao";
  const serverField=document.createElement("textarea");serverField.rows=7;serverField.required=true;serverField.maxLength=8192;serverField.setAttribute("aria-label","Certificado público do servidor OpenBao");serverLabel.append(serverField);connectionForm.append(serverLabel);
  const configure=document.createElement("button");configure.type="submit";configure.className="btn primary";configure.disabled=openBaoConnectionLoading||openBaoConnectionConfigured;configure.textContent=openBaoConnectionLoading?"Configurando…":openBaoConnectionConfigured?"Conexão configurada":"Configurar conexão mTLS";connectionForm.append(configure);
  connectionForm.addEventListener("submit",async event=>{event.preventDefault();if(!serverField.value.trim())return;openBaoConnectionLoading=true;openBaoConnectionError=null;render();try{const result=await configureOpenBaoConnection(serverField.value);openBaoConnectionConfigured=result.configured;openBaoConnectionFingerprint=result.serverFingerprint;await loadCredentials();}catch(error){openBaoConnectionError=error instanceof Error?error.message:"Não foi possível configurar a conexão mTLS.";}finally{openBaoConnectionLoading=false;render();}});
  panel.append(connectionForm);
  if(openBaoConnectionError){const error=document.createElement("p");error.setAttribute("role","alert");error.textContent=openBaoConnectionError;panel.append(error);}
  if(openBaoConnectionConfigured){const state=document.createElement("p");state.textContent="Conexão configurada. Fingerprint do servidor: "+openBaoConnectionFingerprint+". Registre o certificado público da Central no OpenBao e depois atualize o inventário para testar a leitura.";panel.append(state);}
 }
 return panel;
}
let metadataPairingCode="";
let metadataPairingUntil=0;
let metadataMcpNotice="";
function renderMetadataMcpPanel():HTMLElement{
 const panel=document.createElement("section");panel.className="credential-identity-panel";
 const title=document.createElement("h2");title.textContent="Cadastro assistido por IA";panel.append(title);
 const status=credentialsSnapshot?.metadataMcp;
 const messages:Record<string,string>={TAILNET_LOGIN_REQUIRED:"Autorize o nó dedicado no Tailscale.",TAILNET_APPROVAL_REQUIRED:"O nó dedicado aguarda aprovação no Tailscale.",TAILNET_READY_PRIVATE:"Nó dedicado conectado; entrada pública desativada.",TAILNET_PREREQUISITES_MISSING:"O nó aguarda MagicDNS, HTTPS ou permissão de Funnel.",TAILNET_STARTING:"Preparando conexão dedicada.",FUNNEL_UNCONFIRMED:"Não foi possível confirmar a entrada HTTPS."};
 const info=document.createElement("p");info.textContent=!status?.configured?(messages[status?.tunnelState||""]||"Conexão MCP ainda não configurada. Os cadastros existentes continuam disponíveis."):status.connected?"Assistente autorizado a preparar metadados.":"MCP configurado; conexão do assistente pendente.";panel.append(info);
 if(!status?.configured){if(status?.loginURL&&/^https:\/\/login\.tailscale\.com\/a\/[A-Za-z0-9_-]{6,128}$/.test(status.loginURL)){const link=document.createElement("a");link.className="btn";link.href=status.loginURL;link.target="_blank";link.rel="noopener noreferrer";link.textContent="Autorizar conexão Tailscale";panel.append(link);}return panel;}
 const endpoint=document.createElement("p");endpoint.textContent="Endereço MCP: "+status.endpoint;panel.append(endpoint);
 const response=document.createElement("p");response.setAttribute("role","status");
 if(metadataPairingUntil>Date.now()&&metadataPairingCode){response.textContent="Código de uso único (10 minutos): "+metadataPairingCode;}else{metadataPairingCode="";response.textContent=metadataMcpNotice;}
 for(const [action,label] of [["pair","Gerar código de conexão"],["revoke","Revogar conexão"]] as const){
  const button=document.createElement("button");button.type="button";button.className="btn";button.textContent=label;button.addEventListener("click",async()=>{
   if(action==="revoke"&&!window.confirm("Revogar a conexão do assistente de IA?"))return;
   button.disabled=true;try{const r=await metadataMcpAction(action);metadataPairingCode=r.pairingCode||"";metadataPairingUntil=r.pairingCode?Date.now()+600000:0;metadataMcpNotice=r.pairingCode?"":"Conexão revogada.";await loadCredentials();}catch{response.textContent="Não foi possível confirmar a operação.";}finally{button.disabled=false;}
  });panel.append(button);
 }
 panel.append(response);return panel;
}
function render(){
 main.innerHTML=credentialCatalogPage({catalog:credentialsSnapshot,projects:projects(),contextProjectId,filter:credentialsFilter,draft:credentialsDraft,formOpen:credentialsFormOpen,loading:credentialsLoading,error:credentialsError,message:credentialsMessage,saving:credentialsSaving,quickMode:credentialsQuickPreset!==null});
 const page=main.querySelector<HTMLElement>(".credential-page");if(page){const panel=renderOpenBaoIdentityPanel();const intro=page.querySelector(".intro");if(intro?.nextSibling)page.insertBefore(panel,intro.nextSibling);else page.prepend(panel);}
 const assisted=main.querySelector<HTMLElement>(".credential-presets");if(assisted)assisted.after(renderMetadataMcpPanel());
 const diagnostic=(credentialsSnapshot?.ownerInventoryStatus as {code?:string;stage?:string;remoteStatus?:number}|undefined);
 if(diagnostic?.code){const notice=document.createElement('p');notice.setAttribute('role','status');notice.textContent='Diagnóstico do cofre: '+diagnostic.code+(diagnostic.remoteStatus?' (HTTP '+diagnostic.remoteStatus+')':'');main.prepend(notice);}
   main.querySelector<HTMLElement>('[data-credential-refresh]')?.addEventListener('click', () => void loadCredentials());
  main.querySelectorAll<HTMLButtonElement>('[data-credential-preset]').forEach(button => {
    button.addEventListener('click', () => {
      const presetId=button.dataset.credentialPreset;
      const existing=credentialsSnapshot?.items.find(item=>item.id===presetId);
      if(!presetId||!existing)return;
      credentialsDraft=existing;
      credentialsQuickPreset=presetId;
      credentialsFormOpen=true;
      render();
      main.querySelector<HTMLElement>('.credential-quick-editor')?.scrollIntoView({behavior:'smooth',block:'start'});
    });
  });
  main.querySelector<HTMLElement>('[data-credential-new]')?.addEventListener('click', () => {
    credentialsQuickPreset = null;
    credentialsDraft = null;
    credentialsFormOpen = true;
    render();
    main.querySelector<HTMLElement>('.credential-editor')?.scrollIntoView({behavior:'smooth',block:'start'});
  });
  main.querySelector<HTMLElement>('[data-credential-cancel]')?.addEventListener('click', () => {
    credentialsQuickPreset = null;
    credentialsDraft = null;
    credentialsFormOpen = false;
    render();
  });
  main.querySelector<HTMLDetailsElement>('.credential-editor')?.addEventListener('toggle', event => {
    credentialsFormOpen = (event.currentTarget as HTMLDetailsElement).open;
  });
  const credentialForm = main.querySelector<HTMLFormElement>('[data-credential-form]');
  credentialForm?.addEventListener('submit', event => {
    event.preventDefault();
    void saveCredentialForm(credentialForm);
  });
  main.querySelectorAll<HTMLButtonElement>('[data-credential-edit]').forEach(button => {
    button.addEventListener('click', () => {
      const item = credentialsSnapshot?.items.find(entry => entry.id === button.dataset.credentialEdit);
      if (!item) return;
      credentialsQuickPreset = null;
      credentialsDraft = item;
      credentialsFormOpen = true;
      render();
      main.querySelector<HTMLElement>('.credential-editor')?.scrollIntoView({behavior:'smooth',block:'start'});
    });
  });
  main.querySelectorAll<HTMLButtonElement>('[data-credential-status]').forEach(button => {
    button.addEventListener('click', () => {
      const id = button.dataset.credentialId;
      const status = button.dataset.credentialStatus as CredentialStatus | undefined;
      if (id && status) void changeCredentialStatus(id,status);
    });
  });
  const credentialFilterForm = main.querySelector<HTMLFormElement>('[data-credential-filter]');
  credentialFilterForm?.addEventListener('submit', event => {
    event.preventDefault();
    const data = new FormData(credentialFilterForm);
    credentialsFilter = {q:String(data.get('q')||''),status:String(data.get('status')||''),type:String(data.get('type')||'')};
    if (!credentialsFormOpen) render();
  });


 if(credentialsLoading||credentialsError||credentialsSnapshot?.openBaoVerification?.state!=="verified"||credentialsSnapshot?.ownerInventoryStatus?.write_enabled!==true){main.querySelectorAll<HTMLButtonElement>('[data-credential-preset],.credential-quick-editor button[type="submit"]').forEach(b=>b.disabled=true);}
 if(credentialsLoading||credentialsSaving||credentialsSnapshot?.centralMetadataWritesEnabled!==true){main.querySelectorAll<HTMLButtonElement>('[data-credential-new],[data-credential-preset],[data-credential-edit],[data-credential-status],[data-credential-form] button[type="submit"]').forEach(b=>b.disabled=true);const note=document.createElement('p');note.setAttribute('role','status');note.textContent='Alterações no catálogo estão pausadas durante a migração. A consulta permanece disponível.';main.prepend(note);}
}
render();void loadCredentials();
function refreshWhenIdle(){if(document.visibilityState==="visible"&&!credentialsFormOpen&&!credentialsLoading&&!credentialsSaving&&!openBaoIdentityLoading&&!openBaoConnectionLoading&&!(metadataPairingCode&&metadataPairingUntil>Date.now())&&!document.activeElement?.matches("input,textarea,select,button"))void loadCredentials();}
window.addEventListener("focus",refreshWhenIdle);
window.setInterval(refreshWhenIdle,60000);
