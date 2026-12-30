import type {CredentialCatalog,CredentialRecord,Project} from "./api/client";

export type CredentialFilter={q:string;status:string;type:string};
export type CredentialModalMode="new"|"edit"|"assisted"|"consult";
export type CredentialRowFeedback={id:string;text:string;variant:"success"|"error"|"info"};
export type CredentialFieldError={field:string;message:string};
export type CredentialCatalogPageOptions={
 catalog:CredentialCatalog|null;
 projects:Project[];
 contextProjectId:string|null;
 filter:CredentialFilter;
 draft:CredentialRecord|null;
 formOpen:boolean;
 loading:boolean;
 error:string|null;
 message:string|null;
 saving:boolean;
 quickMode?:boolean;
 modalMode?:CredentialModalMode;
 rowFeedback?:CredentialRowFeedback|null;
 formErrors?:CredentialFieldError[];
 validityDays?:string;
 daysResult?:string|null;
 secretAttempted?:boolean;
 verifyingId?:string|null;
};


const TYPE_LABELS:Record<string,string>={
 password:"Senha de conta",api_token:"Token de API",api_key:"API key",ssh_key:"Chave SSH",
 certificate:"Certificado",license:"Licença / serial",database:"Banco de dados",totp:"MFA / TOTP",other:"Outro"
};
const STATUS_LABELS:Record<string,string>={active:"Ativa",rotating:"Em rotação",compromised:"Comprometida",revoked:"Revogada",unknown:"Desconhecida"};
const esc=(value:unknown)=>String(value??"").replace(/[&<>"']/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]||char));
const dateLabel=(value?:string|null)=>{
 if(!value)return "Não informada";
 const parsed=new Date(value.length===10?value+"T12:00:00":value);
 return Number.isNaN(parsed.getTime())?"Data inválida":new Intl.DateTimeFormat("pt-BR",{dateStyle:"short"}).format(parsed);
};
function statusInfo(item:CredentialRecord){
 if(item.status!=="active")return {label:STATUS_LABELS[item.status]||"Desconhecida",variant:item.status==="revoked"?"neutral":item.status==="compromised"?"danger":item.status==="rotating"?"warning":"neutral"};
 if(item.expiresAt){
  const end=new Date(item.expiresAt+"T23:59:59").getTime();
  const days=Math.ceil((end-Date.now())/86400000);
  if(days<0)return {label:"Expirada",variant:"danger"};
  if(days<=30)return {label:"Vence em breve",variant:"warning"};
 }
 return {label:"Ativa",variant:"success"};
}
// Rótulo do estado do segredo no cofre, compartilhado pela linha do
// inventário e pelo feedback de "Verificar status": nunca trata um estado
// não confirmado como vazio.
export function vaultStateLabel(item:CredentialRecord){
 return item.vaultState==="stored"?"Segredo armazenado no OpenBao (versão "+(item.vaultVersion||1)+")":item.vaultState==="pending"?"Aguardando gravação no OpenBao":item.vaultState==="unconfirmed"?"Gravação não confirmada":"Segredo ainda não armazenado";
}
function selected(value:string,expected:string){return value===expected?" selected":"";}
function issuanceSection(current:CredentialRecord){
 const guidance=current.issuanceGuidance;
 if(!guidance)return "";
 const steps=guidance.steps.map(step=>'<li>'+esc(step)+'</li>').join("");
 const warnings=guidance.warnings.map(warning=>'<p class="credential-form-warning">'+esc(warning)+'</p>').join("");
 // Variante sem pré-preenchimento (classic): avisar ANTES do link que as
 // permissões são selecionadas manualmente no fornecedor — o aviso precisa
 // estar visível antes de o proprietário abrir o GitHub.
 const manualWarning=!guidance.prefilled
  ?'<p class="credential-form-warning">Antes de abrir o GitHub: o link abre o formulário do fornecedor em branco. As permissões são selecionadas manualmente lá — marque somente os scopes indicados abaixo antes de gerar o token.</p>'
  :"";
 return '<section class="credential-issuance"><h3>Emitir credencial no '+esc(guidance.provider)+'</h3>'+
  '<p>Conta: <b>'+esc(guidance.summary.account)+'</b> · Permissões: '+esc(guidance.summary.permissions)+' · Validade: '+esc(guidance.summary.validity)+'.</p>'+
  manualWarning+
  '<a class="btn primary" href="'+esc(guidance.url)+'" target="_blank" rel="noopener noreferrer">'+esc(guidance.buttonLabel)+'</a>'+
  '<ol>'+steps+'</ol>'+warnings+
  '<p class="repo-detail">A emissão acontece no site oficial do fornecedor, em nova aba; este cadastro permanece aberto. A Central não recebe nem gera o valor; cole-o somente no campo Valor secreto. <a href="'+esc(guidance.docsUrl)+'" target="_blank" rel="noopener noreferrer">Documentação oficial</a></p>'+
  '</section>';
}

// Resumo compacto dos metadados pré-preenchidos, reutilizado pelo cadastro
// assistido e pela consulta somente leitura. A validade mostra a data
// quando informada; sem data, mostra a validade da orientação de emissão
// ("90 dias solicitados") quando existir — nunca inventa uma data.
function credentialSummary(current:CredentialRecord){
 const validity=current.expiresAt?dateLabel(current.expiresAt):(current.issuanceGuidance?.summary.validity||"Não informada");
 return '<dl class="credential-quick-summary">'+
  '<div><dt>Credencial</dt><dd>'+esc(current.name)+'</dd></div>'+
  '<div><dt>Formato</dt><dd>'+esc(current.credentialFormat)+'</dd></div>'+
  '<div><dt>Conta</dt><dd>'+esc(current.account)+'</dd></div>'+
  '<div><dt>Serviço</dt><dd>'+esc(current.service)+'</dd></div>'+
  '<div><dt>Ambiente</dt><dd>'+esc(current.environment)+'</dd></div>'+
  '<div><dt>Validade</dt><dd>'+esc(validity)+'</dd></div>'+
  '<div><dt>Local da configuração</dt><dd><code>'+esc(current.configLocation)+'</code></dd></div>'+
  '<div class="credential-quick-wide"><dt>Permissões</dt><dd>'+esc(current.scope)+'</dd></div>'+
  '<div class="credential-quick-wide"><dt>Finalidade</dt><dd>'+esc(current.purpose)+'</dd></div>'+
  '</dl>';
}

function quickCredentialForm({catalog,draft:current,saving,formErrors}:CredentialCatalogPageOptions){
 if(!current)return "";
 const vaultReady=catalog?.centralSecretWritesEnabled===true&&catalog?.ownerInventoryStatus?.state==="ready"&&catalog.ownerInventoryStatus.write_enabled;
 const secretWritesEnabled=catalog?.centralSecretWritesEnabled===true;
 const riskState=catalog?.ownerInventoryStatus?.risk_state||"";
 const riskWarning=riskState==="SWAP_DETECTED"
  ?"Atenção: o monitor detectou uso de swap no OpenBao. O cadastro permanece habilitado conforme decisão do proprietário."
  :["MONITOR_UNAVAILABLE","MONITOR_STALE"].includes(riskState)
   ?"Atenção: o monitor de memória está indisponível ou desatualizado. O risco não está sendo observado."
   :"";
 const vaultWarning=vaultReady?(riskWarning||"OpenBao disponível. O token será enviado diretamente ao cofre por canal protegido; a Central não exibirá o valor depois.")
  :!secretWritesEnabled?"A gravação de segredos está desabilitada. Não cole o token."
  :"Não foi possível confirmar que o OpenBao está pronto para gravação. Não cole o token.";
 const state=current.vaultState||"not_stored";
 const canStore=vaultReady&&state==="not_stored";
 const hidden=(name:string,value:unknown)=>'<input type="hidden" name="'+name+'" value="'+esc(value)+'">';
 const hiddenFields=[
  hidden("id",current.id),hidden("name",current.name),hidden("type",current.type),
  hidden("credentialFormat",current.credentialFormat),hidden("provider",current.provider),
  hidden("service",current.service),hidden("purpose",current.purpose),hidden("account",current.account),
  hidden("scope",current.scope),hidden("environment",current.environment),hidden("configLocation",current.configLocation),
  hidden("vaultItemName",current.vaultItemName),hidden("vaultItemId",current.vaultItemId),
  hidden("expiresAt",current.expiresAt),hidden("status",current.status==="unknown"?"active":current.status),hidden("responsible",current.responsible),
  hidden("rotationMethod",current.rotationMethod),hidden("revokeUrl",current.revokeUrl),hidden("notes",current.notes),
  hidden("issuanceUrl",current.issuanceUrl||""),
  ...(current.issuanceSteps||[]).map(step=>hidden("issuanceSteps",step)),
  ...current.projectIds.map(id=>hidden("projectIds",id)),hidden("consumers",current.consumers.join("\n"))
 ].join("");
 const secretInvalid=(formErrors||[]).some(issue=>issue.field==="secret");
 const secretField=canStore
  ?'<label class="credential-quick-secret">Valor secreto<input name="secret" type="password" maxlength="8192" required autocomplete="new-password" spellcheck="false" placeholder="Insira o valor somente neste campo"'+(secretInvalid?' aria-invalid="true" aria-describedby="error-secret"':"")+'>'+fieldError(formErrors,"secret")+'</label>'
  :state==="stored"
   ?'<p class="credential-form-warning">Este segredo já está armazenado no OpenBao. Não é necessário inseri-lo novamente.</p>'
   :["pending","unconfirmed"].includes(state)
    ?'<p class="credential-form-warning">O estado deste cadastro ainda não permite novo envio. Atualize o catálogo antes de qualquer tentativa.</p>'
    :'<p class="credential-form-warning">'+esc(vaultWarning)+'</p>';
 const repoScopeWarning=current.notes?'<p class="credential-risk-warning">'+esc(current.notes)+'</p>':"";
 return '<section class="credential-quick-editor"><div><p class="eyebrow">CADASTRO PREPARADO</p><h2>'+esc(current.name)+'</h2><p>Todos os metadados já estão preenchidos. Confira os metadados. Insira somente o valor secreto.</p></div>'+
  credentialSummary(current)+repoScopeWarning+
  '<form class="credential-form credential-quick-form" id="credential-dialog-form" data-credential-form autocomplete="off" novalidate>'+errorSummary(formErrors)+hiddenFields+
  issuanceSection(current)+
  secretField+
  '<p class="credential-form-warning">'+esc(canStore?(riskWarning||"O token não será exibido nem registrado na auditoria após a gravação."):vaultWarning)+'</p>'+
  '</form></section>';
}

function fieldError(errors:CredentialFieldError[]|undefined,field:string){
 const found=(errors||[]).find(issue=>issue.field===field);
 return found?'<p class="credential-field-error" id="error-'+field+'">'+esc(found.message)+'</p>':"";
}
function errorSummary(errors:CredentialFieldError[]|undefined){
 if(!errors||!errors.length)return "";
 const items=errors.map(issue=>'<li><button type="button" data-error-target="'+esc(issue.field)+'">'+esc(issue.message)+'</button></li>').join("");
 return '<div class="credential-error-summary" role="alert" tabindex="-1" data-error-summary><p><strong>Revise os campos destacados:</strong></p><ul>'+items+'</ul></div>';
}

function manualFormBody(options:CredentialCatalogPageOptions){
 const {catalog,projects,contextProjectId,draft,formErrors,validityDays,daysResult}=options;
 const current=draft;
 const vaultReady=catalog?.centralSecretWritesEnabled===true&&catalog?.ownerInventoryStatus?.state==="ready"&&catalog.ownerInventoryStatus.write_enabled;
 const secretWritesEnabled=catalog?.centralSecretWritesEnabled===true;
 const riskState=catalog?.ownerInventoryStatus?.risk_state||"";
 const riskWarning=riskState==="SWAP_DETECTED"
  ? "Atenção: o monitor detectou uso de swap no OpenBao. Parte da memória do processo pode estar no swap do host. O cadastro manual permanece habilitado conforme decisão do proprietário."
  : ["MONITOR_UNAVAILABLE","MONITOR_STALE"].includes(riskState)
   ? "Atenção: o monitor de memória está indisponível ou desatualizado. O cadastro manual permanece habilitado; o estado do risco não está sendo observado."
   : "";
 const secretField=current?.vaultState==="stored"
  ? '<p class="credential-wide repo-detail">Segredo já armazenado no OpenBao (versão '+esc(current.vaultVersion||1)+'). Para substituir, cadastre um novo registro e preserve este histórico.</p>'
  : current?.vaultState==="unconfirmed"
   ? '<p class="credential-wide repo-detail">O estado deste segredo não foi confirmado. Atualize o catálogo e consulte o OpenBao; não envie o valor novamente.</p>'
   : '<label class="credential-wide">Segredo (opcional; não será exibido após a gravação)<input name="secret" type="password" maxlength="8192" autocomplete="new-password" spellcheck="false" '+(vaultReady?'':'disabled')+' placeholder="Cole aqui somente quando o cofre estiver liberado"></label>';
 const vaultWarning=vaultReady
  ? (riskWarning||"O segredo será enviado ao OpenBao por canal protegido. A Central guardará somente metadados e referência; o valor não será exibido depois.")
  : !secretWritesEnabled?"A gravação de segredos está desabilitada até a migração do catálogo e a autorização da identidade própria da Central. Não insira segredos."
  :"Não foi possível confirmar que o OpenBao está pronto para gravação. Não insira segredos; consulte o diagnóstico atualizado.";
 const projectIds=current?.projectIds||(contextProjectId?[contextProjectId]:[]);
 const projectOptions=projects.length?projects.map(project=>
  '<label class="credential-project-option"><input type="checkbox" name="projectIds" value="'+esc(project.id)+'"'+(projectIds.includes(project.id)?" checked":"")+'><span>'+esc(project.name)+'</span></label>'
 ).join(""):'<p class="repo-detail">Informe os IDs dos projetos no campo abaixo.</p>';
 const typeOptions=Object.entries(TYPE_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(current?.type||"password",value)+'>'+label+'</option>').join("");
 const statusOptions=Object.entries(STATUS_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(current?.status||"active",value)+'>'+label+'</option>').join("");
 const value=(key:keyof CredentialRecord)=>esc(current?.[key]??"");
 const nameInvalid=(formErrors||[]).some(issue=>issue.field==="name");
 const daysInvalid=(formErrors||[]).some(issue=>issue.field==="validityDays");
 return '<form class="credential-form" id="credential-dialog-form" data-credential-form autocomplete="off" novalidate>'+
  '<input type="hidden" name="id" value="'+value("id")+'">'+
  errorSummary(formErrors)+
  '<div class="credential-form-grid">'+
   '<label>Nome do registro <span class="required">*</span><input name="name" maxlength="160" required value="'+value("name")+'" placeholder="Ex.: Token Evolution API — Umdoislab"'+(nameInvalid?' aria-invalid="true" aria-describedby="error-name"':"")+'>'+fieldError(formErrors,"name")+'</label>'+
   '<label>Tipo <select name="type">'+typeOptions+'</select></label>'+
   '<label>Nomenclatura original <input name="credentialFormat" maxlength="100" value="'+value("credentialFormat")+'" placeholder="Ex.: Classic PAT, Fine-grained PAT, Bearer token"></label>'+
   '<label>Provedor <input name="provider" maxlength="120" value="'+value("provider")+'" placeholder="Ex.: Meta, GitHub, Cloudflare"></label>'+
   '<label>Serviço / sistema <input name="service" maxlength="120" value="'+value("service")+'" placeholder="Ex.: Evolution API"></label>'+
   '<label>Conta / identidade <input name="account" maxlength="160" value="'+value("account")+'" placeholder="Ex.: conta administrativa"></label>'+
   '<label>Ambiente <input name="environment" maxlength="100" value="'+value("environment")+'" placeholder="Ex.: produção, homologação"></label>'+
   '<label>Validade / expiração <input type="date" name="expiresAt" value="'+value("expiresAt")+'"></label>'+
   '<label>Prazo em dias (opcional)<input type="number" name="validityDays" data-validity-days min="1" max="366" step="1" inputmode="numeric" placeholder="Ex.: 90" value="'+esc(validityDays||"")+'"'+(daysInvalid?' aria-invalid="true" aria-describedby="error-validityDays"':"")+'>'+(daysResult?'<span class="credential-days-result" data-validity-result>'+esc(daysResult)+'</span>':'<span class="credential-days-result" data-validity-result></span>')+fieldError(formErrors,"validityDays")+'</label>'+
   '<label>Situação <select name="status">'+statusOptions+'</select></label>'+
  '</div>'+secretField+
  '<fieldset class="credential-projects"><legend>Projetos relacionados</legend><div class="credential-project-options">'+projectOptions+'</div><label>Outros IDs de projetos (separados por vírgula)<input name="projectIdsExtra" maxlength="1000"></label></fieldset>'+
  '<label>Onde esta credencial é utilizada? <span class="repo-detail">(um consumidor por linha)</span><textarea name="consumers" rows="3" maxlength="6000" placeholder="n8n — workflow Roteador Evolution&#10;Home Assistant — add-on Central WhatsApp">'+esc((current?.consumers||[]).join("\n"))+'</textarea></label>'+
  '<details class="credential-advanced"><summary>Mais detalhes</summary><div class="credential-form-grid">'+
   '<label>Finalidade <input name="purpose" maxlength="300" value="'+value("purpose")+'" placeholder="Para que serve?"></label>'+
   '<label>Escopo / permissões <input name="scope" maxlength="500" value="'+value("scope")+'" placeholder="Ex.: leitura, escrita, envio"></label>'+
   '<label>Local da configuração <input name="configLocation" maxlength="200" value="'+value("configLocation")+'" placeholder="Nome da opção, variável ou credencial"></label>'+
   '<label>Responsável <input name="responsible" maxlength="100" value="'+(value("responsible")||"Proprietário")+'"></label>'+
   '<label>Procedimento de rotação <input name="rotationMethod" maxlength="300" value="'+value("rotationMethod")+'" placeholder="Como substituir sem interromper o serviço"></label>'+
   '<label>Link HTTPS para revogação <input type="url" name="revokeUrl" maxlength="500" value="'+value("revokeUrl")+'" placeholder="https://..."></label>'+
   '<label class="credential-wide">Observações não secretas <textarea name="notes" rows="3" maxlength="1000" placeholder="Somente contexto operacional; nunca cole senhas, tokens ou chaves.">'+value("notes")+'</textarea></label>'+
  '</div></details>'+
  '<p class="credential-form-warning">'+esc(vaultWarning)+'</p>'+
  '</form>';
}

function consultCredentialView(current:CredentialRecord){
 const vault='<p><b>Cofre:</b> '+esc(vaultStateLabel(current))+(current.vaultItemName?' · '+esc(current.vaultItemName):'')+(current.vaultItemId?' · referência <code>'+esc(current.vaultItemId)+'</code>':'')+'</p>';
 return '<div class="credential-consult">'+credentialSummary(current)+vault+
  (current.scope?'<p><b>Escopo:</b> '+esc(current.scope)+'</p>':'')+
  (current.notes?'<p class="repo-detail">'+esc(current.notes)+'</p>':'')+
  '<p class="repo-detail">A Central não revela segredos armazenados. Alterar a situação no catálogo não executa rotação ou revogação no provedor externo.</p></div>';
}

// Modal único de cadastro/edição (Issue #3). O <dialog> nativo usa as
// classes visuais do DS (.ds-dialog-native etc.); o ds-dialog vendado não
// tem evento cancelável de solicitação de fechamento e não conseguiria
// aplicar a política de rascunho sujo (ver comentário de levantamento na
// Issue #3). Só o corpo rola; o rodapé com Cancelar/Salvar fica fixo.
function credentialDialog(options:CredentialCatalogPageOptions){
 const {draft,formOpen,saving,error,secretAttempted}=options;
 if(!formOpen)return "";
 const mode:CredentialModalMode=options.modalMode||(options.quickMode&&draft?"assisted":draft?"edit":"new");
 const title=mode==="new"?"Cadastrar nova credencial":mode==="edit"?"Editar metadados da credencial":mode==="assisted"?"Cadastro assistido":"Consultar credencial";
 const dialogError=error
  ?'<p class="credential-form-warning" role="alert" data-dialog-error tabindex="-1">'+esc(error)+(secretAttempted?" O valor secreto não foi preservado; cole-o novamente se necessário.":"")+'</p>'
  :"";
 let body="";
 let footer="";
 if(mode==="consult"&&draft){
  body='<div class="ds-dialog-body">'+dialogError+consultCredentialView(draft)+'</div>';
  footer='<footer class="ds-dialog-footer"><button class="btn" type="button" data-credential-edit="'+esc(draft.id)+'">Editar metadados</button><button class="btn primary" type="button" data-credential-close>Fechar</button></footer>';
 }else if(mode==="assisted"&&draft){
  body='<div class="ds-dialog-body">'+dialogError+quickCredentialForm(options)+'</div>';
  // Mesma regra do campo secreto no formulário rápido: sem cofre pronto ou
  // sem estado que aceite envio, o botão nasce desabilitado (o gate de
  // renderização em main.ts reforça a mesma condição no DOM).
  const assistedCanStore=(draft.vaultState||"not_stored")==="not_stored"&&options.catalog?.centralSecretWritesEnabled===true&&options.catalog?.ownerInventoryStatus?.state==="ready"&&options.catalog.ownerInventoryStatus.write_enabled;
  footer='<footer class="ds-dialog-footer"><button class="btn" type="button" data-credential-cancel '+(saving?"disabled":"")+'>Cancelar</button><button class="btn primary" type="submit" form="credential-dialog-form" data-credential-submit="secret" '+((saving||!assistedCanStore)?"disabled":"")+'>'+(saving?"Salvando…":"Salvar segredo no OpenBao")+'</button></footer>';
 }else{
  body='<div class="ds-dialog-body">'+dialogError+manualFormBody(options)+'</div>';
  footer='<footer class="ds-dialog-footer"><button class="btn" type="button" data-credential-cancel '+(saving?"disabled":"")+'>Cancelar</button><button class="btn primary" type="submit" form="credential-dialog-form" data-credential-submit="metadata" '+(saving?"disabled":"")+'>'+(saving?"Salvando…":"Salvar credencial")+'</button></footer>';
 }
 return '<dialog class="ds-dialog-native credential-dialog" data-credential-dialog aria-labelledby="credential-dialog-title">'+
  '<header class="ds-dialog-header"><h2 class="ds-dialog-title" id="credential-dialog-title" tabindex="-1" data-modal-title="'+esc(title)+'">'+esc(title)+'</h2>'+
  '<button type="button" class="ds-dialog-close" data-credential-close aria-label="Fechar diálogo">✕</button></header>'+
  '<div data-modal-form-view>'+body+footer+'</div>'+
  '<div data-modal-confirm-view hidden>'+
  '<div class="ds-dialog-body"><p><strong>Descartar alterações?</strong></p><p>As alterações não salvas serão perdidas. O valor secreto digitado não é preservado.</p></div>'+
  '<footer class="ds-dialog-footer"><button class="btn" type="button" data-credential-keep-editing>Manter edição</button><button class="btn" type="button" data-credential-discard>Descartar alterações</button></footer>'+
  '</div>'+
  '</dialog>';
}
function recordCard(item:CredentialRecord,projectNames:Map<string,string>,options:CredentialCatalogPageOptions){
 const status=statusInfo(item);
 const projectLabels=item.projectIds.map(id=>projectNames.get(id)||id);
 const consumers=item.consumers.length?'<ul>'+item.consumers.map(value=>'<li>'+esc(value)+'</li>').join("")+'</ul>':'<span>Consumidores ainda não mapeados</span>';
 const vault='<span><b>Cofre:</b> '+esc(vaultStateLabel(item))+(item.vaultItemName?' · '+esc(item.vaultItemName):'')+(item.vaultItemId?' · referência <code>'+esc(item.vaultItemId)+'</code>':'')+'</span>';
 const statusAction=item.status==="revoked"?'<button class="repo-action" type="button" data-credential-status="active" data-credential-id="'+esc(item.id)+'">Reativar no catálogo</button>':'<button class="repo-action" type="button" data-credential-status="revoked" data-credential-id="'+esc(item.id)+'">Registrar revogação</button>';
 // Ação principal da linha segue o estado do registro (Issue #3): sem
 // segredo → abre o fluxo assistido; armazenado → consulta; cofre não
 // confirmou → verifica o estado, sem tratar como vazio.
 const vaultState=item.vaultState||"not_stored";
 const primaryAction=options.verifyingId===item.id
  ?'<button class="repo-action primary" type="button" disabled>Verificando estado no cofre…</button>'
  :["pending","unconfirmed"].includes(vaultState)
  ?'<button class="repo-action primary" type="button" data-credential-verify="'+esc(item.id)+'">Verificar status</button>'
  :vaultState==="stored"
   ?'<button class="repo-action primary" type="button" data-credential-consult="'+esc(item.id)+'">Consultar</button>'
   :'<button class="repo-action primary" type="button" data-credential-assist="'+esc(item.id)+'">Gerar e cadastrar</button>';
 const feedback=options.rowFeedback&&options.rowFeedback.id===item.id
  ?'<p class="credential-row-feedback credential-row-feedback--'+options.rowFeedback.variant+'" data-row-feedback="'+esc(item.id)+'">'+esc(options.rowFeedback.text)+' <button type="button" data-credential-feedback-dismiss="'+esc(item.id)+'" aria-label="Dispensar mensagem">✕</button></p>'
  :'<p class="credential-row-feedback" data-row-feedback="'+esc(item.id)+'"></p>';
 return '<article class="credential-record" data-row-key="'+esc(item.id)+'"><div class="credential-record-top"><div><h3>'+esc(item.name)+'</h3><p>'+esc(TYPE_LABELS[item.type]||"Outro")+(item.credentialFormat?" · "+esc(item.credentialFormat):"")+' · '+esc([item.provider,item.service].filter(Boolean).join(" / ")||"Provedor não informado")+'</p></div><span class="credential-status '+status.variant+'">'+status.label+'</span></div>'+
  '<details class="credential-record-details"><summary>Detalhes e impacto</summary><div class="credential-facts"><span><b>Projetos:</b> '+esc(projectLabels.join(", ")||"Não associados")+'</span><span><b>Conta:</b> '+esc(item.account||"Não informada")+'</span><span><b>Ambiente:</b> '+esc(item.environment||"Não informado")+'</span><span><b>Validade:</b> '+dateLabel(item.expiresAt)+'</span><span><b>Finalidade:</b> '+esc(item.purpose||"Não informada")+'</span><span><b>Local da configuração:</b> '+esc(item.configLocation||"Não informado")+'</span>'+vault+'</div>'+
  '<div class="credential-consumers"><b>Consumidores / locais de uso</b>'+consumers+'</div>'+
  '<details class="credential-advanced"><summary>Impacto da mudança</summary>'+
  '<p>'+esc(item.service||"Serviço ainda não mapeado")+' · '+item.projectIds.length+' projeto(s) · '+item.consumers.length+' consumidor(es)</p>'+
  (item.rotationMethod?'<p><b>Procedimento de rotação:</b> '+esc(item.rotationMethod)+'</p>':'')+'</details>'+
  (item.scope?'<p class="repo-detail"><b>Escopo:</b> '+esc(item.scope)+'</p>':'')+
  (item.notes?'<p class="repo-detail">'+esc(item.notes)+'</p>':'')+
  '</details><div class="credential-actions">'+
  primaryAction+
  (vaultState==="stored"?'<button class="repo-action" type="button" data-credential-access="'+esc(item.id)+'">Acessos autorizados</button>':'')+
  '<button class="repo-action" type="button" data-credential-edit="'+esc(item.id)+'">Editar metadados</button>'+
  (vaultState==="not_stored"&&!item.vaultItemId&&!item.vaultItemName&&!item.vaultVersion?'<button class="repo-action" type="button" data-credential-delete="'+esc(item.id)+'">Excluir cadastro</button>':'')+
   statusAction+
  (item.revokeUrl?'<a class="repo-action" href="'+esc(item.revokeUrl)+'" target="_blank" rel="noopener noreferrer">Abrir revogação</a>':'')+
  '</div>'+feedback+'<small class="repo-detail">Atualizada em '+dateLabel(item.updatedAt)+' · Ação de situação altera somente o catálogo; não revoga o token no provedor.</small></article>';
}

export function credentialCatalogPage(options:CredentialCatalogPageOptions):string{
 const {catalog,projects,contextProjectId,filter,loading,error,message,formOpen,rowFeedback}=options;
 const items=catalog?.items||[];
 const filtered=items.filter(item=>
  (!filter.status||item.status===filter.status)&&
  (!filter.type||item.type===filter.type)&&
  (!filter.q||[item.name,item.credentialFormat,item.provider,item.service,item.purpose,item.account,item.scope,item.environment,item.configLocation,item.vaultItemName,...item.projectIds,...item.consumers].join(" ").toLowerCase().includes(filter.q.toLowerCase()))
 );
 const names=new Map(projects.map(project=>[project.id,project.name]));
 const active=items.filter(item=>item.status==="active"&&(!item.expiresAt||new Date(item.expiresAt+"T23:59:59").getTime()>=Date.now())).length;
 const expiring=items.filter(item=>item.status==="active"&&item.expiresAt&&new Date(item.expiresAt+"T23:59:59").getTime()>=Date.now()&&new Date(item.expiresAt+"T23:59:59").getTime()-Date.now()<=30*86400000).length;
 const revoked=items.filter(item=>item.status==="revoked").length;
 const typeOptions=Object.entries(TYPE_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(filter.type,value)+'>'+label+'</option>').join("");
 const statusOptions=Object.entries(STATUS_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(filter.status,value)+'>'+label+'</option>').join("");
 const projectContext=contextProjectId?'<p class="repo-detail">Filtro global de projeto: <b>'+esc(names.get(contextProjectId)||contextProjectId)+'</b>. Use o seletor do cabeçalho para trocar o contexto.</p>':'<p class="repo-detail">Exibindo credenciais de todos os projetos.</p>';
 const audit=(catalog?.audit||[]).slice(0,10).map(event=>{
  const label=event.action==="created"?"Criada":event.action==="updated"?"Atualizada":event.action==="vault:stored"?"Segredo armazenado no OpenBao":event.action==="vault:pending"?"Armazenamento iniciado":event.action==="vault:unconfirmed"?"Armazenamento não confirmado":event.action.startsWith("status:")?"Situação: "+(STATUS_LABELS[event.action.slice(7)]||event.action.slice(7)):"Alteração";
  return '<li data-row-key="'+esc(event.id)+'"><b>'+esc(label)+'</b> · '+dateLabel(event.at)+' · registro <code>'+esc(event.credentialId.slice(0,8))+'</code></li>';
 }).join("");
 const requested=new Set((catalog?.accessRequests||[]).map(request=>request.item?.id));
 const prepared=items.filter(item=>!requested.has(item.id)&&!["revoked","compromised"].includes(item.status)&&item.vaultState!=="stored");
 const preparedCards=prepared.map(item=>{
  const pending=["pending","unconfirmed"].includes(item.vaultState);
  // Abrir cadastro não depende do cofre nem do gate de escrita de
  // metadados: a seção de emissão orienta a criação no fornecedor e o
  // campo secreto continua gated pelo vaultReady no formulário rápido.
  // Somente carregamento/salvamento em andamento e estado não confirmado
  // do registro desabilitam o botão.
  const disabled=loading||options.saving||pending;
  const cancellable=(item.vaultState||"not_stored")==="not_stored"&&!item.vaultItemId&&!item.vaultItemName&&!item.vaultVersion&&!(catalog?.audit||[]).some(e=>e.credentialId===item.id&&e.action.startsWith("vault:"));
  return '<article class="credential-preset" data-row-key="'+esc(item.id)+'"><div><h3>'+esc(item.name)+'</h3><p>'+esc(item.credentialFormat||TYPE_LABELS[item.type]||"Credencial")+' · '+esc(item.provider||item.service||"")+'</p><p>'+esc(item.scope||item.purpose||"")+'</p></div><button class="btn" type="button" data-credential-preset="'+esc(item.id)+'" '+(disabled?"disabled":"")+'>'+(pending?"Gravação não confirmada":"Abrir cadastro")+'</button>'+(cancellable?'<button class="btn" type="button" data-credential-cancel-request="'+esc(item.id)+'" '+(disabled||!catalog?.centralMetadataWritesEnabled?"disabled":"")+'>Cancelar solicitação</button>':'')+'</article>';
 }).join("");
 const quickPresets='<section class="credential-presets"><div><p class="eyebrow">CADASTRO ASSISTIDO</p><h2>Solicitações de credenciais</h2><p>Metadados preparados no catálogo. Revise e insira somente o valor secreto.</p></div><div class="credential-preset-list">'+(preparedCards||'<p data-row-key="empty">Nenhum cadastro pendente.</p>')+'</div></section>';
 return '<section class="credential-page">'+credentialDialog(options)+'<section data-central-view="catalogo"><div class="intro"><div><h2>Credenciais</h2><p>Encontre e gerencie chaves, senhas e tokens.</p></div></div>'+
  '<div class="credential-metrics"><div><strong>'+items.length+'</strong><span>Registros</span></div><div><strong>'+active+'</strong><span>Ativas</span></div><div><strong>'+expiring+'</strong><span>Vencem em até 30 dias</span></div><div><strong>'+revoked+'</strong><span>Revogadas</span></div></div>'+
  projectContext+
  '<div class="section-head catalog-toolbar"><div><p data-catalog-count>'+filtered.length+' exibidas · '+(catalog?.total??0)+' no contexto atual</p></div><div class="credential-actions"><button class="btn" type="button" data-credential-refresh>Atualizar catálogo</button><button class="btn primary" type="button" data-credential-new>Nova credencial</button></div></div>'+
  // Com o modal aberto, o erro pertence ao diálogo (a página fica inerte
  // atrás do backdrop); sem modal, o alerta fica no topo da página.
  (!formOpen&&error?'<ds-alert variant="warning" title="Catálogo indisponível">'+esc(error)+'</ds-alert>':'')+
  // Sucesso de uma ação de linha aparece junto à linha; o alerta de topo
  // só é usado quando não há linha para ancorar o feedback.
  (message&&!rowFeedback?'<ds-alert variant="success" title="Registro atualizado">'+esc(message)+'</ds-alert>':'')+
  '<form class="credential-filters" data-credential-filter><label>Buscar<input name="q" value="'+esc(filter.q)+'" placeholder="Nome, provedor, serviço ou consumidor"></label><details class="catalog-filter-details"><summary>Filtros</summary><div><label>Tipo<select name="type"><option value="">Todos os tipos</option>'+typeOptions+'</select></label><label>Situação<select name="status"><option value="">Todas as situações</option>'+statusOptions+'</select></label></div></details><button class="btn" type="submit">Buscar</button></form>'+
  '<div class="credential-list">'+(loading?'<ds-card data-row-key="loading"><p>Carregando catálogo de credenciais…</p></ds-card>':filtered.length?filtered.map(item=>recordCard(item,names,options)).join(""):'<ds-card data-row-key="empty"><h3>Nenhuma credencial cadastrada</h3><p>Cadastre a identificação e os metadados da credencial. Quando o cofre estiver liberado, o segredo poderá ser armazenado pelo mesmo formulário.</p></ds-card>')+'</div>'+
  '</section><section data-central-view="solicitacoes" hidden><div class="intro"><div><h2>Solicitações</h2><p>Revise os pedidos pendentes ou cancele cadastros que não precisa mais.</p></div></div>'+quickPresets+'</section><section data-central-view="acessos" hidden><div class="intro"><div><h2>Acessos autorizados</h2><p>Gerencie o acesso dos aplicativos e agentes às credenciais.</p></div></div><div data-contextual-access></div></section><section data-central-view="cofre" hidden><div class="intro"><div><h2>Cofre e integrações</h2><p>Conexão, diagnóstico e provisionamento.</p></div></div></section><section data-central-view="atividade" hidden><div class="section-head"><div><h2>Atividade recente</h2><p>Auditoria de metadados; nenhum valor secreto é registrado.</p></div></div>'+
  '<ul class="credential-audit">'+(audit||'<li data-row-key="empty">Nenhuma alteração registrada ainda.</li>')+'</ul>'+
  '<p class="credential-footnote">A Central não revela segredos armazenados. Alterar a situação no catálogo não executa rotação ou revogação no provedor externo; essa ação continua manual.</p></section></section>';
}
