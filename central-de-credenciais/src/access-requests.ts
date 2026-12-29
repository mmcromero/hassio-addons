import {decideAccessRequest,type AccessRequest} from "./api/client";

const make=<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string,className?:string)=>{
 const node=document.createElement(tag);
 if(text!==undefined)node.textContent=text;
 if(className)node.className=className;
 return node;
};
const wording={
 use:{title:(name:string)=>name,action:"Liberar",withValue:"Salvar e liberar",busy:"Liberando…",done:"Acesso liberado."},
 rotate:{title:(name:string)=>"Trocar o valor de "+name,action:"Trocar valor",withValue:"Trocar valor",busy:"Trocando…",done:"Valor trocado."},
 revoke:{title:(name:string)=>"Retirar acesso a "+name,action:"Retirar acesso",withValue:"Retirar acesso",busy:"Retirando…",done:"Acesso retirado."}
};

/** Pedidos completos preparados por agentes. Um clique do proprietário aplica tudo ou nada fica marcado como feito. */
export function createAccessRequestsPanel(changed:(message:string)=>Promise<void>){
 const element=make("section",undefined,"credential-presets access-requests");
 element.setAttribute("aria-labelledby","access-requests-title");
 const heading=make("div"),title=make("h2","Pedidos dos agentes");
 title.id="access-requests-title";
 heading.append(make("p","AGUARDANDO VOCÊ","eyebrow"),title,make("p","Confira quem vai usar e para quê. Um clique salva o valor e libera o acesso."));
 const list=make("div",undefined,"credential-preset-list");
 element.append(heading,list);element.hidden=true;
 const cards=new Map<string,{digest:string;node:HTMLElement}>();
 const notices=new Map<string,string>();
 let busy=false;

 function card(request:AccessRequest){
  const words=wording[request.action],node=make("article",undefined,"credential-preset access-request");
  const form=make("form");form.autocomplete="off";form.noValidate=true;
  form.append(make("h3",words.title(request.item?.name||request.credential)));
  const facts=make("dl");
  const fact=(term:string,value:string)=>{if(value){const row=make("div");row.append(make("dt",term),make("dd",value));facts.append(row);}};
  if(request.action==="use"){
   fact("Aplicativo que vai usar",request.consumer);
   fact("Quem pode pedir o uso",request.agents.join(", "));
   fact("Para quê",[request.item?.purpose,request.purposes.join(", ")].filter(Boolean).join(" · "));
   fact("Serviço e conta",[request.item?.provider,request.item?.service,request.item?.account].filter(Boolean).join(" · "));
  }else if(request.action==="revoke"){
   fact("Aplicativo",request.consumer);
   fact("Quem perde o acesso",request.agents.join(", ")||"O aplicativo e todos os agentes");
  }
  fact("Identificador",request.credential);
  form.append(facts);
  if(request.item?.notes)form.append(make("p",request.item.notes,"credential-risk-warning"));
  const guidance=request.needsValue&&request.item?.guidance;
  if(guidance){
   const link=make("a",guidance.buttonLabel,"btn");link.href=guidance.url;link.target="_blank";link.rel="noopener noreferrer";
   const steps=make("ol");steps.append(...guidance.steps.map(step=>make("li",step)));
   form.append(link,steps);
  }
  let field:HTMLInputElement|null=null;
  if(request.needsValue){
   const label=make("label",request.action==="rotate"?"Novo valor":"Valor secreto","credential-quick-secret");
   field=make("input");field.type="password";field.name="access-value";field.maxLength=8192;field.required=true;
   field.autocomplete="new-password";field.spellcheck=false;label.append(field);form.append(label);
  }
  const feedback=make("p",undefined,"access-request__feedback");feedback.setAttribute("role","status");
  feedback.textContent=notices.get(request.id)||"";notices.delete(request.id);
  const controls=make("div",undefined,"app-access-toolbar");
  const submit=make("button",field?words.withValue:words.action,"btn primary");submit.type="submit";
  const deny=make("button","Recusar","btn");deny.type="button";
  controls.append(submit,deny);form.append(feedback,controls);node.append(form);

  async function decide(operation:"approve"|"deny",button:HTMLButtonElement,busyText:string,done:string){
   if(busy)return;
   if(operation==="approve"&&field&&!field.value){feedback.textContent="Digite o valor.";field.focus();return;}
   busy=true;
   const text=button.textContent;
   submit.disabled=deny.disabled=true;if(field)field.disabled=true;
   button.textContent=busyText;button.setAttribute("aria-busy","true");feedback.textContent=busyText;
   try{
    await decideAccessRequest({operation,id:request.id,digest:request.digest,...(operation==="approve"&&field?{secret:field.value}:{})});
    if(field)field.value="";
    cards.delete(request.id);node.remove();
    busy=false;
    await changed(done);
   }catch(error){
    busy=false;
    feedback.textContent=error instanceof Error?error.message:"Não foi possível concluir. Tente de novo.";
    button.textContent=text;button.removeAttribute("aria-busy");
    submit.disabled=deny.disabled=false;if(field)field.disabled=false;
    // Uma etapa pode ter sido concluída: reler o pedido e manter o aviso no cartão novo.
    notices.set(request.id,feedback.textContent);
    await changed(feedback.textContent);
   }
  }
  form.addEventListener("submit",event=>{event.preventDefault();void decide("approve",submit,words.busy,words.done);});
  deny.addEventListener("click",()=>void decide("deny",deny,"Recusando…","Pedido recusado."));
  return node;
 }

 // Só troca o cartão que mudou, para não apagar o que está sendo digitado.
 function update(requests:AccessRequest[]){
  const ids=new Set(requests.map(request=>request.id));
  for(const [id,entry] of cards)if(!ids.has(id)){entry.node.remove();cards.delete(id);}
  for(const request of requests){
   const known=cards.get(request.id);
   if(known?.digest===request.digest)continue;
   const node=card(request);
   if(known)known.node.replaceWith(node);else list.append(node);
   cards.set(request.id,{digest:request.digest,node});
  }
  element.hidden=!cards.size;
 }
 const editing=()=>busy||[...element.querySelectorAll<HTMLInputElement>("input[type=password]")].some(input=>input.value!=="");
 return {element,update,editing};
}
