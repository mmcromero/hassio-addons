import type {CredentialCatalog,CredentialRecord,Project} from "./api/client";

export type CredentialFilter={q:string;status:string;type:string};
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
function selected(value:string,expected:string){return value===expected?" selected":"";}
function issuanceSection(current:CredentialRecord){
 const guidance=current.issuanceGuidance;
 if(!guidance)return "";
 const steps=guidance.steps.map(step=>'<li>'+esc(step)+'</li>').join("");
 const warnings=guidance.warnings.map(warning=>'<p class="credential-form-warning">'+esc(warning)+'</p>').join("");
 return '<section class="credential-issuance"><h3>Emitir credencial no '+esc(guidance.provider)+'</h3>'+
  '<p>Conta: <b>'+esc(guidance.summary.account)+'</b> · Permissões: '+esc(guidance.summary.permissions)+' · Validade: '+esc(guidance.summary.validity)+'.</p>'+
  '<a class="btn primary" href="'+esc(guidance.url)+'" target="_blank" rel="noopener noreferrer">'+esc(guidance.buttonLabel)+'</a>'+
  '<ol>'+steps+'</ol>'+warnings+
  '<p class="repo-detail">A emissão acontece no site oficial do fornecedor, em nova aba; este cadastro permanece aberto. A Central não recebe nem gera o valor; cole-o somente no campo Valor secreto. <a href="'+esc(guidance.docsUrl)+'" target="_blank" rel="noopener noreferrer">Documentação oficial</a></p>'+
  '</section>';
}

function quickCredentialForm({catalog,draft:current,saving}:CredentialCatalogPageOptions){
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
 const secretField=canStore
  ?'<label class="credential-quick-secret">Valor secreto<input name="secret" type="password" maxlength="8192" required autocomplete="new-password" spellcheck="false" placeholder="Insira o valor somente neste campo"></label>'
  :state==="stored"
   ?'<p class="credential-form-warning">Este segredo já está armazenado no OpenBao. Não é necessário inseri-lo novamente.</p>'
   :["pending","unconfirmed"].includes(state)
    ?'<p class="credential-form-warning">O estado deste cadastro ainda não permite novo envio. Atualize o catálogo antes de qualquer tentativa.</p>'
    :'<p class="credential-form-warning">'+esc(vaultWarning)+'</p>';
 const repoScopeWarning=current.notes?'<p class="credential-risk-warning">'+esc(current.notes)+'</p>':"";
 const summary='<dl class="credential-quick-summary">'+
  '<div><dt>Credencial</dt><dd>'+esc(current.name)+'</dd></div>'+
  '<div><dt>Formato</dt><dd>'+esc(current.credentialFormat)+'</dd></div>'+
  '<div><dt>Conta</dt><dd>'+esc(current.account)+'</dd></div>'+
  '<div><dt>Serviço</dt><dd>'+esc(current.service)+'</dd></div>'+
  '<div><dt>Ambiente</dt><dd>'+esc(current.environment)+'</dd></div>'+
  '<div><dt>Validade</dt><dd>'+dateLabel(current.expiresAt)+'</dd></div>'+
  '<div><dt>Local da configuração</dt><dd><code>'+esc(current.configLocation)+'</code></dd></div>'+
  '<div class="credential-quick-wide"><dt>Permissões</dt><dd>'+esc(current.scope)+'</dd></div>'+
  '<div class="credential-quick-wide"><dt>Finalidade</dt><dd>'+esc(current.purpose)+'</dd></div>'+
  '</dl>';
 return '<section class="credential-quick-editor"><div><p class="eyebrow">CADASTRO PREPARADO</p><h2>'+esc(current.name)+'</h2><p>Todos os metadados já estão preenchidos. Confira os metadados. Insira somente o valor secreto.</p></div>'+
  summary+repoScopeWarning+
  '<form class="credential-form credential-quick-form" data-credential-form autocomplete="off">'+hiddenFields+
  issuanceSection(current)+
  secretField+
  '<p class="credential-form-warning">'+esc(canStore?(riskWarning||"O token não será exibido nem registrado na auditoria após a gravação."):vaultWarning)+'</p>'+
  '<div class="credential-actions"><button class="btn primary" type="submit" '+(saving||!canStore?"disabled":"")+'>'+(saving?"Salvando…":"Salvar segredo no OpenBao")+'</button><button class="btn" type="button" data-credential-cancel '+(saving?"disabled":"")+'>Cancelar</button></div></form></section>';
}

