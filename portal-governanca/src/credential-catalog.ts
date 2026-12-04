import type {CredentialCatalog,CredentialRecord,Project} from "./api/client";
import {externalProfilesPanel} from "./external-profiles";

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
function credentialForm({projects,contextProjectId,draft,formOpen,saving}:CredentialCatalogPageOptions){
 const current=draft;
 const projectIds=current?.projectIds||(contextProjectId?[contextProjectId]:[]);
 const projectOptions=projects.length?projects.map(project=>
  '<label class="credential-project-option"><input type="checkbox" name="projectIds" value="'+esc(project.id)+'"'+(projectIds.includes(project.id)?" checked":"")+'><span>'+esc(project.name)+'</span></label>'
 ).join(""):'<p class="repo-detail">Os projetos aparecerão aqui após a consulta do portfólio.</p>';
 const typeOptions=Object.entries(TYPE_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(current?.type||"password",value)+'>'+label+'</option>').join("");
 const statusOptions=Object.entries(STATUS_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(current?.status||"active",value)+'>'+label+'</option>').join("");
 const value=(key:keyof CredentialRecord)=>esc(current?.[key]??"");
 return '<details class="credential-editor" '+(formOpen?"open":"")+'><summary>'+(current?"Editar metadados da credencial":"Cadastrar nova credencial")+'</summary>'+
  '<form class="credential-form" data-credential-form autocomplete="off">'+
  '<input type="hidden" name="id" value="'+value("id")+'">'+
  '<div class="credential-form-grid">'+
   '<label>Nome do registro <span class="required">*</span><input name="name" maxlength="160" required value="'+value("name")+'" placeholder="Ex.: Token Evolution API — Umdoislab"></label>'+
   '<label>Tipo <select name="type">'+typeOptions+'</select></label>'+
   '<label>Provedor <input name="provider" maxlength="120" value="'+value("provider")+'" placeholder="Ex.: Meta, GitHub, Cloudflare"></label>'+
   '<label>Serviço / sistema <input name="service" maxlength="120" value="'+value("service")+'" placeholder="Ex.: Evolution API"></label>'+
   '<label>Conta / identidade <input name="account" maxlength="160" value="'+value("account")+'" placeholder="Ex.: conta administrativa"></label>'+
   '<label>Ambiente <input name="environment" maxlength="100" value="'+value("environment")+'" placeholder="Ex.: produção, homologação"></label>'+
   '<label>Validade / expiração <input type="date" name="expiresAt" value="'+value("expiresAt")+'"></label>'+
   '<label>Situação <select name="status">'+statusOptions+'</select></label>'+
  '</div>'+
  '<fieldset class="credential-projects"><legend>Projetos relacionados</legend><div class="credential-project-options">'+projectOptions+'</div></fieldset>'+
  '<label>Onde esta credencial é utilizada? <span class="repo-detail">(um consumidor por linha)</span><textarea name="consumers" rows="3" maxlength="6000" placeholder="n8n — workflow Roteador Evolution&#10;Home Assistant — add-on Central WhatsApp">'+esc((current?.consumers||[]).join("\n"))+'</textarea></label>'+
  '<details class="credential-advanced"><summary>Mais informações (opcional)</summary><div class="credential-form-grid">'+
   '<label>Finalidade <input name="purpose" maxlength="300" value="'+value("purpose")+'" placeholder="Para que serve?"></label>'+
   '<label>Escopo / permissões <input name="scope" maxlength="500" value="'+value("scope")+'" placeholder="Ex.: leitura, escrita, envio"></label>'+
   '<label>Local da configuração <input name="configLocation" maxlength="200" value="'+value("configLocation")+'" placeholder="Nome da opção, variável ou credencial"></label>'+
   '<label>Responsável <input name="responsible" maxlength="100" value="'+(value("responsible")||"Proprietário")+'"></label>'+
   '<label>Nome de referência do segredo <input name="vaultItemName" maxlength="160" value="'+value("vaultItemName")+'" placeholder="Identificador não secreto"></label>'+
   '<label>ID de referência do segredo <input name="vaultItemId" maxlength="36" value="'+value("vaultItemId")+'" placeholder="Referência opcional"></label>'+
   '<label>Procedimento de rotação <input name="rotationMethod" maxlength="300" value="'+value("rotationMethod")+'" placeholder="Como substituir sem interromper o serviço"></label>'+
   '<label>Link HTTPS para revogação <input type="url" name="revokeUrl" maxlength="500" value="'+value("revokeUrl")+'" placeholder="https://..."></label>'+
   '<label class="credential-wide">Observações não secretas <textarea name="notes" rows="3" maxlength="1000" placeholder="Somente contexto operacional; nunca cole senhas, tokens ou chaves.">'+value("notes")+'</textarea></label>'+
  '</div></details>'+
  '<p class="credential-form-warning">Este formulário não armazena senhas, tokens, chaves ou códigos. A integração OpenBao está em preparação. Registre apenas metadados não secretos.</p>'+
  '<div class="credential-actions"><button class="btn primary" type="submit" '+(saving?"disabled":"")+'>'+(saving?"Salvando…":"Salvar metadados")+'</button>'+
  '<button class="btn" type="button" data-credential-cancel '+(saving?"disabled":"")+'>Cancelar</button>'+
  '</div>'+
  '</form></details>';
}
function recordCard(item:CredentialRecord,projectNames:Map<string,string>){
 const status=statusInfo(item);
 const projectLabels=item.projectIds.map(id=>projectNames.get(id)||id);
 const consumers=item.consumers.length?'<ul>'+item.consumers.map(value=>'<li>'+esc(value)+'</li>').join("")+'</ul>':'<span>Consumidores ainda não mapeados</span>';
 const vault=item.vaultItemName?'<span><b>Item no Cofre:</b> '+esc(item.vaultItemName)+(item.vaultItemId?' · <code>'+esc(item.vaultItemId)+'</code>':'')+'</span>':'<span><b>Item no Cofre:</b> referência ainda não preenchida</span>';
 const statusAction=item.status==="revoked"?'<button class="repo-action" type="button" data-credential-status="active" data-credential-id="'+esc(item.id)+'">Reativar no catálogo</button>':'<button class="repo-action" type="button" data-credential-status="revoked" data-credential-id="'+esc(item.id)+'">Registrar revogação</button>';
 return '<article class="credential-record"><div class="credential-record-top"><div><h3>'+esc(item.name)+'</h3><p>'+esc(TYPE_LABELS[item.type]||"Outro")+' · '+esc([item.provider,item.service].filter(Boolean).join(" / ")||"Provedor não informado")+'</p></div><span class="credential-status '+status.variant+'">'+status.label+'</span></div>'+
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

function credentialOperationForm(){
 return '<details class="credential-editor"><summary>Operações de credenciais técnicas</summary>'+
  '<form class="credential-form" data-credential-operation autocomplete="off"><div class="credential-form-grid">'+
  '<label>Operação<select name="operation"><option value="contracts">Consultar contratos autorizados</option><option value="leases" disabled>Consultar emissões do contrato</option>'+
  '<option value="register_consumer">Cadastrar consumidor</option><option value="authorize_consumer">Autorizar consumidor</option><option value="suspend_consumer">Suspender consumidor</option><option value="issue">Emitir</option><option value="status">Consultar emissão</option>'+
  '<option value="history">Consultar histórico</option><option value="lookup">Consultar ID da operação</option><option value="verify">Confirmar uso</option><option value="resume">Retomar entrega</option><option value="renew">Renovar</option>'+
  '<option value="rotate">Rotacionar</option><option value="revoke">Revogar</option></select></label>'+
  '<label data-operation-field="contract" hidden>Contrato<input name="contract" maxlength="80" list="credential-contract-options"><datalist id="credential-contract-options"></datalist></label>'+
  '<label data-operation-field="project" hidden>ID do projeto<input name="project" maxlength="80"></label>'+
  '<label data-operation-field="lease_id" hidden>ID da emissão<input name="lease_id" pattern="[a-f0-9]{32}" maxlength="32" list="credential-lease-options"><datalist id="credential-lease-options"></datalist></label>'+
  '<label data-operation-field="operation_id" hidden>ID da operação<input name="operation_id" pattern="[a-f0-9]{32}" maxlength="32" aria-describedby="credential-operation-id"></label>'+
  '<label>Confirmação administrativa<input name="reauth" type="password" required maxlength="256" autocomplete="off"></label>'+
  '</div><p id="credential-operation-id">Em caso de falha, reutilize o ID da operação para consultar a tentativa anterior.</p>'+
  '<p class="credential-wide" data-credential-contract-info></p><button class="btn primary" type="submit">Executar</button><button class="btn" type="button" data-credential-next hidden>Próxima página</button><output class="credential-wide" aria-live="polite" data-credential-result></output></form></details>';
}

export function credentialCatalogPage(options:CredentialCatalogPageOptions):string{
 const {catalog,projects,contextProjectId,filter,loading,error,message}=options;
 const items=catalog?.items||[];
 const filtered=items.filter(item=>
  (!filter.status||item.status===filter.status)&&
  (!filter.type||item.type===filter.type)&&
  (!filter.q||[item.name,item.provider,item.service,item.purpose,item.account,item.scope,item.environment,item.configLocation,item.vaultItemName,...item.projectIds,...item.consumers].join(" ").toLowerCase().includes(filter.q.toLowerCase()))
 );
 const names=new Map(projects.map(project=>[project.id,project.name]));
 const active=items.filter(item=>item.status==="active"&&(!item.expiresAt||new Date(item.expiresAt+"T23:59:59").getTime()>=Date.now())).length;
 const expiring=items.filter(item=>item.status==="active"&&item.expiresAt&&new Date(item.expiresAt+"T23:59:59").getTime()>=Date.now()&&new Date(item.expiresAt+"T23:59:59").getTime()-Date.now()<=30*86400000).length;
 const revoked=items.filter(item=>item.status==="revoked").length;
 const typeOptions=Object.entries(TYPE_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(filter.type,value)+'>'+label+'</option>').join("");
 const statusOptions=Object.entries(STATUS_LABELS).map(([value,label])=>'<option value="'+value+'"'+selected(filter.status,value)+'>'+label+'</option>').join("");
 const projectContext=contextProjectId?'<p class="repo-detail">Filtro global de projeto: <b>'+esc(names.get(contextProjectId)||contextProjectId)+'</b>. Use o seletor do cabeçalho para trocar o contexto.</p>':'<p class="repo-detail">Exibindo credenciais de todos os projetos.</p>';
 const audit=(catalog?.audit||[]).slice(0,10).map(event=>{
  const label=event.action==="created"?"Criada":event.action==="updated"?"Atualizada":event.action.startsWith("status:")?"Situação: "+(STATUS_LABELS[event.action.slice(7)]||event.action.slice(7)):"Alteração";
  return '<li><b>'+esc(label)+'</b> · '+dateLabel(event.at)+' · registro <code>'+esc(event.credentialId.slice(0,8))+'</code></li>';
 }).join("");
 return '<section class="credential-page"><div class="intro"><div><h2>Cofre de Credenciais</h2><p>Catálogo de metadados, dependências e validade.'+(catalog?.externalProfilesEnabled?"":" Gerenciador ativo OpenBao em preparação.")+'</p></div></div>'+
  '<ds-alert variant="warning" title="Onde guardar o segredo">'+(catalog?.externalProfilesEnabled?"Use o formulário protegido do OpenBao para armazenar segredos. Registre somente metadados no catálogo.":"Armazenamento ativo ainda indisponível. Registre somente metadados. Não cole valores secretos aqui.")+'</ds-alert>'+
  '<div class="credential-metrics"><div><strong>'+items.length+'</strong><span>Registros</span></div><div><strong>'+active+'</strong><span>Ativas</span></div><div><strong>'+expiring+'</strong><span>Vencem em até 30 dias</span></div><div><strong>'+revoked+'</strong><span>Revogadas</span></div></div>'+
  projectContext+
  '<div class="section-head"><div><h2>Catálogo</h2><p>'+filtered.length+' exibidas · '+(catalog?.total??0)+' no contexto atual</p></div><div class="credential-actions"><button class="btn" type="button" data-credential-refresh>Atualizar catálogo</button><button class="btn primary" type="button" data-credential-new>Nova credencial</button></div></div>'+
  (error?'<ds-alert variant="warning" title="Catálogo indisponível">'+esc(error)+'</ds-alert>':'')+
  (message?'<ds-alert variant="success" title="Registro atualizado">'+esc(message)+'</ds-alert>':'')+
  credentialForm(options)+(catalog?.externalProfilesEnabled?externalProfilesPanel():"")+(catalog?.adminEnabled?credentialOperationForm():"")+
  '<form class="credential-filters" data-credential-filter><label>Buscar<input name="q" value="'+esc(filter.q)+'" placeholder="Nome, provedor, serviço ou consumidor"></label><label>Tipo<select name="type"><option value="">Todos os tipos</option>'+typeOptions+'</select></label><label>Situação<select name="status"><option value="">Todas as situações</option>'+statusOptions+'</select></label><button class="btn" type="submit">Filtrar</button></form>'+
  (loading?'<ds-card><p>Carregando catálogo de credenciais…</p></ds-card>':filtered.length?'<div class="credential-list">'+filtered.map(item=>recordCard(item,names)).join("")+'</div>':'<ds-card><h3>Nenhuma credencial cadastrada</h3><p>Cadastre metadados não secretos enquanto a integração OpenBao é homologada.</p></ds-card>')+
  '<div class="section-head"><div><h2>Atividade recente</h2><p>Auditoria de metadados; nenhum valor secreto é registrado.</p></div></div>'+
  (audit?'<ul class="credential-audit">'+audit+'</ul>':'<ds-card><p>Nenhuma alteração registrada ainda.</p></ds-card>')+
  '<p class="credential-footnote">'+(catalog?.externalProfilesEnabled?"":"O Portal ainda não lê nem grava segredos no OpenBao. ")+'Alterar a situação no catálogo não executa rotação ou revogação no serviço externo.</p></section>';
}
