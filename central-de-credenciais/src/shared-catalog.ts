import {sharedCredentialApi,type SharedCredential,type SharedCommand} from "./api/client";
const make=<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;return node;};
type Field=[string,string,number,string?];
const id=/^[a-z0-9][a-z0-9_-]{0,79}$/;

export function createSharedCatalog(){
 const panel=make("details");panel.className="credential-identity-panel application-access";panel.dataset.sharedCatalog="true";
 panel.append(make("summary","Credenciais compartilhadas"),make("p","Cadastre por finalidade. Cada aplicativo autorizado busca a versão atual do mesmo segredo."));
 const status=make("p");status.setAttribute("role","status");
 const body=make("div");const menu=make("div");menu.className="app-access-toolbar";
 const dialog=make("dialog");dialog.setAttribute("aria-label","Gerenciar credencial compartilhada");
 const button=(text:string,fn:()=>void)=>{const b=make("button",text);b.type="button";b.className="btn";b.addEventListener("click",fn);return b;};
 const refresh=button("Atualizar credenciais",()=>void load());
 const add=button("Nova credencial compartilhada",()=>edit("Nova credencial compartilhada","Prepare o cadastro uma vez, sem copiar o segredo para cada aplicativo.",[
  ["Identificador","name",80],["Nome de exibição","label",120],["Provedor","provider",80],["Permissões separadas por vírgula","scope",648]
 ],data=>{
  const name=value(data,"name"),provider=value(data,"provider");
  const scope=[...new Set(value(data,"scope").split(",").map(x=>x.trim()).filter(Boolean))].sort();
  return id.test(name)&&id.test(provider)&&scope.length&&value(data,"label")?
   {operation:"shared_register",contract:{name,provider,label:value(data,"label"),scope}}:null;
 }));
 add.disabled=true;menu.append(refresh,add);panel.append(menu,status,body);
 let loaded=false,busy=false;
 panel.addEventListener("toggle",()=>{if(panel.open&&!loaded&&!busy)void load();});

 function value(f:FormData,n:string){return String(f.get(n)||"").trim();}
 function render(records:SharedCredential[],writable:boolean){
  body.replaceChildren();
  if(!records.length){body.append(make("p","Nenhuma credencial compartilhada."));return;}
  for(const r of records){
   const item=make("section");const row=make("div");row.className="app-access-row";
   const summary=make("div");summary.append(make("h3",r.label),make("p",r.provider+" · "+r.scope.join(", ")),
    make("small","Identificador: "+r.name+" · "+(r.version===null?"Estado indisponível":r.version===0?"Sem segredo cadastrado":"Versão "+r.version)));
   row.append(summary);
   if(writable&&r.version!==null)row.append(button(r.version?"Trocar valor":"Guardar valor",()=>edit(
    r.version?"Trocar valor":"Guardar valor","A versão anterior não é mostrada. Informe o valor dado pelo provedor; a Central não emite nem revoga o token no provedor.",
    [["Novo valor","value",8192,"password"]],
    f=>({operation:"shared_rotate",name:r.name,expected:r.version!,value:String(f.get("value")||"")})
   )));
   if(writable&&r.version)row.append(button("Autorizar aplicativo",()=>edit("Autorizar aplicativo","O aplicativo receberá o token com as permissões que ele tem no provedor. Confira se correspondem às permissões deste cadastro.",[
    ["Identificador do aplicativo","app",80],["SHA-256 do certificado público do aplicativo","fingerprint",64]
   ],f=>({operation:"shared_grant",name:r.name,app:value(f,"app"),fingerprint:value(f,"fingerprint")}))));
   item.append(row);
   for(const g of r.apps){
    const grant=make("div");grant.className="app-access-row";grant.append(make("span",g.app+" · "+(g.active?"Autorizado":"Bloqueado")));
    if(g.active)grant.append(button("Bloquear aplicativo",()=>edit(
     "Bloquear "+g.app,"O aplicativo não poderá buscar esta credencial novamente. Um valor já recebido só perde validade quando o provedor o revoga.",
     [],()=>({operation:"shared_revoke",name:r.name,app:g.app})
    )));
    item.append(grant);
   }
   body.append(item);
  }
 }

 async function load(note=""){
  if(busy)return;busy=true;refresh.disabled=true;add.disabled=true;status.textContent="Consultando o cofre…";
  try{
   const response=await sharedCredentialApi({operation:"shared_list"});if(!response.credentials)throw Error();
   render(response.credentials,response.writable===true);loaded=true;add.disabled=response.writable!==true;status.textContent=note||(!response.writable?"O cofre não está pronto para gravar. Confira o estado antes de cadastrar ou trocar valores.":"");
  }catch{body.replaceChildren();loaded=true;status.textContent="Não foi possível consultar as credenciais compartilhadas. Confira a conexão com o cofre antes de tentar novamente.";}
  finally{busy=false;refresh.disabled=false;}
 }

 function edit(title:string,description:string,fields:Field[],prepare:(f:FormData)=>SharedCommand|null){
  if(!dialog.isConnected)panel.append(dialog);
  dialog.replaceChildren();
  const form=make("form");form.autocomplete="off";form.append(make("h3",title),make("p",description));
  for(const [text,name,max,type] of fields){
   const label=make("label",text);const input=make("input");input.name=name;input.maxLength=max;
   input.type=type||"text";input.required=true;if(type==="password")input.autocomplete="new-password";
   label.append(input);form.append(label);
  }
  const feedback=make("p");feedback.setAttribute("role","status");
  const controls=make("div");controls.className="app-access-toolbar";
  const cancel=button("Cancelar",()=>dialog.close());const submit=make("button","Confirmar");submit.className="btn primary";submit.type="submit";
  controls.append(cancel,submit);form.append(feedback,controls);dialog.append(form);
  dialog.onclose=()=>{form.reset();dialog.remove();};
  dialog.oncancel=e=>{if(cancel.disabled)e.preventDefault();};
  form.addEventListener("submit",async event=>{
   event.preventDefault();if(submit.disabled)return;
   const cmd=prepare(new FormData(form));if(!cmd){feedback.textContent="Confira os campos do cadastro.";return;}
   const secret=form.querySelector<HTMLInputElement>("input[type=password]");if(secret)secret.value="";
   submit.disabled=true;cancel.disabled=true;
   try{
    const response=await sharedCredentialApi(cmd);
    if(!response.prepared&&!response.changed&&!response.version)throw Error();
    dialog.close();await load(response.version?"Valor guardado. Os consumidores podem buscar a versão atual.":"Alteração confirmada.");
   }catch{feedback.textContent="O cofre não confirmou. Feche e atualize a lista antes de repetir.";}
   finally{cancel.disabled=false;}
  });
  dialog.showModal();
 }
 return panel;
}