function credentialForm(options:CredentialCatalogPageOptions){
 const {catalog,projects,contextProjectId,draft,formOpen,saving}=options;
 if(options.quickMode&&draft)return quickCredentialForm(options);
 const current=draft;
 const vaultReady=catalog?.centralSecretWritesEnabled===true&&catalog?.ownerInventoryStatus?.state==="ready"&&catalog.ownerInventoryStatus.write_enabled;
 const metadataWritesEnabled=catalog?.centralMetadataWritesEnabled===true;
 const secretWritesEnabled=catalog?.centralSecretWritesEnabled===true;
 const vaultState=catalog?.ownerInventoryStatus?.state||"unavailable";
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
 return '<details class="credential-editor" '+(formOpen?"open":"")+'><summary>'+(current?"Editar metadados da credencial":"Cadastrar nova credencial")+'</summary>'+
  '<form class="credential-form" data-credential-form autocomplete="off">'+
  '<input type="hidden" name="id" value="'+value("id")+'">'+
  '<div class="credential-form-grid">'+
   '<label>Nome do registro <span class="required">*</span><input name="name" maxlength="160" required value="'+value("name")+'" placeholder="Ex.: Token Evolution API — Umdoislab"></label>'+
   '<label>Tipo <select name="type">'+typeOptions+'</select></label>'+
   '<label>Nomenclatura original <input name="credentialFormat" maxlength="100" value="'+value("credentialFormat")+'" placeholder="Ex.: Classic PAT, Fine-grained PAT, Bearer token"></label>'+
   '<label>Provedor <input name="provider" maxlength="120" value="'+value("provider")+'" placeholder="Ex.: Meta, GitHub, Cloudflare"></label>'+
   '<label>Serviço / sistema <input name="service" maxlength="120" value="'+value("service")+'" placeholder="Ex.: Evolution API"></label>'+
   '<label>Conta / identidade <input name="account" maxlength="160" value="'+value("account")+'" placeholder="Ex.: conta administrativa"></label>'+
   '<label>Ambiente <input name="environment" maxlength="100" value="'+value("environment")+'" placeholder="Ex.: produção, homologação"></label>'+
   '<label>Validade / expiração <input type="date" name="expiresAt" value="'+value("expiresAt")+'"></label>'+
   '<label>Situação <select name="status">'+statusOptions+'</select></label>'+
  '</div>'+secretField+
  '<fieldset class="credential-projects"><legend>Projetos relacionados</legend><div class="credential-project-options">'+projectOptions+'</div><label>Outros IDs de projetos (separados por vírgula)<input name="projectIdsExtra" maxlength="1000"></label></fieldset>'+
  '<label>Onde esta credencial é utilizada? <span class="repo-detail">(um consumidor por linha)</span><textarea name="consumers" rows="3" maxlength="6000" placeholder="n8n — workflow Roteador Evolution&#10;Home Assistant — add-on Central WhatsApp">'+esc((current?.consumers||[]).join("\n"))+'</textarea></label>'+
  '<details class="credential-advanced"><summary>Mais informações (opcional)</summary><div class="credential-form-grid">'+
   '<label>Finalidade <input name="purpose" maxlength="300" value="'+value("purpose")+'" placeholder="Para que serve?"></label>'+
   '<label>Escopo / permissões <input name="scope" maxlength="500" value="'+value("scope")+'" placeholder="Ex.: leitura, escrita, envio"></label>'+
   '<label>Local da configuração <input name="configLocation" maxlength="200" value="'+value("configLocation")+'" placeholder="Nome da opção, variável ou credencial"></label>'+
   '<label>Responsável <input name="responsible" maxlength="100" value="'+(value("responsible")||"Proprietário")+'"></label>'+
   '<label>Procedimento de rotação <input name="rotationMethod" maxlength="300" value="'+value("rotationMethod")+'" placeholder="Como substituir sem interromper o serviço"></label>'+
   '<label>Link HTTPS para revogação <input type="url" name="revokeUrl" maxlength="500" value="'+value("revokeUrl")+'" placeholder="https://..."></label>'+
   '<label class="credential-wide">Observações não secretas <textarea name="notes" rows="3" maxlength="1000" placeholder="Somente contexto operacional; nunca cole senhas, tokens ou chaves.">'+value("notes")+'</textarea></label>'+
  '</div></details>'+
  '<p class="credential-form-warning">'+esc(vaultWarning)+'</p>'+
  '<div class="credential-actions"><button class="btn primary" type="submit" '+(saving?"disabled":"")+'>'+(saving?"Salvando…":"Salvar credencial")+'</button>'+
  '<button class="btn" type="button" data-credential-cancel '+(saving?"disabled":"")+'>Cancelar</button>'+
  '</div>'+
  '</form></details>';
}
function recordCard(item:CredentialRecord,projectNames:Map<string,string>){
 const status=statusInfo(item);
 const projectLabels=item.projectIds.map(id=>projectNames.get(id)||id);
 const consumers=item.consumers.length?'<ul>'+item.consumers.map(value=>'<li>'+esc(value)+'</li>').join("")+'</ul>':'<span>Consumidores ainda não mapeados</span>';
 const vaultLabel=item.vaultState==="stored"?"Segredo armazenado no OpenBao (versão "+(item.vaultVersion||1)+")":item.vaultState==="pending"?"Aguardando gravação no OpenBao":item.vaultState==="unconfirmed"?"Gravação não confirmada":"Segredo ainda não armazenado";
 const vault='<span><b>Cofre:</b> '+esc(vaultLabel)+(item.vaultItemName?' · '+esc(item.vaultItemName):'')+(item.vaultItemId?' · referência <code>'+esc(item.vaultItemId)+'</code>':'')+'</span>';
 const statusAction=item.status==="revoked"?'<button class="repo-action" type="button" data-credential-status="active" data-credential-id="'+esc(item.id)+'">Reativar no catálogo</button>':'<button class="repo-action" type="button" data-credential-status="revoked" data-credential-id="'+esc(item.id)+'">Registrar revogação</button>';
 return '<article class="credential-record"><div class="credential-record-top"><div><h3>'+esc(item.name)+'</h3><p>'+esc(TYPE_LABELS[item.type]||"Outro")+(item.credentialFormat?" · "+esc(item.credentialFormat):"")+' · '+esc([item.provider,item.service].filter(Boolean).join(" / ")||"Provedor não informado")+'</p></div><span class="credential-status '+status.variant+'">'+status.label+'</span></div>'+
  '<div class="credential-facts"><span><b>Projetos:</b> '+esc(projectLabels.join(", ")||"Não associados")+'</span><span><b>Conta:</b> '+esc(item.account||"Não informada")+'</span><span><b>Ambiente:</b> '+esc(item.environment||"Não informado")+'</span><span><b>Validade:</b> '+dateLabel(item.expiresAt)+'</span><span><b>Finalidade:</b> '+esc(item.purpose||"Não informada")+'</span><span><b>Local da configuração:</b> '+esc(item.configLocation||"Não informado")+'</span>'+vault+'</div>'+
  '<div class="credential-consumers"><b>Consumidores / locais de uso</b>'+consumers+'</div>'+
  '<details class="credential-advanced"><summary>Impacto da mudança</summary>'+
  '<p>'+esc(item.service||"Serviço ainda não mapeado")+' · '+item.projectIds.length+' projeto(s) · '+item.consumers.length+' consumidor(es)</p>'+
  (item.rotationMethod?'<p><b>Procedimento de rotação:</b> '+esc(item.rotationMethod)+'</p>':'')+'</details>'+
  (item.scope?'<p class="repo-detail"><b>Escopo:</b> '+esc(item.scope)+'</p>':'')+
  (item.notes?'<p class="repo-detail">'+esc(item.notes)+'</p>':'')+
  '<div class="credential-actions">'+
  '<button class="repo-action" type="button" data-credential-edit="'+esc(item.id)+'">Editar</button>'+
  statusAction+
  (item.revokeUrl?'<a class="repo-action" href="'+esc(item.revokeUrl)+'" target="_blank" rel="noopener noreferrer">Abrir revogação</a>':'')+
  '</div><small class="repo-detail">Atualizada em '+dateLabel(item.updatedAt)+' · Ação de situação altera somente o catálogo; não revoga o token no provedor.</small></article>';
}

