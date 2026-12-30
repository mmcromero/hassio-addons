// Identidades exatas do registro de agentes do MCP Universal (manual_access.AGENTS).
// A seleção não concede acesso; o proprietário confirma no formulário existente.
export const UNIVERSAL_AGENTS=["Dot","Claude","Muse","Antigravity"] as const;
export function agentPicker(){
 const group=document.createElement("fieldset");group.className="central-agent-picker";
 const legend=document.createElement("legend");legend.textContent="Agente";group.append(legend);
 const options=document.createElement("div");options.className="central-agent-options";group.append(options);
 let selected="";
 for(const agent of UNIVERSAL_AGENTS){
  const choice=document.createElement("button");choice.type="button";choice.className="btn";choice.textContent=agent;choice.setAttribute("aria-pressed","false");
  choice.addEventListener("click",()=>{selected=agent;for(const b of options.querySelectorAll("button"))b.setAttribute("aria-pressed",String(b===choice));});options.append(choice);
 }
 return {element:group,selected:()=>selected};
}
