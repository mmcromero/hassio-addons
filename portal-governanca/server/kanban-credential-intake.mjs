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
function findKanbanInventoryRow(rows,id,profileId){
 return rows.find(row=>row?.id===profileId)??rows.find(row=>row?.credential===id);
}

export function kanbanInventoryItems(rows){
 return Object.values(definitions).flatMap(definition=>{
  const credentialId=definition.credential;
  const id=kanbanCredentialProfileId(credentialId);
  const row=findKanbanInventoryRow(rows,credentialId,id);
  if(!row)return [];
  const state=row.id===id&&row.credential===credentialId&&["empty","unconfirmed","stored"].includes(row.state)
   ?row.state:"unavailable";
  return [{id,credentialId,label:definition.label,state}];
 });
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


const safeRemoteCode=value=>typeof value==="string"&&/^[A-Z0-9_]{1,64}$/.test(value)?value:undefined;
const intakeFailure=(status,code,stage,message)=>Object.assign(new Error(message),{status,code,stage,diagnosticLogged:true});

export async function persistKanbanCredential({catalog,ownerInventory,principal,payload,onDiagnostic=()=>{}}={}){
 let input=null;
 const report=(event,stage,details={})=>{try{onDiagnostic({component:"kanban-credential-intake",event,stage,...details});}catch{}};
 const fail=(status,code,stage,message,details={})=>{
  report("failed",stage,{status,code,...details});
  throw intakeFailure(status,code,stage,message);
 };
 try{
  if(!/^[a-f0-9]{32}$/.test(String(principal??"")))fail(403,"ADMIN_FORBIDDEN","owner_session","Sessão administrativa não autorizada.");
  if(typeof ownerInventory!=="function")fail(503,"OPENBAO_OWNER_INTAKE_UNAVAILABLE","transport","A entrada segura do OpenBao ainda não está habilitada.");
  if(!catalog||typeof catalog.list!=="function"||typeof catalog.save!=="function")fail(503,"KANBAN_CREDENTIAL_CATALOG_UNAVAILABLE","catalog","O catálogo de credenciais está indisponível.");
  input=validateKanbanCredentialRequest(payload);
  if(!input)fail(400,"KANBAN_CREDENTIAL_INPUT_INVALID","validation","O PAT ou a validade informada não passou na validação.");
  const profileId=kanbanCredentialProfileId(input.credentialId);
  const readInventory=async stage=>{
   let response;
   try{response=await ownerInventory({operation:"inventory_list",principal});}
   catch{fail(503,"KANBAN_INVENTORY_READ_FAILED",stage,"Não foi possível consultar o estado do inventário no OpenBao.");}
   if(response?.status!==200||!Array.isArray(response.data?.credentials))
    fail(503,"KANBAN_INVENTORY_READ_FAILED",stage,"Não foi possível consultar o estado do inventário no OpenBao.",{remoteStatus:Number.isInteger(response?.status)?response.status:0});
   report("confirmed",stage,{records:response.data.credentials.length});
   return response.data;
  };
  const requireWrite=(inventory,stage)=>{
   if(inventory.write_enabled!==true)
    fail(503,"KANBAN_OPENBAO_NOT_READY",stage,"O OpenBao não está liberado para gravação. Confira o estado antes de inserir o PAT.");
  };
  const findRow=inventory=>findKanbanInventoryRow(inventory.credentials,input.credentialId,profileId);
  let inventory=await readInventory("inventory_list_before");
  let row=findRow(inventory);
  if(row&&row.id!==profileId)fail(409,"KANBAN_REFERENCE_MISMATCH","inventory_list_before","A referência do item no OpenBao não corresponde ao contrato Kanban G6.");
  if(row&&(row.credential!==input.credentialId||row.state==="unavailable"))fail(503,"KANBAN_CREDENTIAL_STATE_UNAVAILABLE","inventory_list_before","O estado do item no OpenBao não pôde ser confirmado. Não reenvie o PAT.");
  let alreadyStored=row?.state==="stored";
  if(!alreadyStored)requireWrite(inventory,"inventory_list_before");
  if(!row||row.state==="unconfirmed"){
   report("started","inventory_register");
   let prepared;
   try{prepared=await ownerInventory({operation:"inventory_register",principal,contract:kanbanCredentialContract(input.credentialId)});}
   catch{prepared=null;}
   if(prepared?.status===200&&prepared.data?.id===profileId&&prepared.data?.state==="prepared"){
    report("confirmed","inventory_register");
   }else{
    report("reconciling","inventory_register",{remoteStatus:Number.isInteger(prepared?.status)?prepared.status:0,remoteCode:safeRemoteCode(prepared?.error)});
   }
   const stage="inventory_register_reconcile";
   inventory=await readInventory(stage);
   row=findRow(inventory);
   if(row&&row.id!==profileId)fail(409,"KANBAN_REFERENCE_MISMATCH",stage,"A referência do item no OpenBao não corresponde ao contrato Kanban G6.");
   if(row?.credential===input.credentialId&&row.state==="stored")alreadyStored=true;
   else if(row?.credential===input.credentialId&&row.state==="empty"){
    requireWrite(inventory,stage);
    report("confirmed",stage,{state:"empty"});
   }else{
    fail(503,"KANBAN_PROFILE_PREPARATION_UNCONFIRMED",stage,"A preparação do perfil não foi confirmada. O PAT não foi enviado ao OpenBao.");
   }
  }else if(row?.state==="empty"){
   report("confirmed","inventory_profile_ready",{state:"empty"});
  }else if(row?.state==="stored"){
   report("confirmed","inventory_profile_ready",{state:"stored"});
  }else{
   fail(503,"KANBAN_CREDENTIAL_STATE_UNAVAILABLE","inventory_list_before","O estado do item no OpenBao é desconhecido. Não reenvie o PAT.");
  }
  let current;
  try{current=await catalog.list();}
  catch{fail(503,"KANBAN_CREDENTIAL_CATALOG_UNAVAILABLE","catalog_read","Não foi possível ler o catálogo de credenciais.");}
  if(!Array.isArray(current?.items))fail(503,"KANBAN_CREDENTIAL_CATALOG_UNAVAILABLE","catalog_read","Não foi possível ler o catálogo de credenciais.");
  const existingRecord=current.items.find(item=>item.vaultItemId===profileId);
  const metadataBase=kanbanCredentialMetadata(input.credentialId,profileId,input.expiresAt||existingRecord?.expiresAt||"",existingRecord?.id||"");
  if(!metadataBase)fail(500,"KANBAN_CREDENTIAL_METADATA_INVALID","catalog_prepare","Os metadados fixos do PAT Kanban G6 são inválidos.");
  const metadata=existingRecord?{...existingRecord,...metadataBase,expiresAt:input.expiresAt||existingRecord.expiresAt||""}:metadataBase;
  const saveStored=async({pendingRecord=null,wasAlreadyStored=false,recoveredAfterAmbiguousResponse=false}={})=>{
   let completed;
   try{
    completed=await catalog.save({...metadata,id:pendingRecord?.item?.id||existingRecord?.id||metadata.id,
     status:"active",vaultState:"stored",vaultVersion:1,
     notes:"Armazenada no OpenBao (versão 1). O valor não é retornado ao Portal e não há distribuição automática."});
   }catch{
    fail(503,"KANBAN_CREDENTIAL_METADATA_FINALIZE_FAILED","catalog_finalize","O OpenBao confirmou o armazenamento, mas o catálogo não concluiu a atualização. Não envie o PAT novamente; atualize o catálogo.");
   }
   if(!completed?.item)fail(503,"KANBAN_CREDENTIAL_METADATA_FINALIZE_FAILED","catalog_finalize","O OpenBao confirmou o armazenamento, mas o catálogo não concluiu a atualização. Não envie o PAT novamente; atualize o catálogo.");
   const stage=wasAlreadyStored?"inventory_existing_stored":recoveredAfterAmbiguousResponse?"inventory_store_reconcile":"inventory_store";
   report("confirmed",stage,{version:1,alreadyStored:wasAlreadyStored,recoveredAfterAmbiguousResponse});
   return {credentialId:input.credentialId,state:"stored",version:1,item:completed.item,action:completed.action,alreadyStored:wasAlreadyStored,recoveredAfterAmbiguousResponse};
  };
  if(alreadyStored)return await saveStored({wasAlreadyStored:true});
  let saved;
  try{saved=await catalog.save({...metadata,vaultState:"pending",vaultVersion:0});}
  catch{fail(503,"KANBAN_CATALOG_PENDING_SAVE_FAILED","catalog_pending","Não foi possível preparar o registro no catálogo. O PAT não foi enviado ao OpenBao.");}
  if(!saved?.item?.id)fail(503,"KANBAN_CATALOG_PENDING_SAVE_FAILED","catalog_pending","Não foi possível preparar o registro no catálogo. O PAT não foi enviado ao OpenBao.");
  report("started","inventory_store");
  const storeRequest={operation:"inventory_store",principal,profile:profileId,value:input.value};
  let stored;
  try{stored=await ownerInventory(storeRequest);}
  catch{stored=null;}
  finally{storeRequest.value="";input.value="";if(payload&&typeof payload==="object")payload.value="";}
  if(stored?.status===200&&stored.data?.state==="stored"&&stored.data?.version===1)return await saveStored({pendingRecord:saved});
  report("reconciling","inventory_store",{remoteStatus:Number.isInteger(stored?.status)?stored.status:0,remoteCode:safeRemoteCode(stored?.error)});
  inventory=await readInventory("inventory_store_reconcile");
  row=findRow(inventory);
  if(row&&row.id!==profileId)fail(409,"KANBAN_REFERENCE_MISMATCH","inventory_store_reconcile","A referência do item no OpenBao não corresponde ao contrato Kanban G6.");
  if(row?.credential===input.credentialId&&row.state==="stored")return await saveStored({pendingRecord:saved,recoveredAfterAmbiguousResponse:true});
  if(row?.credential!==input.credentialId||row.state!=="empty")fail(503,"KANBAN_CREDENTIAL_STATE_UNAVAILABLE","inventory_store_reconcile","O estado do item no OpenBao não pôde ser confirmado. Não reenvie o PAT.");
  fail(503,"KANBAN_CREDENTIAL_STORE_UNCONFIRMED","inventory_store","O OpenBao não confirmou a gravação. O estado foi consultado e continua sem confirmação. Não repita o envio às cegas.",{remoteStatus:Number.isInteger(stored?.status)?stored.status:0,remoteCode:safeRemoteCode(stored?.error)});
 }finally{
  if(input)input.value="";
  if(payload&&typeof payload==="object")payload.value="";
 }
}
