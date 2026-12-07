import {appAccessApi,type AppAccess,type AppAccessCommand,type OwnerInventoryItem} from "./api/client";

const states:Record<AppAccess["state"],string>={empty:"Falta cadastrar o segredo",stored:"Aguarda autorização",authorized:"Acesso autorizado",suspended:"Acesso suspenso",expired:"Validade encerrada",unconfirmed:"Preparação não confirmada",unavailable:"Estado indisponível"};
const apps:Record<string,string>={"central-kanban-read":"Central Kanban"};
const machine=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const fingerprint=/^[a-f0-9]{64}$/;
const make=<T extends keyof HTMLElementTagNameMap>(name:T,text?:string)=>{const node=document.createElement(name);if(text!==undefined)node.textContent=text;return node;};
const button=(text:string,handler:()=>void)=>{const b=make("button",text);b.type="button";b.className="btn";b.addEventListener("click",handler);return b;};
const appendField=(form:HTMLElement,text:string,name:string,type="text",max=120)=>{
 const label=make("label",text), input=make("input");
 input.name=name;input.type=type;input.maxLength=max;input.required=true;label.append(input);form.append(label);return input;
};
const appendPicker=(form:HTMLElement,text:string,name:string,rows:OwnerInventoryItem[])=>{
 const label=make("label",text),box=make("select");box.required=true;box.name=name;
 const p=make("option","Selecione uma credencial");p.value="";box.append(p);
 for(const row of rows){const op=make("option",row.label);op.value=row.id;box.append(op);}
 label.append(box);form.append(label);return box;
};
const want=(values:FormData,name:string)=>String(values.get(name)||"").trim();
const epoch=(values:FormData,name:string)=>Math.floor(Date.parse(want(values,name))/1000);

