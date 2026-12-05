import {INVENTORY_REQUEST_BYTES,INVENTORY_SECRET_BYTES} from "./credential-admin.mjs";

const PROFILE_ID=/^[a-f0-9]{32}$/;
const OWNER_PRINCIPAL=/^[a-f0-9]{32}$/;

const fail=(status,code,message)=>{throw Object.assign(new Error(message),{status,code});};

function slug(value,fallback="other"){
 const result=String(value??"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"")
  .toLowerCase().replace(/[^a-z0-9_-]+/g,"-").replace(/^-+|-+$/g,"").slice(0,80);
 return result||fallback;
}

/**
 * Stores a single-line secret through the owner-only OpenBao intake.
 * The catalog receives metadata and a vault reference only; never the secret.
 */
export async function storeOwnerCredential({catalog,externalProfileAdmin,principal,input,secret}){
 if(!OWNER_PRINCIPAL.test(String(principal??"")))fail(403,"ADMIN_FORBIDDEN","Sessão administrativa não autorizada.");
 if(typeof externalProfileAdmin?.ownerInventory!=="function")fail(503,"OPENBAO_OWNER_INTAKE_UNAVAILABLE","A entrada segura do OpenBao ainda não está habilitada.");
 if(!input||typeof input!=="object"||Array.isArray(input))fail(400,"CREDENTIAL_INPUT_INVALID","Registro de credencial inválido.");
 if(typeof secret!=="string"||!secret||Buffer.byteLength(secret)>INVENTORY_SECRET_BYTES||
    /[\u0000-\u001f\u007f]/.test(secret)||
    Buffer.byteLength(JSON.stringify({operation:"inventory_store",principal,profile:"0".repeat(32),value:secret}))>INVENTORY_REQUEST_BYTES)
  fail(400,"CREDENTIAL_SECRET_INVALID","O segredo deve caber no limite de 8.192 bytes e no tamanho máximo da solicitação JSON.");
 const ownerInventory=externalProfileAdmin.ownerInventory;
 const inventory=await ownerInventory({operation:"inventory_list",principal});
 const current=await catalog.list();
 const existing=input.id?current.items.find(item=>item.id===input.id):null;
 if(input.id&&!existing)fail(404,"CREDENTIAL_NOT_FOUND","Credencial não encontrada.");
 if(existing?.vaultState==="stored")fail(409,"CREDENTIAL_ALREADY_STORED","Este registro já possui segredo armazenado. Para rotacionar, crie um novo registro e preserve o anterior.");
 if(existing?.vaultItemId){
  if(stateOf(inventory,existing.vaultItemId)==="stored"){
   const completed=await catalog.save({...existing,vaultState:"stored",vaultVersion:1});
   return {item:completed.item,action:completed.action,vault:{state:"stored",version:1}};
  }
  fail(409,"OPENBAO_CREDENTIAL_STORE_UNCONFIRMED","O registro já está vinculado ao OpenBao. Consulte o estado antes de qualquer nova gravação.");
 }
 if(inventory?.status!==200||inventory.data?.write_enabled!==true||!Array.isArray(inventory.data?.credentials))
  fail(503,"OPENBAO_INVENTORY_NOT_READY","O cofre não está liberado para gravação. Nenhum segredo foi enviado ao OpenBao.");

 const safeInput={...input,id:existing?.id||input.id||undefined,
  vaultItemName:existing?.vaultItemName||"",vaultItemId:existing?.vaultItemId||"",
  vaultState:"pending",vaultVersion:existing?.vaultVersion||0};
 delete safeInput.secret;
 const saved=await catalog.save(safeInput);
 const item=saved.item;
 const service=slug(item.provider||item.service||"other");
 const consumer="owner-inventory";
 const credential="cred-"+item.id.replace(/-/g,"").toLowerCase();
 const contract={service,consumer,credential,label:item.name.slice(0,120),
  purpose:(item.purpose||"Registro de credencial").slice(0,120),scope:["owner-inventory"]};

 const prepared=await ownerInventory({operation:"inventory_register",principal,contract});
 if(prepared?.status!==200||prepared.data?.state!=="prepared"||!PROFILE_ID.test(prepared.data?.id||"")){
  await catalog.save({...item,vaultState:"unconfirmed"});
  fail(503,"OPENBAO_PROFILE_PREPARATION_UNCONFIRMED","O perfil de armazenamento não foi confirmado. O segredo não foi enviado.");
 }
 const profileId=prepared.data.id;
 const linked={...item,vaultItemName:service+"/"+consumer+"/"+credential,
  vaultItemId:profileId,vaultState:"unconfirmed",vaultVersion:0};

 const afterRegister=await ownerInventory({operation:"inventory_list",principal});
 const initialState=stateOf(afterRegister,profileId);
 if(initialState==="stored"){
  const completed=await catalog.save({...linked,vaultState:"stored",vaultVersion:1});
  return {item:completed.item,action:saved.action,vault:{state:"stored",version:1}};
 }
 if(afterRegister?.status!==200||afterRegister.data?.write_enabled!==true||initialState!=="empty"){
  fail(503,"OPENBAO_ITEM_STATE_UNAVAILABLE","O estado do item no OpenBao não pôde ser confirmado. Não repita a gravação sem consultar o catálogo.");
 }

 // Persist the attempt before handing the value to the transport.
 await catalog.save(linked);
 const request={operation:"inventory_store",principal,profile:profileId,value:secret};
 let stored;
 try{stored=await ownerInventory(request);}
 catch{/* A transport error can arrive after OpenBao has committed the write. */}
 finally{request.value="";secret="";}
 const receipt=stored?.status===200&&stored.data?.state==="stored"&&stored.data?.version===1&&stored.data?.id===profileId;
 if(receipt||await reconcile(ownerInventory,principal,profileId)){
  const completed=await catalog.save({...linked,vaultState:"stored",vaultVersion:1});
  return {item:completed.item,action:saved.action,vault:{state:"stored",version:1}};
 }
 fail(503,"OPENBAO_CREDENTIAL_STORE_UNCONFIRMED","A gravação não foi confirmada. Consulte o estado no catálogo antes de tentar novamente.");
}

function stateOf(reply,profileId){
 if(reply?.status!==200||!Array.isArray(reply.data?.credentials))return undefined;
 return reply.data.credentials.find(row=>row?.id===profileId)?.state;
}

async function reconcile(ownerInventory,principal,profileId){
 try{
  return stateOf(await ownerInventory({operation:"inventory_list",principal}),profileId)==="stored";
 }catch{
  return false;
 }
}
