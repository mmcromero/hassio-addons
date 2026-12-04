type ToolInfo={id:string;displayName:string;integrationVersion:string;transport:string;independentPath:string;capabilities:string[]};
type Target=ToolInfo&{ingressBase:string;version:string|null};
const validId=(v:unknown):v is string=>typeof v==="string"&&/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(v);
export const validIngressBase=(v:unknown):v is string=>typeof v==="string"&&/^\/api\/hassio_ingress\/[A-Za-z0-9._~=-]{1,512}\/$/.test(v)&&!v.endsWith("/./")&&!v.endsWith("/../");
export function isToolInfo(value:unknown):value is ToolInfo{
 if(!value||typeof value!=="object")return false;
 const t=value as ToolInfo;
 return validId(t.id)&&typeof t.displayName==="string"&&t.displayName.length<=120&&t.integrationVersion==="1.0"&&t.transport==="ha-ingress"&&typeof t.independentPath==="string"&&/^\/[a-z0-9_]+$/.test(t.independentPath)&&Array.isArray(t.capabilities)&&t.capabilities.every(v=>typeof v==="string");
}
export function isTarget(value:unknown,info:ToolInfo):value is Target{
 return isToolInfo(value)&&value.id===info.id&&value.independentPath===info.independentPath&&validIngressBase((value as Target).ingressBase);
}
export function matchesHealth(value:unknown,id:string):boolean{
 if(!value||typeof value!=="object")return false;
 const h=value as Record<string,unknown>;
 return h.service===id&&h.contract==="1.0"&&h.mode==="embedded"&&h.ready===true;
}
function node<K extends keyof HTMLElementTagNameMap>(tag:K,text?:string,cls?:string):HTMLElementTagNameMap[K]{
 const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el;
}
function action(label:string,run:()=>void){const b=node("button",label,"btn primary");b.type="button";b.onclick=run;return b;}
function independent(info:ToolInfo){const a=node("a","Abrir independente","btn");a.href=info.independentPath;a.target="_blank";a.rel="noopener noreferrer";return a;}
async function readJSON(url:URL|string,signal:AbortSignal):Promise<unknown>{
 const response=await fetch(url,{method:"GET",headers:{Accept:"application/json"},credentials:"same-origin",cache:"no-store",redirect:"error",signal});
 if(!response.ok)throw Object.assign(new Error("Acesso indisponível"),{status:response.status});
 if(!response.headers.get("Content-Type")?.includes("application/json"))throw new Error("Resposta incompatível");
 return response.json();
}
export function mountTools(root:HTMLElement,id:string|null,navigate:(id:string|null)=>void):()=>void{
 let stopped=false,run=0,controller:AbortController|null=null,frame:HTMLIFrameElement|null=null,watch:ReturnType<typeof setInterval>|null=null,timeout:ReturnType<typeof setTimeout>|null=null;
 let info:ToolInfo|null=null;
 const heading=node("h2",id?"Central de ferramentas":"Ferramentas");heading.hidden=!!id;
 const status=node("p","Consultando ferramentas…","tools-status");status.setAttribute("role","status");
 const controls=node("div",undefined,"tools-actions"),content=node("div",undefined,"tools-content");controls.hidden=true;
 root.replaceChildren(heading,controls,status,content);
 function clear(){
  controller?.abort();controller=null;
  if(watch!==null){clearInterval(watch);watch=null;}
  if(timeout!==null){clearTimeout(timeout);timeout=null;}
  if(frame){frame.remove();frame=null;}
 }
 function fail(message:string){
  clear();root.classList.remove("tools-page-embedded");heading.hidden=false;controls.hidden=false;status.hidden=false;status.textContent=message;content.replaceChildren();
  controls.replaceChildren(action("Tentar novamente",()=>void start()));
  if(id){controls.prepend(action("Voltar às ferramentas",()=>navigate(null)));if(info)controls.append(independent(info));}
 }
 function messageFor(error:unknown){
  const code=(error as {status?:number})?.status;
  if(code===401||code===403)return "Sessão do Home Assistant expirada ou acesso não autorizado. Abra a interface independente ou recarregue o Portal após entrar no HA.";
  return "Ferramenta indisponível ou incompatível. O Portal continua disponível.";
 }
 async function start(){
  clear();const seq=++run;const abort=new AbortController();controller=abort;
  const active=()=>!stopped&&seq===run&&!abort.signal.aborted;
  content.replaceChildren();controls.replaceChildren();root.classList.remove("tools-page-embedded");heading.hidden=!!id;controls.hidden=true;status.hidden=false;status.textContent="Consultando ferramentas…";
  timeout=setTimeout(()=>{if(active())fail("A ferramenta não respondeu. Tente novamente.")},20000);
  try{
   const raw=await readJSON(new URL("api/v1/tools",document.baseURI),abort.signal) as {tools?:unknown};
   if(!active())return;
   if(!Array.isArray(raw?.tools))throw new Error("Registro inválido");
   const list=raw.tools.filter(isToolInfo);
   if(!id){
    if(timeout!==null){clearTimeout(timeout);timeout=null;}
    status.textContent=list.length?"Selecione uma ferramenta.":"Nenhuma ferramenta cadastrada.";
    for(const tool of list){
     const card=node("ds-card" as keyof HTMLElementTagNameMap) as HTMLElement;card.className="tools-card";
     card.append(node("h3",tool.displayName),node("p","Interface integrada e acesso independente."),action("Abrir ferramenta",()=>navigate(tool.id)),independent(tool));content.append(card);
    }
    return;
   }
   info=list.find(t=>t.id===id)||null;
   if(!info){fail("Ferramenta não cadastrada.");return;}
   const selected=info;
   heading.textContent=selected.displayName;heading.hidden=true;
   const target=await readJSON(new URL("api/v1/tools/"+selected.id,document.baseURI),abort.signal);
   if(!active())return;
   if(!isTarget(target,selected))throw new Error("Destino incompatível");
   const base=target.ingressBase;
   async function probe(signal:AbortSignal){
    const h=await readJSON(base+"embedded/health",signal);
    if(!matchesHealth(h,selected.id))throw new Error("Contrato incompatível");
   }
   await probe(abort.signal); // Gate: real browser cookie and target authorization, no token handling.
   if(!active())return;
   status.textContent="Abrindo ferramenta…";
   const embedded=node("iframe",undefined,"tools-frame");frame=embedded;
   embedded.title=selected.displayName;
   embedded.setAttribute("allow","fullscreen");
   embedded.setAttribute("allowfullscreen","");
   embedded.setAttribute("sandbox","allow-scripts allow-same-origin allow-downloads");
   embedded.referrerPolicy="no-referrer";
   // Same-origin sandbox is not a security boundary. Target server enforces the embedded allowlist.
   embedded.onload=()=>{
    if(!active()||frame!==embedded)return;
    try{
     const w=embedded.contentWindow,d=embedded.contentDocument;
     if(!w||w.location.origin!==location.origin||w.location.pathname!==base+"embedded/"||d?.body?.dataset.portalEmbedded!=="1")throw new Error("Frame incompatível");
     if(timeout!==null){clearTimeout(timeout);timeout=null;}
     heading.hidden=true;controls.replaceChildren();controls.hidden=true;status.hidden=true;root.classList.add("tools-page-embedded");
     if(watch!==null)clearInterval(watch);
     watch=setInterval(()=>{
      if(!active()||document.hidden)return;
      void probe(abort.signal).catch(error=>{if(active())fail(messageFor(error));});
     },60000);
    }catch{fail("A incorporação autenticada não foi confirmada. Abra a interface independente ou tente novamente.");}
   };
   embedded.onerror=()=>{if(active())fail("Não foi possível abrir a ferramenta.");};
   embedded.src=base+"embedded/";
   content.append(embedded);
  }catch(error){if(active())fail(messageFor(error));}
 }
 void start();
 return ()=>{stopped=true;++run;clear();root.replaceChildren();};
}