export function credentialCatalogPage(options:CredentialCatalogPageOptions):string{
 const {catalog,projects,contextProjectId,filter,loading,error,message}=options;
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
  return '<li><b>'+esc(label)+'</b> · '+dateLabel(event.at)+' · registro <code>'+esc(event.credentialId.slice(0,8))+'</code></li>';
 }).join("");
 const metadataWritesEnabled=catalog?.centralMetadataWritesEnabled===true;
 const secretWritesEnabled=catalog?.centralSecretWritesEnabled===true;
 const prepared=items.filter(item=>!["revoked","compromised"].includes(item.status)&&item.vaultState!=="stored");
 const preparedCards=prepared.map(item=>{
  const pending=["pending","unconfirmed"].includes(item.vaultState);
  // Abrir cadastro não depende do cofre nem do gate de escrita de
  // metadados: a seção de emissão orienta a criação no fornecedor e o
  // campo secreto continua gated pelo vaultReady no formulário rápido.
  // Somente carregamento/salvamento em andamento e estado não confirmado
  // do registro desabilitam o botão.
  const disabled=loading||options.saving||pending;
  return '<article class="credential-preset"><div><h3>'+esc(item.name)+'</h3><p>'+esc(item.credentialFormat||TYPE_LABELS[item.type]||"Credencial")+' · '+esc(item.provider||item.service||"")+'</p><p>'+esc(item.scope||item.purpose||"")+'</p></div><button class="btn" type="button" data-credential-preset="'+esc(item.id)+'" '+(disabled?"disabled":"")+'>'+(pending?"Gravação não confirmada":"Abrir cadastro")+'</button></article>';
 }).join("");
 const quickPresets='<section class="credential-presets"><div><p class="eyebrow">CADASTRO ASSISTIDO</p><h2>Solicitações de credenciais</h2><p>Metadados preparados no catálogo. Revise e insira somente o valor secreto.</p></div><div class="credential-preset-list">'+(preparedCards||'<p>Nenhum cadastro pendente.</p>')+'</div></section>';
 const vaultReady=secretWritesEnabled&&catalog?.ownerInventoryStatus?.state==="ready"&&catalog.ownerInventoryStatus.write_enabled;
 const riskState=catalog?.ownerInventoryStatus?.risk_state||"";
 const vaultAlert=vaultReady&&riskState==="SWAP_DETECTED"
  ?"OpenBao disponível. Swap detectado: parte da memória do processo pode estar no swap do host. O cadastro manual permanece habilitado conforme decisão do proprietário."
  :vaultReady&&["MONITOR_UNAVAILABLE","MONITOR_STALE"].includes(riskState)
   ?"OpenBao disponível, mas o monitor de memória está indisponível ou desatualizado. O cadastro manual permanece habilitado; o risco não está sendo observado."
   :vaultReady?"OpenBao disponível. Segredos são armazenados no cofre; a Central mantém apenas metadados e referência."
   :!secretWritesEnabled?(metadataWritesEnabled?"A gravação de segredos está bloqueada durante a migração e a autorização da identidade própria da Central. O catálogo de metadados permanece disponível.":"O catálogo está em migração. Consulta disponível; alterações e gravação de segredos estão pausadas.")
   :"Não foi possível confirmar a disponibilidade do OpenBao. A gravação de segredos permanece desabilitada.";
 return '<section class="credential-page"><div class="intro"><div><h2>Inventário de Credenciais</h2><p>Cadastro rastreável de chaves e tokens; segredos protegidos no OpenBao.</p></div></div>'+
  '<ds-alert variant="warning" title="Estado do cofre">'+esc(vaultAlert)+'</ds-alert>'+
  '<div class="credential-metrics"><div><strong>'+items.length+'</strong><span>Registros</span></div><div><strong>'+active+'</strong><span>Ativas</span></div><div><strong>'+expiring+'</strong><span>Vencem em até 30 dias</span></div><div><strong>'+revoked+'</strong><span>Revogadas</span></div></div>'+
  projectContext+
  quickPresets+
  '<div class="section-head"><div><h2>Catálogo</h2><p>'+filtered.length+' exibidas · '+(catalog?.total??0)+' no contexto atual</p></div><div class="credential-actions"><button class="btn" type="button" data-credential-refresh>Atualizar catálogo</button><button class="btn primary" type="button" data-credential-new>Nova credencial</button></div></div>'+
  (error?'<ds-alert variant="warning" title="Catálogo indisponível">'+esc(error)+'</ds-alert>':'')+
  (message?'<ds-alert variant="success" title="Registro atualizado">'+esc(message)+'</ds-alert>':'')+
  credentialForm(options)+
  '<form class="credential-filters" data-credential-filter><label>Buscar<input name="q" value="'+esc(filter.q)+'" placeholder="Nome, provedor, serviço ou consumidor"></label><label>Tipo<select name="type"><option value="">Todos os tipos</option>'+typeOptions+'</select></label><label>Situação<select name="status"><option value="">Todas as situações</option>'+statusOptions+'</select></label><button class="btn" type="submit">Filtrar</button></form>'+
  (loading?'<ds-card><p>Carregando catálogo de credenciais…</p></ds-card>':filtered.length?'<div class="credential-list">'+filtered.map(item=>recordCard(item,names)).join("")+'</div>':'<ds-card><h3>Nenhuma credencial cadastrada</h3><p>Cadastre a identificação e os metadados da credencial. Quando o cofre estiver liberado, o segredo poderá ser armazenado pelo mesmo formulário.</p></ds-card>')+
  '<div class="section-head"><div><h2>Atividade recente</h2><p>Auditoria de metadados; nenhum valor secreto é registrado.</p></div></div>'+
  (audit?'<ul class="credential-audit">'+audit+'</ul>':'<ds-card><p>Nenhuma alteração registrada ainda.</p></ds-card>')+
  '<p class="credential-footnote">A Central não revela segredos armazenados. Alterar a situação no catálogo não executa rotação ou revogação no provedor externo; essa ação continua manual.</p></section>';
}
