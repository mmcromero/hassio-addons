import {deliveryApi,type DeliveryPermission,type DeliveryState} from "./api/client";

function element<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string){
 const node=document.createElement(tag);
 if(text!==undefined)node.textContent=text;
 return node;
}

const states={confirmed:"Uso confirmado",refused:"Recusado pelo consumidor",unconfirmed:"Uso não confirmado"};

export function createCredentialDeliveryPanel(){
 const panel=element("details");
 panel.className="credential-identity-panel application-access";
 const status=element("p");
 status.setAttribute("role","status");
 const body=element("div");
 const refresh=element("button","Atualizar permissões");
 refresh.type="button";
 refresh.className="btn";
 panel.append(element("summary","Consumo por agentes"),refresh,status,body);
 refresh.addEventListener("click",()=>void load());
 panel.addEventListener("toggle",()=>{if(panel.open)void load();});

 async function load(message=""){
  refresh.disabled=true;
  try{
   render(await deliveryApi({operation:"list"}));
   status.textContent=message;
  }catch{
   body.replaceChildren();
   status.textContent="A administração do consumo está indisponível. Confira a conexão da Central e do cofre.";
  }finally{refresh.disabled=false;}
 }

 async function change(operation:"authorize"|"revoke",permission:DeliveryPermission,button:HTMLButtonElement){
  button.disabled=true;
  try{
   await deliveryApi<{changed:true}>({operation,...permission});
   await load(operation==="authorize"?"Permissão concedida.":"Permissão revogada.");
  }catch{status.textContent="Alteração não confirmada. Atualize antes de tentar novamente.";}
  finally{button.disabled=false;}
 }

 function render(state:DeliveryState){
  body.replaceChildren();
  body.append(element("p",state.ready?"MCP Universal disponível para consumo.":"Canal de consumo indisponível."));
  if(state.destinations.length)body.append(element("p","Consumidores configurados — "+state.destinations.join(", ")));
  const form=element("form");
  form.autocomplete="off";
  const actor=element("input");
  actor.required=true;
  actor.maxLength=64;
  actor.pattern="[A-Za-z0-9_\\-]{1,64}";
  const actorLabel=element("label","Identidade no MCP Universal");
  actorLabel.append(actor);
  const scope=element("select");
  scope.required=true;
  const empty=element("option","Selecione o consumidor, a credencial e a finalidade");
  empty.value="";
  scope.append(empty);
  for(const [position,option] of state.options.entries()){
   const row=element("option",[option.consumer,option.credential,option.purpose].join(" · "));
   row.value=String(position);
   scope.append(row);
  }
  const scopeLabel=element("label","Permissão de uso");
  scopeLabel.append(scope);
  const submit=element("button","Autorizar agente");
  submit.type="submit";
  submit.className="btn primary";
  form.append(actorLabel,scopeLabel,submit);
  form.addEventListener("submit",event=>{
   event.preventDefault();
   const selection=scope.value!==""&&state.options[Number(scope.value)];
   if(selection&&actor.checkValidity())void change("authorize",{...selection,actor:actor.value},submit);
  });
  if(state.writable&&state.options.length)body.append(form);
  else body.append(element("p","Para conceder acesso, vincule uma credencial e autorize o aplicativo em Credenciais compartilhadas."));
  for(const {actor,consumer,credential,purpose,active,available} of state.permissions){
   const row=element("div");
   row.className="app-access-row";
   row.append(element("span",[actor,consumer,credential,purpose,!active?"Revogada":available?"Ativa":"Vínculo indisponível"].join(" · ")));
   if(active){
    const revoke=element("button","Revogar");
    revoke.type="button";
    revoke.className="btn";
    revoke.addEventListener("click",()=>void change("revoke",{actor,consumer,credential,purpose},revoke));
    row.append(revoke);
   }
   body.append(row);
  }
  if(state.history.length){
   const history=element("details");
   history.append(element("summary","Pedidos recentes"));
   const list=element("ul");
   for(const item of state.history)list.append(element("li",[
    new Date(item.created).toLocaleString(),item.actor,item.consumer,item.credential,item.purpose,states[item.state],item.id
   ].join(" · ")));
   history.append(list);
   body.append(history);
  }
 }
 return panel;
}
