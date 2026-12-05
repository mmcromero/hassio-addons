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
 if(typeof secret!=="string"||secret.length<1||secret.length>8192||/[\u0000-\u001f\u007f]/.test(secret))fail(400,"CREDENTIAL_SECRET_INVALID","O segredo deve ser um valor de uma linha, com até 8.192 caracteres.");
 const ownerInventory=externalProfileAdmin.ownerInventory;
 const inventory=await ownerInventory({operation:"inventory_list",principal});
 if(inventory.status!==200||inventory.data?.write_enabled!==true||!Array.isArray(inventory.data?.credentials))
  fail(503,"OPENBAO_INVENTORY_NOT_READY","O cofre não está liberado para gravação. Nenhum segredo foi enviado ao OpenBao.");

 const current=await catalog.list();
 const existing=input.id?current.items.find(item=>item.id===input.id):null;
 if(input.id&&!existing)fail(404,"CREDENTIAL_NOT_FOUND","Credencial não encontrada.");
 if(existing?.vaultState==="stored")fail(409,"CREDENTIAL_ALREADY_STORED","Este registro já possui segredo armazenado. Para rotacionar, crie um novo registro e preserve o anterior.");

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
 if(prepared.status!==200||!PROFILE_ID.test(prepared.data?.id||"")){
  await catalog.save({...item,vaultState:"unconfirmed"});
  fail(503,"OPENBAO_PROFILE_PREPARATION_UNCONFIRMED","O perfil de armazenamento não foi confirmado. O segredo não foi enviado.");
 }
 const profileId=prepared.data.id;
 if(item.vaultItemId&&item.vaultItemId!==profileId)
  fail(409,"OPENBAO_REFERENCE_MISMATCH","A referência do cofre diverge do registro. Gravação interrompida.");
 const linked=await catalog.save({...item,vaultItemName:service+"/"+consumer+"/"+credential,
  vaultItemId:profileId,vaultState:"pending",vaultVersion:0});

 const afterRegister=await ownerInventory({operation:"inventory_list",principal});
 const existingVault=afterRegister.data?.credentials?.find(row=>row?.id===profileId);
 if(existingVault?.state==="stored"){
  const completed=await catalog.save({...linked.item,vaultState:"stored",vaultVersion:1});
  return {item:completed.item,action:saved.action,vault:{state:"stored",version:1}};
 }
 if(afterRegister.status!==200||afterRegister.data?.write_enabled!==true||existingVault?.state!=="empty"){
  await catalog.save({...linked.item,vaultState:"unconfirmed"});
  fail(503,"OPENBAO_ITEM_STATE_UNAVAILABLE","O estado do item no OpenBao não pôde ser confirmado. Não repita a gravação sem consultar o catálogo.");
 }

 const request={operation:"inventory_store",principal,profile:profileId,value:secret};
 let stored;
 try{stored=await ownerInventory(request);}
 finally{request.value="";secret="";}
 if(stored.status===200&&stored.data?.state==="stored"&&stored.data?.version===1){
  const completed=await catalog.save({...linked.item,vaultState:"stored",vaultVersion:1});
  return {item:completed.item,action:saved.action,vault:{state:"stored",version:1}};
 }

 const reconciliation=await ownerInventory({operation:"inventory_list",principal});
 const confirmed=reconciliation.data?.credentials?.find(row=>row?.id===profileId);
 if(confirmed?.state==="stored"){
  const completed=await catalog.save({...linked.item,vaultState:"stored",vaultVersion:1});
  return {item:completed.item,action:saved.action,vault:{state:"stored",version:1}};
 }
 await catalog.save({...linked.item,vaultState:"unconfirmed"});
 fail(503,"OPENBAO_CREDENTIAL_STORE_UNCONFIRMED","A gravação não foi confirmada. Consulte o estado no catálogo antes de tentar novamente.");
}
