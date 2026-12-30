import {sharedCredentialApi,deliveryApi,authorizeRecordedCredential,type CredentialRecord,type DeliveryPermission,type DeliveryState,type SharedCredential} from "./api/client";

const node=<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
const button=(text:string,activate:()=>void)=>{const el=node("button",text);el.type="button";el.className="btn";el.addEventListener("click",activate);return el;};

/** Owner UI only. Use the explicit source mapping verified by the vault;
 * labels and slugs are not authority for grant selection. */
export function createCredentialAccessDetail(record:CredentialRecord,back:()=>void){
 const panel=node("section");panel.className="contextual-access";
 panel.append(button("← Voltar às credenciais",back),node("h3",record.name),node("p","Aplicativos e agentes autorizados a usar esta credencial. O valor nunca é mostrado."));
 const refresh=button("Atualizar acessos",()=>void load());
 const status=node("p");status.setAttribute("role","status");
 const body=node("div");panel.append(refresh,status,body);
 let busy=false;
 async function execute(action:()=>Promise<unknown>,message:string){
  if(busy)return;busy=true;body.querySelectorAll<HTMLButtonElement>("button").forEach(b=>b.disabled=true);
  try{await action();status.textContent=message;}catch(e){status.textContent=e instanceof Error?e.message:"Alteração não confirmada.";}
  finally{busy=false;await load(status.textContent||"");}
 }
 function show(alias:SharedCredential,state:DeliveryState,writable:boolean){
  const group=node("section");group.append(node("h4",alias.label),node("p","Identificador: "+alias.name+" · "+(alias.version?"Valor armazenado":"Valor indisponível")));
  group.append(node("h5","Aplicativos"));
  for(const app of alias.apps){
   const row=node("div");row.className="app-access-row";row.append(node("span",app.app+" · "+(app.active?"Autorizado":"Bloqueado")));
   if(app.active&&writable)row.append(button("Retirar acesso do aplicativo",()=>void confirmRevoke(alias.name,app.app)));
   group.append(row);
  }
  if(!alias.apps.length)group.append(node("p","Nenhum aplicativo autorizado."));
  group.append(node("h5","Agentes"));
  for(const p of state.permissions.filter(p=>p.credential===alias.name)){
   const row=node("div");row.className="app-access-row";row.append(node("span",[p.actor,p.consumer,p.purpose,p.active&&p.available?"Autorizado":"Inativo"].join(" · ")));
   if(p.active&&state.writable)row.append(button("Retirar acesso",()=>void execute(()=>deliveryApi({operation:"revoke",actor:p.actor,consumer:p.consumer,credential:p.credential,purpose:p.purpose}),"Acesso retirado.")));
   group.append(row);
  }
  if(state.writable&&alias.version&&state.destinations.length){
   const form=node("form");form.autocomplete="off";const actor=node("input");actor.required=true;actor.maxLength=64;actor.pattern="[A-Za-z0-9_\\-]{1,64}";
   const label=node("label","Agente (identidade no Universal)");label.append(actor);
   const consumer=node("select");consumer.required=true;const consumerLabel=node("label","Aplicativo");consumerLabel.append(consumer);
   for(const name of state.destinations){const o=node("option",name);o.value=name;consumer.append(o);}
   const scope=node("select");scope.required=true;const scopeLabel=node("label","Finalidade");scopeLabel.append(scope);
   for(const purpose of alias.scope){const o=node("option",purpose);o.value=purpose;scope.append(o);}
   const submit=node("button","Autorizar agente e aplicativo");submit.type="submit";submit.className="btn primary";
   form.append(label,consumerLabel,scopeLabel,submit);
   form.addEventListener("submit",event=>{event.preventDefault();if(!form.checkValidity())return;
    void execute(()=>authorizeRecordedCredential({action:"use",credential:alias.name,credentialId:record.id,consumer:consumer.value,purposes:[scope.value],agents:[actor.value]}),"Acesso concedido.");});
   group.append(form);
  }else group.append(node("p","Novos acessos estão indisponíveis neste momento."));
  body.append(group);
 }
 async function confirmRevoke(name:string,app:string){
  const dialog=node("dialog");dialog.className="ds-dialog-native credential-dialog";dialog.setAttribute("aria-label","Retirar acesso do aplicativo");
  const text=node("p","O aplicativo “"+app+"” deixará de poder buscar esta credencial. O token original não será revogado no fornecedor.");
  const cancel=button("Manter acesso",()=>dialog.close());
  const confirm=button("Retirar acesso",()=>{dialog.close();void execute(()=>sharedCredentialApi({operation:"shared_revoke",name,app}),"Acesso do aplicativo retirado.");});
  dialog.append(node("h3","Retirar acesso?"),text,cancel,confirm);panel.append(dialog);dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();cancel.focus();
 }
 async function load(message=""){
  if(busy)return;busy=true;refresh.disabled=true;status.textContent="Consultando…";
  try{
   const shared=await sharedCredentialApi({operation:"shared_list"});
   const state=await deliveryApi({operation:"list"});
   const aliases=(shared.credentials||[]).filter(row=>record.vaultItemId&&row.source_id===record.vaultItemId);
   body.replaceChildren();
   if(aliases.length)for(const alias of aliases)show(alias,state,shared.writable===true);
   else if(shared.source_mapping&&shared.writable&&state.writable&&record.vaultItemId&&state.destinations.length){
    body.append(node("p","Esta credencial ainda não foi vinculada a um aplicativo."));
    const form=node("form");form.autocomplete="off";
    const identifier=node("input");identifier.required=true;identifier.maxLength=80;identifier.pattern="[a-z0-9][a-z0-9_-]{0,79}";
    identifier.value=record.name.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,60)||"credencial-"+record.id.slice(0,8);
    const identifierLabel=node("label","Identificador esperado pelo aplicativo");identifierLabel.append(identifier);
    const consumer=node("select");const consumerLabel=node("label","Aplicativo");consumerLabel.append(consumer);
    for(const app of state.destinations){const o=node("option",app);o.value=app;consumer.append(o);}
    const purpose=node("input");purpose.required=true;purpose.maxLength=80;purpose.pattern="[a-z0-9][a-z0-9:_-]{0,79}";const purposeLabel=node("label","Finalidade de uso");purposeLabel.append(purpose);
    const actor=node("input");actor.required=true;actor.maxLength=64;actor.pattern="[A-Za-z0-9_\\-]{1,64}";const actorLabel=node("label","Agente");actorLabel.append(actor);
    const submit=node("button","Vincular e autorizar");submit.type="submit";submit.className="btn primary";
    form.append(identifierLabel,consumerLabel,purposeLabel,actorLabel,submit);
    form.addEventListener("submit",event=>{event.preventDefault();if(!form.checkValidity())return;void execute(()=>authorizeRecordedCredential({action:"use",credential:identifier.value,credentialId:record.id,consumer:consumer.value,purposes:[purpose.value],agents:[actor.value]}),"Credencial vinculada e acesso concedido.");});
    body.append(form);
   }else body.append(node("p","Nenhum vínculo de origem confirmado pelo cofre. O cadastro e os valores continuam intactos. Consulte os vínculos na área Acessos."));
   status.textContent=message;
  }catch(e){body.replaceChildren();status.textContent=e instanceof Error?e.message:"Não foi possível consultar os acessos.";}
  finally{busy=false;refresh.disabled=false;}
 }
 void load();return panel;
}
