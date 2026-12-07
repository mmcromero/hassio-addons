import {createHash,randomUUID} from "node:crypto";
import {constants} from "node:fs";
import {chmod,mkdir,lstat,open,readFile,rename,unlink} from "node:fs/promises";
import path from "node:path";
import {validateIssuanceUrl,ISSUANCE_MAX_STEPS,ISSUANCE_MAX_STEP_LENGTH} from "./issuance-guidance.mjs";

const GENESIS="0".repeat(64);
const MAX_FILE=2*1024*1024;
const MAX_ITEMS=1000;
const MAX_AUDIT=10000;
const UUID_RE=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PROJECT_RE=/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/;
const TYPES=new Set(["password","api_token","api_key","ssh_key","certificate","license","database","totp","other"]);
const STATUSES=new Set(["active","rotating","compromised","revoked","unknown"]);
const METADATA_FIELDS=new Set(["name","type","credentialFormat","provider","service","purpose","account","scope","projectIds","consumers","environment","configLocation","expiresAt","responsible","rotationMethod","revokeUrl","notes","issuanceUrl","issuanceSteps"]);
const identity=x=>JSON.stringify([x.provider,x.service,x.account,x.environment,x.configLocation,x.name].map(v=>String(v||"").trim().toLowerCase()));
const FIELDS=new Set(["id","name","type","credentialFormat","provider","service","purpose","account","scope","projectIds","consumers","environment","configLocation","vaultItemName","vaultItemId","vaultState","vaultVersion","expiresAt","status","responsible","rotationMethod","revokeUrl","notes","issuanceUrl","issuanceSteps"]);
const SECRET_PATTERNS=[
 /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/i,
 /\bBearer\s+[A-Za-z0-9._~+/=-]{16,}/i,
 /\bgh[pousr]_[A-Za-z0-9]{20,}\b/i,
 /\bgithub_pat_[A-Za-z0-9_]{20,}\b/i,
 /\bsk-[A-Za-z0-9]{20,}\b/i,
 /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/i,
 /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/i,
 /\bAIza[0-9A-Za-z_-]{35}\b/,
 /\b[A-Za-z0-9+/=_]{32,}\b/,
 /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/
];
const digest=value=>createHash("sha256").update(JSON.stringify(value)??"undefined").digest("hex");
const fail=(message,status=400,code="INVALID_CREDENTIAL")=>{throw Object.assign(new Error(message),{status,code});};

function safeText(value,max,field,{required=false,multiline=false}={}){
 if(value===undefined||value===null)value="";
 if(typeof value!=="string")fail("Campo inválido: "+field+".");
 const result=value.trim();
 if(required&&!result)fail("Preencha o campo "+field+".");
 if(result.length>max)fail("O campo "+field+" excede o limite permitido.");
 if(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(result))fail("O campo "+field+" contém caracteres inválidos.");
 if(!multiline&&/[\r\n]/.test(result))fail("O campo "+field+" deve ocupar uma única linha.");
 if(SECRET_PATTERNS.some(pattern=>pattern.test(result)))fail("O campo "+field+" parece conter um segredo. Guarde o valor no provedor autorizado; o Portal aceita somente metadados.",400,"SECRET_LIKE_CONTENT");
 return result;
}

function vaultItemName(value,id){
 // The inventory reference contains the record UUID and is never a secret.
 if(id&&typeof value==="string"&&/^[a-z0-9][a-z0-9_-]{0,79}\/owner-inventory\/cred-[0-9a-f]{32}$/.test(value)&&
    value.endsWith("/cred-"+id.toLowerCase().replaceAll("-","")))return value;
 return safeText(value,160,"nome do item no cofre");
}

