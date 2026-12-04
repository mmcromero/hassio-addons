import {createHash} from "node:crypto";

const definitions={
 "github-pat-positive":{
  credential:"github-pat-positive",
  label:"GitHub PAT positivo — Kanban G6",
  purpose:"Acesso positivo à API GraphQL do GitHub para o repositório privado de homologação e Projects V2",
  scope:["project","repo"],
  scopeLabel:"repo + project"
 },
 "github-pat-negative":{
  credential:"github-pat-negative",
  label:"GitHub PAT negativo — Kanban G6",
  purpose:"Controle negativo: comprovar que project sem repo não acessa o conteúdo do repositório privado",
  scope:["project"],
  scopeLabel:"project (sem repo)"
 }
};
const DATE=/^\d{4}-\d{2}-\d{2}$/;

export function kanbanCredentialDefinition(id){
 return typeof id==="string"?definitions[id]??null:null;
}
export function kanbanCredentialContract(id){
 const definition=kanbanCredentialDefinition(id);
 if(!definition)return null;
 return {service:"github",consumer:"kanban-g6",credential:definition.credential,
  label:definition.label,purpose:definition.purpose,scope:[...definition.scope]};
}
export function kanbanCredentialProfileId(id){
 const contract=kanbanCredentialContract(id);
 if(!contract)return null;
 const path="external-credentials/data/"+contract.service+"/"+contract.consumer+"/"+contract.credential;
 return createHash("sha256").update(path,"ascii").digest("hex").slice(0,32);
}
export function validateKanbanCredentialRequest(input){
 if(!input||typeof input!=="object"||Array.isArray(input)||
  Object.keys(input).some(key=>!["credentialId","value","expiresAt"].includes(key)))return null;
 const definition=kanbanCredentialDefinition(input.credentialId);
 if(!definition||typeof input.value!=="string"||input.value.length<1||input.value.length>8192||
  /[\u0000-\u001f\u007f]/.test(input.value))return null;
 const expiresAt=input.expiresAt??"";
 if(typeof expiresAt!=="string"||(expiresAt&&!DATE.test(expiresAt)))return null;
 if(expiresAt){
  const time=Date.parse(expiresAt+"T00:00:00.000Z");
  if(!Number.isFinite(time)||new Date(time).toISOString().slice(0,10)!==expiresAt)return null;
 }
 return {credentialId:input.credentialId,value:input.value,expiresAt};
}
export function kanbanCredentialMetadata(id,profileId,expiresAt,existingId=""){
 const definition=kanbanCredentialDefinition(id);
 if(!definition||typeof profileId!=="string"||!/^[a-f0-9]{32}$/.test(profileId))return null;
 return {
  id:existingId,name:definition.label,type:"api_token",provider:"GitHub",service:"GitHub Projects V2",
  purpose:definition.purpose,account:"mmcromero",scope:definition.scopeLabel,
  projectIds:[],consumers:["Portal de Governança — MCP Kanban G6"],
  environment:"homologação G6",configLocation:"Portal de Governança > Credenciais > Kanban G6",
  vaultItemName:definition.credential,vaultItemId:profileId,expiresAt:expiresAt||"",
  status:"unknown",responsible:"Proprietário",
  rotationMethod:"Rotação controlada: novo registro no OpenBao; não sobrescrever o valor existente.",
  revokeUrl:"https://github.com/settings/tokens",
  notes:"Entrada manual do proprietário. Segredo armazenado no OpenBao; sem distribuição automática."
 };
}
