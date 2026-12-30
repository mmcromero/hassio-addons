import {createHash,randomUUID,X509Certificate} from "node:crypto";
import {join} from "node:path";
import {actorId,exact,matches,openDeliveryDatabase,pinOf,purposeId,readPrivateFile,slug} from "../clients/delivery-protocol.mjs";
import {sharedReceipt,sharedRequest} from "./shared-credentials.mjs";

// Um agente descreve o pedido inteiro; só o proprietário o aplica. Nada aqui
// guarda ou devolve valores, e a impressão do certificado do aplicativo vem do
// provisionamento da Central, nunca do agente.
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const MAX_PENDING=100;
const fail=(status,code,message="Operação não confirmada.")=>{throw Object.assign(new Error(message),{status,code,stage:"access_request"});};
const unique=(value,pattern)=>Array.isArray(value)&&value.length>=1&&value.length<=8&&
 value.every(x=>matches(pattern,x))&&new Set(value).size===value.length?[...value].sort():null;

export const accessSchema={
 type:"object",
 description:"Pedido completo, aprovado pelo proprietário em um único clique. action=use: libera o aplicativo consumer a usar credential nas finalidades purposes, a pedido dos agentes agents. Com name e type cria a credencial junto; sem eles, usa uma já compartilhada (credential) ou uma do catálogo (credentialId, de credential_list). action=rotate: pede ao proprietário um valor novo. action=revoke: retira os agentes informados ou, sem agents, todo o acesso do aplicativo. Estados: awaiting_owner, stored (aprovado e aplicado) e closed (recusado ou cancelado).",
 properties:{
  action:{type:"string",enum:["use","rotate","revoke"]},
  credential:{type:"string",pattern:slug.source,description:"Identificador estável usado pelos aplicativos."},
  credentialId:{type:"string",pattern:UUID.source},
  consumer:{type:"string",pattern:slug.source,description:"Aplicativo já provisionado na Central."},
  purposes:{type:"array",minItems:1,maxItems:8,items:{type:"string",pattern:purposeId.source}},
  agents:{type:"array",minItems:1,maxItems:8,items:{type:"string",pattern:actorId.source}}
 },
 required:["action","credential"],additionalProperties:false
};

function normalize(input,hasMetadata){
 const invalid=()=>fail(400,"INVALID_CREDENTIAL","Pedido de acesso inválido.");
 if(!input||typeof input!=="object"||Array.isArray(input)||!matches(slug,input.credential))invalid();
 const {action,credential,credentialId="",consumer=""}=input;
 const keys=Object.keys(input).sort().join(",");
 if(action==="rotate"&&!hasMetadata&&keys==="action,credential")
  return {action,credential,credentialId:"",consumer:"",purposes:[],agents:[]};
 if(!matches(slug,consumer))invalid();
 if(action==="revoke"&&!hasMetadata&&["action,consumer,credential","action,agents,consumer,credential"].includes(keys)){
  const agents=input.agents===undefined?[]:unique(input.agents,actorId);
  return agents?{action,credential,credentialId:"",consumer,purposes:[],agents}:invalid();
 }
 if(action!=="use"||!["action,agents,consumer,credential,purposes","action,agents,consumer,credential,credentialId,purposes"].includes(keys)||
    credentialId&&(hasMetadata||!matches(UUID,credentialId)))invalid();
 const purposes=unique(input.purposes,purposeId),agents=unique(input.agents,actorId);
 return purposes&&agents?{action,credential,credentialId,consumer,purposes,agents}:invalid();
}

/** Certificado que cada aplicativo apresenta ao cofre: <aplicativo>.vault.pem, opcional. */
export async function loadVaultFingerprints(directory,consumers){
 const out=new Map();
 for(const consumer of consumers){
  let raw;
  try{raw=await readPrivateFile(join(directory,consumer+".vault.pem"),16_384);}
  catch(error){if(error?.code==="ENOENT")continue;throw error;}
  out.set(consumer,pinOf(new X509Certificate(raw).raw));
 }
 return out;
}