function normalize(input){
 if(!input||typeof input!=="object"||Array.isArray(input))fail("Registro de credencial inválido.");
 for(const key of Object.keys(input))if(!FIELDS.has(key))fail("Campo não permitido no catálogo: "+key+".");
 const id=safeText(input.id,36,"identificador");
 if(id&&!UUID_RE.test(id))fail("Identificador de credencial inválido.");
 const name=safeText(input.name,160,"nome",{required:true});
 const type=safeText(input.type,32,"tipo",{required:true});
 if(!TYPES.has(type))fail("Tipo de credencial inválido.");
 const credentialFormat=safeText(input.credentialFormat,100,"nomenclatura do provedor");
 const status=safeText(input.status||"active",24,"status");
 if(!STATUSES.has(status))fail("Situação de credencial inválida.");
 if(input.projectIds!==undefined&&!Array.isArray(input.projectIds))fail("Lista de projetos inválida.");
 const projectIds=Array.isArray(input.projectIds)?[...new Set(input.projectIds.map(value=>safeText(value,64,"projeto")))].filter(Boolean):[];
 if(projectIds.length>30||projectIds.some(value=>!PROJECT_RE.test(value)))fail("Lista de projetos inválida.");
 if(input.consumers!==undefined&&!Array.isArray(input.consumers))fail("Lista de consumidores inválida.");
 const consumers=Array.isArray(input.consumers)?input.consumers.map(value=>safeText(value,180,"consumidor")).filter(Boolean):[];
 if(consumers.length>30)fail("Informe no máximo 30 consumidores.");
 const rawVaultItemId=input.vaultItemId??"";
 if(typeof rawVaultItemId!=="string")fail("ID do item no cofre inválido.");
 const vaultItemId=rawVaultItemId.trim();
 if(vaultItemId.length>36||(vaultItemId&&!UUID_RE.test(vaultItemId)&&!/^[a-f0-9]{32}$/.test(vaultItemId)))fail("O ID do item no cofre deve ser um UUID ou uma referência OpenBao de 32 caracteres hexadecimais.");
 const vaultState=safeText(input.vaultState??(vaultItemId?"unconfirmed":"not_stored"),20,"estado no cofre");
 if(!new Set(["not_stored","pending","stored","unconfirmed"]).has(vaultState))fail("Estado do cofre inválido.");
 const vaultVersion=input.vaultVersion===undefined?0:input.vaultVersion;
 if(!Number.isInteger(vaultVersion)||vaultVersion<0||vaultVersion>10000)fail("Versão do cofre inválida.");
 const expiresAt=safeText(input.expiresAt,10,"validade");
 if(expiresAt&&!/^\d{4}-\d{2}-\d{2}$/.test(expiresAt))fail("Data de validade inválida.");
 if(expiresAt){const parsed=Date.parse(expiresAt+"T00:00:00.000Z");if(!Number.isFinite(parsed)||new Date(parsed).toISOString().slice(0,10)!==expiresAt)fail("Data de validade inexistente.");}
 const revokeUrl=safeText(input.revokeUrl,500,"link de revogação");
 if(revokeUrl){
  let parsed;
  try{parsed=new URL(revokeUrl);}catch{fail("Link de revogação inválido.");}
  if(parsed.protocol!=="https:"||parsed.username||parsed.password||parsed.search||parsed.hash)fail("O link de revogação deve ser HTTPS e não pode conter usuário, senha, parâmetros ou fragmentos.");
 }
 const provider=safeText(input.provider,120,"provedor");
 // Orientação de emissão (override opcional). Campos vazios/ausentes são
 // omitidos do registro normalizado para preservar o digest de snapshots
 // antigos e a idempotência de prepare: um item antigo sem esses campos
 // normaliza para exatamente o mesmo objeto de antes.
 let issuanceUrl="";
 if(input.issuanceUrl!==undefined&&input.issuanceUrl!==null&&input.issuanceUrl!==""){
  if(typeof input.issuanceUrl!=="string")fail("Link de emissão inválido.");
  issuanceUrl=validateIssuanceUrl(input.issuanceUrl,provider);
 }
 let issuanceSteps=[];
 if(input.issuanceSteps!==undefined&&input.issuanceSteps!==null){
  if(!Array.isArray(input.issuanceSteps))fail("Passos de emissão inválidos.");
  if(input.issuanceSteps.length>ISSUANCE_MAX_STEPS)fail("Informe no máximo "+ISSUANCE_MAX_STEPS+" passos de emissão.");
  issuanceSteps=input.issuanceSteps.map(value=>safeText(value,ISSUANCE_MAX_STEP_LENGTH,"passo de emissão")).filter(Boolean);
 }
 return {
  id:id||null,name,type,
  credentialFormat,provider,
  service:safeText(input.service,120,"serviço"),
  purpose:safeText(input.purpose,300,"finalidade"),
  account:safeText(input.account,160,"conta/identidade"),
  scope:safeText(input.scope,500,"escopo"),
  projectIds,consumers,
  environment:safeText(input.environment,100,"ambiente"),
  configLocation:safeText(input.configLocation,200,"local de configuração"),
  vaultItemName:vaultItemName(input.vaultItemName,id),
  vaultItemId,vaultState,vaultVersion,expiresAt,status,
  responsible:safeText(input.responsible,100,"responsável"),
  rotationMethod:safeText(input.rotationMethod,300,"procedimento de rotação"),
  revokeUrl,
  notes:safeText(input.notes,1000,"observações",{multiline:true}),
  ...(issuanceUrl?{issuanceUrl}:{}),
  ...(issuanceSteps.length?{issuanceSteps}:{})
 };
}

