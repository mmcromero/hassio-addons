import type {CredentialCatalog} from "./api/client";

export type KanbanCredentialId="github-pat-positive"|"github-pat-negative";
type Definition={id:KanbanCredentialId;title:string;kind:string;scope:string;purpose:string;warning?:string};
const definitions:Definition[]=[
 {id:"github-pat-positive",title:"GitHub PAT positivo — Kanban G6",kind:"Classic PAT",scope:"repo + project",
  purpose:"Acesso positivo ao repositório privado de homologação e ao GitHub Projects V2",
  warning:"A permissão repo é ampla para os repositórios aos quais a conta tem acesso; o token não fica restrito tecnicamente a este único repositório."},
 {id:"github-pat-negative",title:"GitHub PAT negativo — Kanban G6",kind:"Classic PAT",scope:"project (sem repo)",
  purpose:"Controle negativo para provar que a credencial não acessa o conteúdo do repositório privado"}
];
const esc=(value:unknown)=>String(value??"").replace(/[&<>"']/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]||char));

function patCard(definition:Definition,catalog:CredentialCatalog|null,loading:boolean){
 const row=catalog?.kanbanVaultItems?.find(item=>item.credentialId===definition.id);
 const state=row?.state??"empty";
 const needsRead=!row&&!catalog?.kanbanManualVaultEnabled;
 const stateLabel=state==="stored"?"Armazenada no OpenBao":state==="unavailable"?"Estado indisponível":state==="unconfirmed"?"Preparação incompleta":needsRead?"Estado indisponível":"Aguardando cadastro";
 const badge=state==="stored"?"success":state==="unavailable"||state==="unconfirmed"||needsRead?"warning":"neutral";
 const canSubmit=!loading&&catalog?.kanbanManualVaultEnabled&&state!=="stored"&&state!=="unavailable";
 const disabled=canSubmit?"":" disabled";
 const form=state!=="stored"&&state!=="unavailable"
  ?'<form class="kanban-credential-form" data-kanban-credential-form data-credential-id="'+esc(definition.id)+'" autocomplete="off">'+
   '<label>Token já criado no GitHub<input type="password" data-kanban-secret maxlength="8192" required autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Token '+esc(definition.title)+'"'+disabled+'></label>'+
   '<label>Validade do PAT (se conhecida)<input type="date" data-kanban-expiry'+disabled+'></label>'+
   '<button class="btn primary" type="submit"'+disabled+'>Guardar no OpenBao</button><output aria-live="polite" data-kanban-result></output></form>'
  :'';
 return '<article class="kanban-credential-card"><div class="kanban-credential-heading"><div><h3>'+esc(definition.title)+'</h3><p>'+esc(definition.kind)+' · '+esc(definition.scope)+'</p></div><span class="credential-status '+badge+'">'+stateLabel+'</span></div>'+
  '<p>'+esc(definition.purpose)+'</p>'+(definition.warning?'<p class="kanban-credential-warning">'+esc(definition.warning)+'</p>':'')+
  (state==="stored"?'<p class="repo-detail">O segredo está no OpenBao. O Portal mantém apenas nome, permissões, validade e referência.</p>':state==="unavailable"?'<p class="repo-detail">O estado do item não pôde ser lido. Não insira o token até o OpenBao voltar a responder.</p>':state==="unconfirmed"?'<p class="repo-detail">Perfil incompleto. O Portal tentará concluir a preparação de forma idempotente antes de enviar o PAT.</p>'+form:(!catalog?.kanbanManualVaultEnabled?'<p class="repo-detail">Campos reservados para entrada manual. Estão bloqueados até o OpenBao confirmar o canal seguro de gravação; não cole o token enquanto estiverem desabilitados.</p>':'')+form)+
  '</article>';
}

export function kanbanCredentialIntakePanel(catalog:CredentialCatalog|null,loading=false):string{
 return '<section class="kanban-credential-panel"><div class="section-head"><div><h2>Credenciais necessárias — MCP Kanban G6</h2><p>Entrada manual, vinculada ao repositório privado de homologação <code>mmcromero/poc-kanban-mcp-g6-002</code>.</p></div></div>'+
  '<article class="kanban-credential-card kanban-credential-oauth"><div class="kanban-credential-heading"><div><h3>OAuth ChatGPT → MCP Kanban</h3><p>Conexão existente · piloto #21</p></div><span class="credential-status success">Já configurada</span></div>'+
  '<p>Autorização OAuth/PKCE gerenciada pelo ChatGPT. Não cole access token nem refresh token aqui; esta conexão deve ser preservada.</p></article>'+
  '<p class="kanban-credential-note">Use os dois PATs de homologação que já foram criados. Não gere credenciais novas. A gravação no OpenBao não concede distribuição automática ao Kanban.</p>'+
  definitions.map(definition=>patCard(definition,catalog,loading)).join("")+
  '</section>';
}

export type StoreKanbanCredential=(credentialId:KanbanCredentialId,value:string,expiresAt:string)=>Promise<unknown>;
export type KanbanCredentialStored=(credentialId:KanbanCredentialId,receipt:unknown)=>void|Promise<void>;
export type KanbanCredentialFailed=(credentialId:KanbanCredentialId,error:unknown)=>void|Promise<void>;

function intakeFailureText(error:unknown):string{
 const info=error as {status?:number;code?:string;stage?:string;message?:string};
 const code=typeof info?.code==="string"?info.code:"";
 const stage=typeof info?.stage==="string"?info.stage:"";
 const message=typeof info?.message==="string"&&info.message.trim()?info.message:"Resultado do envio não confirmado.";
 const details=[code,stage?"etapa "+stage:""].filter(Boolean).join(" · ");
 return message+(details?" ("+details+")":"")+" Não reenvie até conferir o estado atualizado do cartão.";
}

export function mountKanbanCredentialIntake(
 form:HTMLFormElement,
 store:StoreKanbanCredential,
 onStored?:KanbanCredentialStored,
 onFailure?:KanbanCredentialFailed
){
 form.addEventListener("submit",async event=>{
  event.preventDefault();
  const button=form.querySelector<HTMLButtonElement>('button[type="submit"]');
  const secret=form.querySelector<HTMLInputElement>("[data-kanban-secret]");
  const expiry=form.querySelector<HTMLInputElement>("[data-kanban-expiry]");
  const output=form.querySelector<HTMLOutputElement>("[data-kanban-result]");
  const credentialId=form.dataset.credentialId;
  if(!button||!secret||!output||button.disabled)return;
  if(credentialId!=="github-pat-positive"&&credentialId!=="github-pat-negative"){
   secret.value="";
   output.textContent="Identificador de credencial inválido.";
   return;
  }
  let value=secret.value;
  const expiresAt=expiry?.value||"";
  secret.value="";
  if(!value){output.textContent="Cole o PAT já criado.";return;}
  button.disabled=true;
  secret.disabled=true;
  output.textContent="Enviando diretamente ao OpenBao…";
  try{
   const receipt=await store(credentialId,value,expiresAt);
   form.reset();
   output.textContent="OpenBao confirmou o armazenamento. O valor foi removido do formulário.";
   try{await onStored?.(credentialId,receipt);}
   catch{output.textContent="OpenBao confirmou o armazenamento, mas a atualização visual falhou. Use Atualizar catálogo; não envie o PAT novamente.";}
  }catch(error){
   output.textContent=intakeFailureText(error);
   try{await onFailure?.(credentialId,error);}catch{}
  }finally{
   value="";
  }
 });
}