export function createAppAccessPanel(inventory:()=>OwnerInventoryItem[]){
 const panel=make("details");panel.className="credential-identity-panel application-access";panel.dataset.appAccess="true";
 const summary=make("summary","Acessos de aplicativos");
 const intro=make("p","Veja quais aplicativos podem usar credenciais do cofre. Preparar um vínculo não libera o acesso.");
 const feedback=make("p");feedback.setAttribute("role","status");
 const rows=make("div");rows.className="app-access-rows";
 const dialog=make("dialog");dialog.setAttribute("aria-label","Operação de acesso");
 panel.append(summary,intro);
 let loaded=false,busy=false,available=false;
 const refresh=button("Atualizar acessos",()=>void load());
 const add=button("Novo vínculo",()=>showCreate());add.disabled=true;
 const toolbar=make("div");toolbar.className="app-access-toolbar";toolbar.append(refresh,add);
 panel.append(toolbar,feedback,rows);
 panel.addEventListener("toggle",()=>{if(panel.open&&!loaded&&!busy)void load();});

 function cards(accesses:AppAccess[],writable:boolean){
  rows.replaceChildren();
  if(!accesses.length){rows.append(make("p","Nenhum acesso foi configurado."));return;}
  const groups=new Map<string,AppAccess[]>();
  for(const access of accesses){
   const name=(Object.hasOwn(apps,access.audience)?apps[access.audience]:access.audience)||"Aplicativo não identificado";
   groups.set(name,[...(groups.get(name)||[]),access]);
  }
  for(const [name,items] of groups){
   const section=make("section");section.append(make("h3",name));
   for(const access of items){
    const row=make("div");row.className="app-access-row";
    const description=make("div");description.append(make("strong",access.label),make("p",states[access.state]));
    if(access.expires_at)description.append(make("small","Validade do acesso: "+new Date(access.expires_at*1000).toLocaleString("pt-BR")));
    row.append(description);
    if(writable&&access.state==="empty")row.append(button("Cadastrar segredo",()=>storeSecret(access)));
    if(writable&&access.state==="stored")row.append(button("Autorizar acesso",()=>confirm(access,"access_authorize")));
    if(writable&&access.state==="authorized")row.append(button("Suspender acesso",()=>confirm(access,"access_suspend")));
    section.append(row);
   }
   rows.append(section);
  }
 }
 async function load(message=""){
  if(busy)return;busy=true;feedback.textContent="Consultando acessos…";refresh.disabled=true;add.disabled=true;
  try{const {profiles,writable}=await appAccessApi({operation:"access_list"});if(!profiles||typeof writable!=="boolean")throw Error();cards(profiles,writable);loaded=true;available=writable;feedback.textContent=message||(!writable?"O cofre não confirmou que está pronto para alterações. Confira o estado antes de mudar um acesso.":"");}
  catch{loaded=true;available=false;rows.replaceChildren();feedback.textContent="Os acessos não puderam ser consultados. Verifique se o cofre está disponível e atualize. A Central precisa estar conectada a uma versão do OpenBao que permita esta operação.";}
  finally{busy=false;refresh.disabled=false;add.disabled=!available;}
 }
 function sheet(title:string,description:string,submitLabel:string,onSend:(values:FormData,form:HTMLFormElement)=>AppAccessCommand|null){
  if(!dialog.isConnected)panel.append(dialog);
  dialog.replaceChildren();
  const form=make("form"), titleNode=make("h3",title);
  form.autocomplete="off";const status=make("p");status.setAttribute("role","status");
  const actions=make("div");actions.className="app-access-toolbar";
  const ok=make("button",submitLabel);ok.type="submit";ok.className="btn primary";
  const cancel=button("Cancelar",()=>dialog.close());
  actions.append(cancel,ok);form.append(titleNode,make("p",description),status,actions);dialog.append(form);
  form.addEventListener("submit",async event=>{
   event.preventDefault();if(ok.disabled)return;
   const cmd=onSend(new FormData(form),form);
   if(!cmd){status.textContent="Confira os campos e informe valores válidos.";return;}
   ok.disabled=true;cancel.disabled=true;status.textContent="Aguardando confirmação do cofre…";
   const secret=form.querySelector<HTMLInputElement>("input[type=password]");
   if(secret)secret.value="";
   try{
    const reply=await appAccessApi(cmd);
    if(!(reply.changed||reply.prepared||reply.stored))throw Error();
    dialog.close();
    await load(reply.prepared?"Vínculo preparado. Revise a lista para autorizar o aplicativo.":"Operação confirmada.");
   }catch{
    status.textContent="O cofre não confirmou a operação. Feche esta janela e atualize os acessos antes de repetir.";
   }finally{cancel.disabled=false;}
  });
  dialog.oncancel=event=>{if(cancel.disabled)event.preventDefault();};
  dialog.onclose=()=>{form.reset();dialog.remove();};
  return {form,actions,status};
 }
 function confirm(access:AppAccess,operation:"access_authorize"|"access_suspend"){
  const authorize=operation==="access_authorize";
  const verb=authorize?"Autorizar":"Suspender";
  sheet(verb+" acesso",authorize
   ?"O aplicativo poderá usar a credencial “"+access.label+"” até o prazo configurado."
   :"O aplicativo deixará de usar “"+access.label+"” por este vínculo. O token no provedor não será revogado. Este vínculo não pode ser retomado neste painel.",
   verb,()=>({operation,profile:access.id}));
  dialog.showModal();
 }
 function storeSecret(access:AppAccess){
  const {form,actions}=sheet("Cadastrar segredo","O valor é enviado uma vez ao cofre. A Central não mostra nem copia um segredo salvo.","Guardar no cofre",
   fields=>{const value=String(fields.get("value")||"");return value?{operation:"access_store",profile:access.id,value}:null;});
  const input=appendField(form,"Valor da credencial","value","password",8192);input.autocomplete="new-password";
  form.insertBefore(input.parentElement!,actions);dialog.showModal();
 }
 function showCreate(){
  const {form,actions}=sheet("Novo vínculo","Escolha como este aplicativo vai receber a credencial.","Preparar vínculo",values=>{
   const f=want(values,"fingerprint");if(!fingerprint.test(f))return null;
   if(want(values,"kind")==="inventory_pair"){
    const repository_read={profile:want(values,"repository_read"),expires_at:epoch(values,"repo_expires")};
    const projects={profile:want(values,"projects"),expires_at:epoch(values,"projects_expires")};
    return repository_read.profile&&projects.profile&&repository_read.profile!==projects.profile&&Number.isFinite(repository_read.expires_at)&&Number.isFinite(projects.expires_at)
     ?{operation:"access_prepare_pair",binding:{fingerprint:f,repository_read,projects}}:null;
   }
   const service=want(values,"service"),consumer=want(values,"consumer"),credential=want(values,"credential"),audience=want(values,"audience"),expires_at=epoch(values,"expires");
   const label=want(values,"label"),purpose=want(values,"purpose");
   const scope=[...new Set(want(values,"scope").split(",").map(v=>v.trim()).filter(Boolean))].sort();
   return [service,consumer,credential,audience].every(v=>machine.test(v))&&label&&purpose&&Number.isFinite(expires_at)&&scope.length
    ?{operation:"access_prepare",contract:{service,consumer,credential,audience,expires_at,label,purpose,scope,fingerprint:f}}:null;
  });
  const fields=make("div");fields.className="app-access-form";form.insertBefore(fields,actions);
  const label=make("label","Tipo de vínculo"),kind=make("select");
  kind.name="kind";
  for(const [value,name] of [["technical","Credencial técnica"],["inventory_pair","Usar credenciais salvas no inventário (Central Kanban)"]]){
   const option=make("option",name);option.value=value;kind.append(option);
  }
  label.append(kind);fields.append(label);
  const dynamic=make("div");dynamic.className="app-access-form";fields.append(dynamic);
  const cert=appendField(fields,"Impressão digital SHA-256 do certificado público do aplicativo","fingerprint","text",64);cert.pattern="[a-f0-9]{64}";
  const rebuild=()=>{
   dynamic.replaceChildren();
   if(kind.value==="inventory_pair"){
    const source=inventory().filter(row=>row.state==="stored");
    appendPicker(dynamic,"Credencial de leitura de repositórios","repository_read",source.filter(row=>row.label==="Central-Kanban-Repo-Read"));
    appendField(dynamic,"Validade da leitura de repositórios","repo_expires","datetime-local");
    appendPicker(dynamic,"Credencial de leitura do GitHub Projects","projects",source.filter(row=>row.label==="Central-Kanban-Projects"));
    appendField(dynamic,"Validade da leitura do GitHub Projects","projects_expires","datetime-local");
   }else{
    appendField(dynamic,"Serviço","service","text",80);
    appendField(dynamic,"Identificador do aplicativo","consumer","text",80);
    appendField(dynamic,"Identificador da credencial","credential","text",80);
    appendField(dynamic,"Nome de exibição da credencial","label");
    appendField(dynamic,"Finalidade","purpose");
    appendField(dynamic,"Identificador da integração (audiência)","audience","text",80);
    appendField(dynamic,"Escopos separados por vírgula","scope","text",648);
    appendField(dynamic,"Validade do vínculo","expires","datetime-local");
   }
  };
  kind.addEventListener("change",rebuild);rebuild();dialog.showModal();
 }
 return panel;
}