function verifyAudit(events,items){
 let previous=GENESIS;
 const latest=new Map();
 for(const event of events){
  const {hash,...payload}=event;
  if(event.previousHash!==previous||digest(payload)!==hash)fail("Integridade do histórico de credenciais inválida. Gravações bloqueadas.",503,"CREDENTIAL_AUDIT_INTEGRITY_FAILED");
  previous=hash;
  if(event.action==="deleted"){if(!latest.has(event.credentialId)||event.itemHash!==digest(null))fail("Histórico de exclusão inválido.",503,"CREDENTIAL_AUDIT_INTEGRITY_FAILED");latest.delete(event.credentialId);}
  else latest.set(event.credentialId,event);
 }
 for(const item of items){
  const event=latest.get(item.id);
  if(!event||event.itemHash!==digest(item))fail("Integridade dos metadados de credenciais inválida. Gravações bloqueadas.",503,"CREDENTIAL_AUDIT_INTEGRITY_FAILED");
  latest.delete(item.id);
 }
 if(latest.size)fail("Histórico contém credenciais ausentes do catálogo. Gravações bloqueadas.",503,"CREDENTIAL_AUDIT_INTEGRITY_FAILED");
}

export function createCredentialCatalog({filePath="/data/credential-catalog.json",now=()=>new Date().toISOString(),id=randomUUID}={}){
 let queue=Promise.resolve();
 const directory=path.dirname(filePath);
 async function ensureDirectory(){await mkdir(directory,{recursive:true,mode:0o700});}
 async function readState(){
  await ensureDirectory();
  let info;
  try{info=await lstat(filePath);}catch(error){if(error.code==="ENOENT")return {schemaVersion:1,items:[],audit:[]};throw error;}
  if(!info.isFile()||info.isSymbolicLink())fail("Arquivo do catálogo não é regular. Acesso bloqueado.",503,"CREDENTIAL_FILE_INVALID");
  if(info.size>MAX_FILE)fail("Catálogo de credenciais excede o limite de leitura.",503,"CREDENTIAL_CATALOG_TOO_LARGE");
  if((info.mode&0o077)!==0)await chmod(filePath,0o600);
  let state;
  try{state=JSON.parse(await readFile(filePath,"utf8"));}catch{fail("Catálogo de credenciais inválido. Gravações bloqueadas.",503,"CREDENTIAL_CATALOG_CORRUPT");}
  if(!state||state.schemaVersion!==1||!Array.isArray(state.items)||!Array.isArray(state.audit))fail("Estrutura do catálogo de credenciais inválida.",503,"CREDENTIAL_CATALOG_SCHEMA_INVALID");
  verifyAudit(state.audit,state.items);
  return state;
 }
 async function writeState(state){
  await ensureDirectory();
  const raw=JSON.stringify(state)+"\n";
  if(Buffer.byteLength(raw)>MAX_FILE)fail("Catálogo de credenciais excede o limite de armazenamento.",507,"CREDENTIAL_CATALOG_TOO_LARGE");
  try{const info=await lstat(filePath);if(!info.isFile()||info.isSymbolicLink())fail("Arquivo do catálogo não é regular. Gravação bloqueada.",503,"CREDENTIAL_FILE_INVALID");}catch(error){if(error.code!=="ENOENT")throw error;}
  const temporary=filePath+".tmp-"+id();
  const flags=constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|(constants.O_NOFOLLOW??0);
  const handle=await open(temporary,flags,0o600);
  let closed=false;
  try{
   await handle.writeFile(raw,"utf8");
   await handle.sync();
   await handle.close();
   closed=true;
   await rename(temporary,filePath);
  }catch(error){
   if(!closed)try{await handle.close();}catch{}
   try{await unlink(temporary);}catch{}
   throw error;
  }
  try{const dir=await open(directory,constants.O_RDONLY);try{await dir.sync();}finally{await dir.close();}}catch{}
 }
 function appendAudit(state,credentialId,action,item,actor="owner-session"){
  if(state.audit.length>=MAX_AUDIT)fail("Limite do histórico de auditoria atingido.",507,"CREDENTIAL_AUDIT_LIMIT");
  const previousHash=state.audit.at(-1)?.hash||GENESIS;
  const payload={id:id(),credentialId,action,at:now(),actor,previousHash,itemHash:digest(item)};
  state.audit.push({...payload,hash:digest(payload)});
 }
 async function list({projectId=null,status=null,type=null,q=""}={}){
  const state=await readState();
  const query=String(q||"").trim().toLowerCase();
  const items=state.items.filter(item=>
   (!projectId||item.projectIds.includes(projectId))&&
   (!status||item.status===status)&&
   (!type||item.type===type)&&
   (!query||[item.name,item.credentialFormat,item.provider,item.service,item.purpose,item.account,item.scope,item.environment,item.configLocation,item.vaultItemName,...item.projectIds,...item.consumers].join(" ").toLowerCase().includes(query))
  ).sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt)).map(item=>({...item,
   credentialFormat:item.credentialFormat||"",vaultState:item.vaultState||(item.vaultItemId?"unconfirmed":"not_stored"),vaultVersion:item.vaultVersion||0
  }));
  const visibleIds=new Set(items.map(item=>item.id));
  const audit=state.audit.filter(event=>visibleIds.has(event.credentialId)).slice(-50).reverse();
  return {items,total:items.length,audit,integrity:"valid"};
 }
 async function save(input){
  if(!input||typeof input!=="object"||Array.isArray(input))fail("Registro de credencial inválido.");
  const {createdAt:ignoredCreatedAt,updatedAt:ignoredUpdatedAt,...metadata}=input;
  const normalized=normalize(metadata);
  const operation=queue.then(async()=>{
   const state=await readState();
   const existing=normalized.id?state.items.find(item=>item.id===normalized.id):null;
   if(normalized.id&&!existing)fail("Credencial não encontrada.",404,"CREDENTIAL_NOT_FOUND");
   if(!existing&&state.items.length>=MAX_ITEMS)fail("Limite de registros de credenciais atingido.",507,"CREDENTIAL_CATALOG_LIMIT");
   const timestamp=now();
   const item={...normalized,id:existing?.id||id(),createdAt:existing?.createdAt||timestamp,updatedAt:timestamp};
   if(existing)state.items=state.items.map(current=>current.id===item.id?item:current);
   else state.items.push(item);
   const previousVaultState=existing?.vaultState||(existing?.vaultItemId?"unconfirmed":"not_stored");
   const action=existing&&previousVaultState!==item.vaultState?"vault:"+item.vaultState:existing?"updated":"created";
   appendAudit(state,item.id,action,item);
   await writeState(state);
   return {item,action};
  });
  queue=operation.catch(()=>{});
  return operation;
 }

 function validateImportSnapshot(state){
  if(!state||state.schemaVersion!==1||!Array.isArray(state.items)||!Array.isArray(state.audit)||state.items.length>MAX_ITEMS||state.audit.length>MAX_AUDIT)
   fail("Arquivo de origem não corresponde ao catálogo suportado.",400,"CREDENTIAL_IMPORT_SCHEMA_INVALID");
  verifyAudit(state.audit,state.items);
  for(const item of state.items){
   if(!item||typeof item!=="object"||!UUID_RE.test(item.id||"")||typeof item.createdAt!=="string"||!Number.isFinite(Date.parse(item.createdAt))||typeof item.updatedAt!=="string"||!Number.isFinite(Date.parse(item.updatedAt)))
    fail("Metadados de origem inválidos.",400,"CREDENTIAL_IMPORT_METADATA_INVALID");
   const {createdAt,updatedAt,...metadata}=item;
   if(digest(normalize(metadata))!==digest(metadata))fail("Metadados de origem não passaram na validação atual.",400,"CREDENTIAL_IMPORT_METADATA_INVALID");
  }
  const expectedKeys="action,actor,at,credentialId,hash,id,itemHash,previousHash";
  for(const event of state.audit){
   if(!event||typeof event!=="object"||Object.keys(event).sort().join(",")!==expectedKeys||!UUID_RE.test(event.id||"")||!UUID_RE.test(event.credentialId||"")||!["owner-session","mcp-metadata","assisted-migration"].includes(event.actor)||typeof event.at!=="string"||!Number.isFinite(Date.parse(event.at))||!/^(?:created|updated|deleted|vault:(?:stored|pending|unconfirmed)|status:(?:active|rotating|compromised|revoked|unknown))$/.test(event.action||"")||!/^[a-f0-9]{64}$/.test(event.hash||"")||!/^[a-f0-9]{64}$/.test(event.itemHash||"")||!/^[a-f0-9]{64}$/.test(event.previousHash||""))
    fail("Histórico de auditoria da origem inválido.",400,"CREDENTIAL_IMPORT_AUDIT_INVALID");
  }
  return state;
 }
 async function importFrom(sourcePath){
  if(typeof sourcePath!=="string"||!sourcePath.trim())fail("Informe o arquivo de origem.",400,"CREDENTIAL_IMPORT_SOURCE_REQUIRED");
  const source=path.resolve(sourcePath);
  if(source===path.resolve(filePath))fail("Origem e destino do catálogo não podem ser o mesmo arquivo.",400,"CREDENTIAL_IMPORT_SAME_FILE");
  const handle=await open(source,constants.O_RDONLY|(constants.O_NOFOLLOW??0));
  let snapshot;
  try{
   const info=await handle.stat();
   if(!info.isFile()||(info.mode&0o077)!==0||info.size<1||info.size>MAX_FILE)fail("Arquivo de origem inválido ou com permissões inadequadas.",400,"CREDENTIAL_IMPORT_SOURCE_INVALID");
   const buffer=Buffer.alloc(info.size);const {bytesRead}=await handle.read(buffer,0,info.size,0);
   if(bytesRead!==info.size)fail("Leitura incompleta do catálogo de origem.",400,"CREDENTIAL_IMPORT_SOURCE_INVALID");
   try{snapshot=validateImportSnapshot(JSON.parse(buffer.toString("utf8")));}catch(error){if(error?.code)throw error;fail("JSON do catálogo de origem inválido.",400,"CREDENTIAL_IMPORT_SOURCE_INVALID");}
  }finally{await handle.close();}
  const sourceDigest=digest(snapshot);
  const operation=queue.then(async()=>{
   const current=await readState();
   if(current.items.length||current.audit.length){
    if(digest(current)===sourceDigest)return {alreadyImported:true,itemCount:current.items.length,auditCount:current.audit.length,sha256:sourceDigest,integrity:"valid"};
    fail("O catálogo de destino já contém dados diferentes. Importação interrompida.",409,"CREDENTIAL_IMPORT_DESTINATION_NOT_EMPTY");
   }
   await writeState(snapshot);const verified=await readState();
   if(digest(verified)!==sourceDigest)fail("A verificação pós-importação divergiu da origem.",503,"CREDENTIAL_IMPORT_VERIFY_FAILED");
   return {alreadyImported:false,itemCount:verified.items.length,auditCount:verified.audit.length,sha256:sourceDigest,integrity:"valid"};
  });
  queue=operation.catch(()=>{});return operation;
 }
 async function setStatus(credentialId,status){
  const safeId=safeText(credentialId,36,"identificador");
  if(!UUID_RE.test(safeId))fail("Identificador de credencial inválido.");
  const safeStatus=safeText(status,24,"status");
  if(!STATUSES.has(safeStatus))fail("Situação de credencial inválida.");
  const operation=queue.then(async()=>{
   const state=await readState();
   const item=state.items.find(current=>current.id===safeId);
   if(!item)fail("Credencial não encontrada.",404,"CREDENTIAL_NOT_FOUND");
   item.status=safeStatus;
   item.updatedAt=now();
   appendAudit(state,item.id,"status:"+safeStatus,item);
   await writeState(state);
   return {item};
  });
  queue=operation.catch(()=>{});
  return operation;
 }
 async function prepare(input,actor="mcp-metadata"){
  if(!["mcp-metadata","assisted-migration"].includes(actor))fail("Origem inválida.");
  const allowed=METADATA_FIELDS;
  if(!input||typeof input!=="object"||Array.isArray(input)||Object.keys(input).some(k=>!allowed.has(k)))fail("Somente metadados permitidos.");
  const normalized=normalize({...input,status:"unknown",vaultItemId:"",vaultItemName:"",vaultState:"not_stored",vaultVersion:0});
  const operation=queue.then(async()=>{
   const state=await readState();
   const existing=state.items.find(x=>identity(x)===identity(normalized));
   if(existing){
    const first=state.audit.find(e=>e.credentialId===existing.id);
    if(actor==="assisted-migration")return {id:existing.id,state:"existing"};
    if(first?.actor!==actor)fail("Registro já existe; revisão do proprietário necessária.",409,"CREDENTIAL_REQUEST_CONFLICT");
    if([...allowed].some(k=>digest(existing[k])!==digest(normalized[k])))fail("Solicitação divergente; revisão do proprietário necessária.",409,"CREDENTIAL_REQUEST_CONFLICT");
    return {id:existing.id,state:"existing"};
   }
   if(state.items.length>=MAX_ITEMS)fail("Limite de registros atingido.",507,"CREDENTIAL_CATALOG_LIMIT");
   const timestamp=now(),item={...normalized,id:id(),createdAt:timestamp,updatedAt:timestamp};
   state.items.push(item);appendAudit(state,item.id,"created",item,actor);await writeState(state);
   return {id:item.id,state:"awaiting_owner"};
  });queue=operation.catch(()=>{});return operation;
 }
 function ensureEmpty(item,state){
  if((item.vaultState||"not_stored")!=="not_stored"||item.vaultItemId||item.vaultItemName||item.vaultVersion||state.audit.some(e=>e.credentialId===item.id&&e.action.startsWith("vault:")))fail("Registro vinculado ao cofre; exclusão de metadados não permitida.",409,"CREDENTIAL_HAS_SECRET");
 }
 async function changeRequest(requestId,patch,actor="mcp-metadata"){
  if(typeof requestId!=="string"||!UUID_RE.test(requestId)||!patch||typeof patch!=="object"||Array.isArray(patch)||!Object.keys(patch).length||Object.keys(patch).some(k=>!METADATA_FIELDS.has(k)))fail("Metadados inválidos.");
  const operation=queue.then(async()=>{
   const state=await readState(),existing=state.items.find(x=>x.id===requestId);
   if(!existing||state.audit.find(e=>e.credentialId===requestId)?.actor!==actor)fail("Solicitação não encontrada.",404,"CREDENTIAL_REQUEST_NOT_FOUND");
   ensureEmpty(existing,state);
   if(["revoked","compromised"].includes(existing.status))fail("Solicitação encerrada.",409,"CREDENTIAL_REQUEST_CONFLICT");
   const {createdAt,updatedAt,...metadata}=existing;
   const item={...normalize({...metadata,...patch}),createdAt,updatedAt:now()};
   if(state.items.some(x=>x.id!==item.id&&identity(x)===identity(item)))fail("Solicitação divergente.",409,"CREDENTIAL_REQUEST_CONFLICT");
   state.items=state.items.map(x=>x.id===item.id?item:x);
   appendAudit(state,item.id,"updated",item,actor);await writeState(state);
   return {id:item.id,state:"awaiting_owner"};
  });queue=operation.catch(()=>{});return operation;
 }
 async function removeEmpty(requestId,actor="owner-session"){
  if(typeof requestId!=="string"||!UUID_RE.test(requestId))fail("Identificador inválido.");
  const operation=queue.then(async()=>{
   const state=await readState(),item=state.items.find(x=>x.id===requestId);
   if(!item||actor==="mcp-metadata"&&state.audit.find(e=>e.credentialId===requestId)?.actor!==actor)fail("Solicitação não encontrada.",404,"CREDENTIAL_REQUEST_NOT_FOUND");
   ensureEmpty(item,state);
   state.items=state.items.filter(x=>x.id!==requestId);
   appendAudit(state,requestId,"deleted",null,actor);await writeState(state);
   return {id:requestId,state:"deleted"};
  });queue=operation.catch(()=>{});return operation;
 }
 async function requestStatus(requestId){
  if(typeof requestId!=="string"||!UUID_RE.test(requestId))fail("Identificador inválido.");
  const state=await readState(),item=state.items.find(x=>x.id===requestId);
  const first=state.audit.find(e=>e.credentialId===requestId);
  if(!item||first?.actor!=="mcp-metadata")fail("Solicitação não encontrada.",404,"CREDENTIAL_REQUEST_NOT_FOUND");
  return {id:item.id,state:["revoked","compromised"].includes(item.status)?"closed":item.vaultState==="stored"?"stored":item.vaultState==="not_stored"?"awaiting_owner":"unconfirmed"};
 }
 return {list,save,setStatus,importFrom,prepare,requestStatus,changeRequest,removeEmpty};
}
