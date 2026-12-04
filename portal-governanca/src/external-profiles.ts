import type {ExternalProfileReceipt} from "./api/client";

const operations=[
 ["list","Consultar perfis"],["register","Preparar perfil"],["store","Armazenar credencial"],
 ["authorize","Autorizar consumo"],["suspend","Suspender consumo"]
];
const states:Record<string,string>={
 empty:"Aguardando credencial",stored:"Armazenada",authorized:"Consumo autorizado",
 suspended:"Suspensa",expired:"Expirada",unconfirmed:"Preparação incompleta",unavailable:"Indisponível",
 prepared:"Perfil preparado",active:"Consumo autorizado"
};

export function externalProfilesPanel(){
 return `<details class="credential-editor"><summary>Credenciais externas no OpenBao</summary>
  <form class="credential-form" method="post" data-external-profiles autocomplete="off">
   <fieldset disabled>
    <div class="credential-form-grid">
     <label>Operação <select name="operation">${operations.map(([id,label])=>`<option value="${id}">${label}</option>`).join("")}</select></label>
     <label data-profile hidden>ID do perfil <input name="profile" list="external-profile-ids" maxlength="32" pattern="[a-f0-9]{32}"></label>
     <label data-store hidden>Valor da credencial <input type="password" data-external-value maxlength="8192" autocomplete="off"></label>
     <label>Confirmação administrativa <input type="password" data-external-proof required maxlength="256" autocomplete="off"></label>
    </div>
    <fieldset class="credential-form-grid" data-contract hidden disabled>
     <legend>Contrato do consumidor</legend>
     <label>Serviço <input name="service" maxlength="80" required pattern="[a-z0-9][a-z0-9_\\-]{0,79}"></label>
     <label>Consumidor <input name="consumer" maxlength="80" required pattern="[a-z0-9][a-z0-9_\\-]{0,79}"></label>
     <label>Identificador da credencial <input name="credential" maxlength="80" required pattern="[a-z0-9][a-z0-9_\\-]{0,79}"></label>
     <label>Nome do perfil <input name="label" maxlength="120" required></label>
     <label>Finalidade <input name="purpose" maxlength="120" required></label>
     <label>Audiência <input name="audience" maxlength="80" required pattern="[a-z0-9][a-z0-9_\\-]{0,79}"></label>
     <label>Escopos (separados por vírgulas) <input name="scope" maxlength="648" required></label>
     <label>SHA-256 do certificado do consumidor <input name="fingerprint" pattern="[a-f0-9]{64}" required maxlength="64"></label>
     <label>Validade <input name="expires_at" type="datetime-local" required></label>
    </fieldset>
    <datalist id="external-profile-ids"></datalist>
    <p>Para substituir uma credencial, prepare um novo identificador, confirme o consumo e suspenda o perfil anterior.</p>
    <button class="btn primary" type="submit">Executar</button>
   </fieldset>
   <output aria-live="polite" data-external-result></output>
   <ul data-external-list></ul>
  </form></details>`;
}

export function mountExternalProfiles(form:HTMLFormElement,send:(input:Record<string,unknown>)=>Promise<ExternalProfileReceipt>){
 const fields=form.querySelector<HTMLFieldSetElement>("fieldset")!;
 const contract=form.querySelector<HTMLFieldSetElement>("[data-contract]")!;
 const operation=form.querySelector<HTMLSelectElement>('[name="operation"]')!;
 const profile=form.querySelector<HTMLInputElement>('[name="profile"]')!;
 const value=form.querySelector<HTMLInputElement>("[data-external-value]")!;
 const proof=form.querySelector<HTMLInputElement>("[data-external-proof]")!;
 const result=form.querySelector<HTMLOutputElement>("[data-external-result]")!;
 const list=form.querySelector<HTMLUListElement>("[data-external-list]")!;
 const ids=form.querySelector<HTMLDataListElement>("datalist")!;
 function sync(){
  const hasProfile=["store","authorize","suspend"].includes(operation.value);
  profile.closest("label")!.hidden=!hasProfile;
  profile.required=hasProfile;
  const storing=operation.value==="store";
  value.closest("label")!.hidden=!storing;
  value.required=storing;
  value.value="";
  contract.hidden=contract.disabled=operation.value!=="register";
 }
 operation.addEventListener("change",sync);
 form.addEventListener("submit",async event=>{
  event.preventDefault();
  if(fields.disabled)return;
  const action=operation.value;
  const data=new FormData(form);
  const input:Record<string,unknown>={operation:action,reauth:proof.value};
  if(action==="register"){
   const metadata=Object.fromEntries([...data].filter(([name])=>name!=="operation"&&name!=="profile"));
   input.contract={...metadata,
    scope:[...new Set(String(metadata.scope).split(",").map(s=>s.trim()).filter(Boolean))].sort(),
    expires_at:Math.floor(new Date(String(metadata.expires_at)).getTime()/1000)};
  }else if(action!=="list"){
   input.profile=profile.value;
   if(action==="store")input.value=value.value;
  }
  value.value=proof.value="";
  fields.disabled=true;
  result.textContent="Aguardando confirmação do cofre…";
  try{
   const pending=send(input);
   delete input.value;
   delete input.reauth;
   const reply=await pending;
   if(reply.profiles){
    list.replaceChildren(...reply.profiles.map(row=>{
     const li=document.createElement("li");
     li.textContent=`${row.label} · ${states[row.state]??"Indisponível"} · ${row.id}`;
     return li;
    }));
    ids.replaceChildren(...reply.profiles.map(row=>new Option(row.label,row.id)));
   }
   if(reply.id)profile.value=reply.id;
   result.textContent=reply.state?(states[reply.state]??"Operação confirmada."):"Consulta confirmada.";
  }catch{
   result.textContent="Operação sem confirmação. Consulte os perfis antes de tentar de novo.";
  }finally{fields.disabled=false;}
 });
 sync();
 fields.disabled=false;
}