export async function createAccessRequests({journal,catalog,fingerprints,admin,delivery,store,guidance=()=>null,report=()=>{},now=Date.now}){
 const db=await openDeliveryDatabase(journal);
 db.exec(`CREATE TABLE IF NOT EXISTS access_requests (
  id TEXT PRIMARY KEY, content TEXT NOT NULL, item TEXT NOT NULL, state TEXT NOT NULL,
  created INTEGER NOT NULL, decided INTEGER
 ) STRICT;`);
 const get=db.prepare("SELECT * FROM access_requests WHERE id=?");
 const pending=db.prepare("SELECT * FROM access_requests WHERE state='pending' ORDER BY created, id");
 const insert=db.prepare("INSERT INTO access_requests VALUES (?,?,?,'pending',?,NULL)");
 const decide=db.prepare("UPDATE access_requests SET state=?, decided=? WHERE id=? AND state='pending'");

 const digestOf=(row,item)=>createHash("sha256").update(JSON.stringify([row.id,row.content,row.item,
  item?[item.name,item.provider,item.account,item.purpose,item.scope,item.notes,item.updatedAt]:null])).digest("hex");
 const itemOf=async id=>id?(await catalog.list()).items.find(row=>row.id===id):undefined;

 async function prepare(input,metadata){
  const access=normalize(input,Boolean(metadata));
  if(access.action==="use"&&!fingerprints.has(access.consumer))fail(400,"INVALID_CREDENTIAL","Aplicativo não provisionado na Central.");
  if(pending.all().length>=MAX_PENDING)fail(507,"CREDENTIAL_CATALOG_LIMIT");
  const content=JSON.stringify(access);
  let item="",id=randomUUID();
  if(metadata){
   const receipt=await catalog.prepare(metadata);
   item=id=receipt.id;
   const prior=get.get(id);
   if(prior){
    if(prior.content===content&&prior.state!=="closed")return {id,state:"existing"};
    fail(409,"CREDENTIAL_REQUEST_CONFLICT");
   }
  }else{
   const same=pending.all().find(row=>row.content===content);
   if(same)return {id:same.id,state:"existing"};
   if(access.credentialId){
    if(!await itemOf(access.credentialId))fail(404,"CREDENTIAL_REQUEST_NOT_FOUND");
    item=access.credentialId;
   }
  }
  insert.run(id,content,item,now());
  report({stage:"access_request",event:"prepared",id,action:access.action,credential:access.credential});
  return {id,state:"awaiting_owner"};
 }

 function status(id){
  const row=matches(UUID,id)&&get.get(id);
  return row?{id,state:{pending:"awaiting_owner",approved:"stored",closed:"closed"}[row.state]}:null;
 }

 // O cadastro vazio criado junto sai com o pedido; um que já tem segredo fica.
 async function dropEmpty(row,actor){
  if(row.item!==row.id)return;
  try{await catalog.removeEmpty(row.id,actor);}
  catch(error){if(!["CREDENTIAL_HAS_SECRET","CREDENTIAL_REQUEST_NOT_FOUND"].includes(error?.code))throw error;}
 }

 async function cancel(id){
  const row=matches(UUID,id)&&get.get(id);
  if(!row)return null;
  if(row.state!=="pending")fail(409,"CREDENTIAL_REQUEST_CONFLICT");
  await dropEmpty(row,"mcp-metadata");
  decide.run("closed",now(),id);
  return {id,state:"deleted"};
 }

 async function list(){
  const rows=pending.all();
  if(!rows.length)return [];
  const items=new Map((await catalog.list()).items.map(item=>[item.id,item]));
  return rows.map(row=>{
   const {action,credential,consumer,purposes,agents}=JSON.parse(row.content);
   const item=items.get(row.item);
   return {id:row.id,action,credential,consumer,purposes,agents,created:row.created,digest:digestOf(row,item),
    needsValue:action==="rotate"||action==="use"&&Boolean(item)&&item.vaultState!=="stored",
    item:item?{id:item.id,name:item.name,provider:item.provider,service:item.service,account:item.account,purpose:item.purpose,
     notes:item.notes,expiresAt:item.expiresAt,guidance:guidance(item)}:null};
  });
 }

 async function vault(principal,input){
  const operation=sharedRequest(input,principal);
  if(!operation)fail(400,"SHARED_REQUEST_INVALID","Confira os dados do pedido.");
  try{
   const client=admin();
   if(typeof client?.sharedCredentials!=="function")fail(503,"SHARED_UNAVAILABLE","O cofre não está disponível.");
   const reply=await client.sharedCredentials(operation);
   if(reply?.status!==200)fail(reply?.status===409?409:503,"SHARED_NOT_CONFIRMED","O cofre não confirmou. O pedido continua aqui; tente de novo.");
   return sharedReceipt(operation,reply.data);
  }finally{if(Object.hasOwn(operation,"value"))operation.value="";}
 }

 async function applyUse(principal,access,itemId,secret){
  const {credential,consumer,purposes,agents}=access;
  const fingerprint=fingerprints.get(consumer);
  if(!fingerprint)fail(409,"ACCESS_CONSUMER_UNAVAILABLE","O aplicativo deste pedido não está mais provisionado na Central.");
  const listShared=async()=>vault(principal,{operation:"shared_list"});
  let mapping=await listShared();
  let shared=mapping.credentials.find(row=>row.name===credential);
  let item=await itemOf(itemId);
  if(itemId&&!item)fail(404,"CREDENTIAL_NOT_FOUND","O cadastro deste pedido não existe mais.");
  // Conferido antes de guardar o valor: um identificador já existente nunca é ampliado.
  if(shared&&!purposes.every(purpose=>shared.scope.includes(purpose)))
   fail(409,"ACCESS_SCOPE_CONFLICT","Já existe uma credencial com este identificador e outra finalidade.");
  if(shared?.version>0&&item&&item.vaultState!=="stored")
   fail(409,"ACCESS_NAME_CONFLICT","Este identificador já pertence a outra credencial.");
  if(item){
   if(item.vaultState!=="stored"){
    if(typeof secret!=="string"||!secret)fail(400,"CREDENTIAL_SECRET_REQUIRED","Digite o valor da credencial.");
    await store({principal,input:{...item,status:item.status==="unknown"?"active":item.status},secret});
    item=await itemOf(itemId);
   }
   // Nunca substituir silenciosamente a credencial que o proprietário aprovou.
   // Um vínculo existente deve corresponder à origem comprovada pelo cofre.
   if(mapping.source_mapping===true){
    const other=mapping.credentials.find(row=>row.source_id===item.vaultItemId&&row.name!==credential);
    if(other)fail(409,"ACCESS_NAME_CONFLICT","O cadastro já está vinculado a outro identificador. Recuse este pedido e solicite que o agente o corrija.");
    if(shared&&shared.source_id!==item.vaultItemId)fail(409,"ACCESS_NAME_CONFLICT","O identificador pertence a outra origem. Recuse este pedido e solicite a correção.");
   }
   // Com identidade de origem verificada e vínculo ativo, não recrie o contrato.
   // A autorização do aplicativo continua sendo conferida pelo cofre abaixo.
   if(!(mapping.source_mapping===true&&shared?.source_id===item.vaultItemId&&shared.version>0)){
    await vault(principal,{operation:"shared_link",source_id:item.vaultItemId,name:credential,scope:shared?.scope??purposes});
    mapping=await listShared();shared=mapping.credentials.find(row=>row.name===credential);
   }
  }
  if(!(shared?.version>0))fail(409,"ACCESS_CREDENTIAL_UNAVAILABLE","A credencial deste pedido ainda não tem valor no cofre.");
  await vault(principal,{operation:"shared_grant",name:credential,app:consumer,fingerprint});
  for(const actor of agents)for(const purpose of purposes)
   await delivery.manage(principal,{operation:"authorize",actor,consumer,credential,purpose},true);
 }

 async function applyRotate(principal,{credential},secret){
  if(typeof secret!=="string"||!secret)fail(400,"CREDENTIAL_SECRET_REQUIRED","Digite o novo valor.");
  const row=(await vault(principal,{operation:"shared_list"})).credentials.find(entry=>entry.name===credential);
  if(!(row?.version>0))fail(409,"ACCESS_CREDENTIAL_UNAVAILABLE","Esta credencial não está disponível no cofre.");
  await vault(principal,{operation:"shared_rotate",name:credential,expected:row.version,value:secret});
 }

 async function applyRevoke(principal,{credential,consumer,agents}){
  const {permissions}=await delivery.manage(principal,{operation:"list"},true);
  for(const row of permissions)
   if(row.credential===credential&&row.consumer===consumer&&(!agents.length||agents.includes(row.actor)))
    await delivery.manage(principal,{operation:"revoke",actor:row.actor,consumer,credential,purpose:row.purpose},true);
  if(agents.length)return;
  const shared=(await vault(principal,{operation:"shared_list"})).credentials.find(entry=>entry.name===credential);
  if(shared?.apps.some(grant=>grant.app===consumer&&grant.active))
   await vault(principal,{operation:"shared_revoke",name:credential,app:consumer});
 }

 async function directUse(principal,input){
  // This method is exposed solely via the existing authenticated owner
  // HTTP handler. It is not part of metadata MCP dispatch.
  if(!exact(input,"access,operation")||input.operation!=="direct_use")
   fail(400,"ACCESS_REQUEST_INVALID","Pedido inválido.");
  const access=normalize(input.access,false);
  if(access.action!=="use"||!access.credentialId)
   fail(400,"ACCESS_REQUEST_INVALID","Selecione uma credencial cadastrada.");
  const item=await itemOf(access.credentialId);
  if(!item||item.vaultState!=="stored")fail(409,"ACCESS_CREDENTIAL_UNAVAILABLE","O valor não está armazenado.");
  await applyUse(principal,access,access.credentialId);
  report({stage:"access_request",event:"owner_direct_use",action:"use",credential:access.credential});
  return {changed:true};
 }
 async function manage(principal,input){
  if(input?.operation==="direct_use")return directUse(principal,input);
  const approving=input?.operation==="approve";
  if(!(approving?exact(input,"digest,id,operation")||exact(input,"digest,id,operation,secret"):
       input?.operation==="deny"&&exact(input,"digest,id,operation"))||!matches(UUID,input.id))
   fail(400,"ACCESS_REQUEST_INVALID","Pedido inválido.");
  const row=get.get(input.id);
  if(!row)fail(404,"ACCESS_REQUEST_NOT_FOUND","Este pedido não existe mais.");
  if(row.state!=="pending")fail(409,"ACCESS_REQUEST_DECIDED","Este pedido já foi concluído. Atualize a página.");
  if(digestOf(row,await itemOf(row.item))!==input.digest)
   fail(409,"ACCESS_REQUEST_CHANGED","O pedido mudou depois que a página abriu. Confira de novo antes de liberar.");
  const access=JSON.parse(row.content);
  if(approving){
   if(access.action==="use")await applyUse(principal,access,row.item,input.secret);
   else if(access.action==="rotate")await applyRotate(principal,access,input.secret);
   else await applyRevoke(principal,access);
  }else await dropEmpty(row,"owner-session");
  decide.run(approving?"approved":"closed",now(),row.id);
  report({stage:"access_request",event:approving?"approved":"denied",id:row.id,action:access.action,credential:access.credential});
  return {id:row.id,state:approving?"approved":"denied"};
 }
 return {prepare,status,cancel,list,manage,close:()=>db.close()};
}
