import {sharedRequest} from "./shared-credentials.mjs";
import {consumerAccessRequest} from "./consumer-access.mjs";
import {request} from "node:https";
import {checkServerIdentity} from "node:tls";
import {lstat, open, readFile} from "node:fs/promises";
import {constants} from "node:fs";
import path from "node:path";
import {scrypt, timingSafeEqual} from "node:crypto";
import {promisify} from "node:util";

const derive=promisify(scrypt);

export async function readPrivate(file, limit){
 const handle=await open(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{
  const info=await handle.stat();
  if(!info.isFile()||info.uid!==process.getuid()||(info.mode&0o077)||info.size<1||info.size>limit)
   throw Error("CREDENTIAL_ADMIN_PRIVATE_FILE");
  const buffer=Buffer.alloc(limit+1);
  const {bytesRead}=await handle.read(buffer,0,buffer.length,0);
  if(bytesRead!==info.size)throw Error("CREDENTIAL_ADMIN_PRIVATE_FILE");
  return buffer.subarray(0,bytesRead);
 }finally{await handle.close();}
}

export async function configureCredentialAdmin(env,{externalProfiles=false}={}){
 if(env.PORTAL_CREDENTIAL_ADMIN_ENABLED!=="true")return null;
 let config=env;
 const directory=env.PORTAL_CREDENTIAL_ADMIN_DIRECTORY;
 if(directory){
  const info=await lstat(directory);
  if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw Error("CREDENTIAL_ADMIN_PRIVATE_DIRECTORY");
  const origin=(await readPrivate(path.join(directory,"origin"),512)).toString("utf8").trim();
  const reauth=(await readPrivate(path.join(directory,"reauth"),128)).toString("utf8").trim();
  config={PORTAL_CREDENTIAL_ADMIN_ORIGIN:origin,PORTAL_CREDENTIAL_ADMIN_REAUTH:reauth};
 }
 const origin=new URL(config.PORTAL_CREDENTIAL_ADMIN_ORIGIN);
 if(origin.protocol!=="https:"||origin.username||origin.password||origin.pathname!=="/"||origin.search||origin.hash)throw Error("CREDENTIAL_ADMIN_ORIGIN");
 const verifier=/^([a-f0-9]{32}):([a-f0-9]{64})$/.exec(config.PORTAL_CREDENTIAL_ADMIN_REAUTH||"");
 if(!verifier)throw Error("CREDENTIAL_ADMIN_REAUTH_CONFIG");
 const [ca,cert,key]=directory?await Promise.all(["ca.pem","client.pem","client-key.pem"].map(name=>readPrivate(path.join(directory,name),65536))):await Promise.all([
  readFile(env.PORTAL_CREDENTIAL_ADMIN_CA),readFile(env.PORTAL_CREDENTIAL_ADMIN_CERT),readFile(env.PORTAL_CREDENTIAL_ADMIN_KEY)
 ]);
 const endpoint=new URL(externalProfiles?"/v1/external-profiles":"/v1/credentials",origin);
 const requestLimit=externalProfiles?INVENTORY_REQUEST_BYTES:4096;
 const salt=Buffer.from(verifier[1],"hex"),expected=Buffer.from(verifier[2],"hex");
 let busy=false,nextAttempt=0;
 async function dispatch(input){
  if(!input||typeof input!=="object"||Array.isArray(input))return {status:400,error:"ADMIN_REQUEST_INVALID"};
  const {reauth,...operation}=input;
  if(typeof reauth!=="string"||reauth.length<1||reauth.length>256)return {status:403,error:"ADMIN_REAUTH_REQUIRED"};
  if(busy||Date.now()<nextAttempt)return {status:429,error:"ADMIN_REAUTH_RETRY"};
  busy=true;
  try{
   const actual=await derive(reauth,salt,expected.length);
   if(!timingSafeEqual(actual,expected)){
    nextAttempt=Date.now()+2000;
    return {status:403,error:"ADMIN_REAUTH_REQUIRED"};
   }
   return await send(endpoint,{ca,cert,key},operation,8192,requestLimit);
  }finally{busy=false;}
 }
 if(externalProfiles)dispatch.ownerInventory=createOwnerInventory(endpoint,{ca,cert,key});
 if(!externalProfiles)dispatch.readGrants=async(contractId)=>{
  const operation={};
  if(contractId!==undefined){
   if(typeof contractId!=="string"||!/^[a-z0-9][a-z0-9_-]{0,79}$/.test(contractId))
    throw Error("ADMIN_GRANTS_CONTRACT_INVALID");
   operation.contract=contractId;
  }
  const reply=await send(new URL("/v1/credential-grants",origin),{ca,cert,key},operation,65536);
  if(reply.status!==200)throw Error("ADMIN_GRANTS_UNAVAILABLE");
  return reply.data;
 };
 return dispatch;
}

export const INVENTORY_REQUEST_BYTES=16*1024;
export const INVENTORY_SECRET_BYTES=8*1024;
// 64 rows, up to 160 Unicode code points per label, escaped as ASCII JSON.
const INVENTORY_RESPONSE_BYTES=144*1024;

// Outro aplicativo pode estar com a trava do cofre neste instante. Só leituras
// são repetidas; uma gravação sem confirmação nunca é reenviada daqui.
const READS=new Set(["inventory_list","shared_list","shared_sources","access_list"]);
async function sendRead(endpoint,tls,input,...rest){
 let reply=await send(endpoint,tls,input,...rest);
 for(const delay of [150,400,900]){
  if(reply.status!==409||!READS.has(input.operation))break;
  await new Promise(resolve=>setTimeout(resolve,delay));
  reply=await send(endpoint,tls,input,...rest);
 }
 return reply;
}

function createOwnerInventory(endpoint,tls,timeoutMs){
 return async(input)=>{
  if(!input||typeof input!=="object"||Array.isArray(input))return {status:400,error:"OWNER_INVENTORY_REQUEST_INVALID"};
  const {operation,principal,...payload}=input;
  if(typeof principal!=="string"||!/^[a-f0-9]{32}$/.test(principal))return {status:400,error:"OWNER_INVENTORY_PRINCIPAL_INVALID"};
  const keys=Object.keys(input).sort().join(",");
  if(operation==="inventory_list"&&keys==="operation,principal")return sendRead(endpoint,tls,input,INVENTORY_RESPONSE_BYTES,INVENTORY_REQUEST_BYTES,timeoutMs);
  if(operation==="inventory_register"&&keys==="contract,operation,principal"){
   const c=payload.contract;
   if(!c||typeof c!=="object"||Array.isArray(c)||Object.keys(c).sort().join(",")!=="consumer,credential,label,purpose,scope,service"||
    ![c.service,c.consumer,c.credential].every(v=>typeof v==="string"&&/^[a-z0-9][a-z0-9_-]{0,79}$/.test(v))||
    ![c.label,c.purpose].every(v=>typeof v==="string"&&v.length>0&&v.length<=160)||
    !Array.isArray(c.scope)||c.scope.length<1||c.scope.length>8||
    !c.scope.every(v=>typeof v==="string"&&/^[a-z0-9][a-z0-9_-]{0,79}$/.test(v))||
    [...new Set(c.scope)].sort().join(",")!==c.scope.join(","))return {status:400,error:"OWNER_INVENTORY_CONTRACT_INVALID"};
   return send(endpoint,tls,input,INVENTORY_RESPONSE_BYTES,INVENTORY_REQUEST_BYTES,timeoutMs);
  }
  if(operation==="inventory_store"&&keys==="operation,principal,profile,value"&&
    typeof input.profile==="string"&&/^[a-f0-9]{32}$/.test(input.profile)&&
    typeof input.value==="string"&&input.value.length>0&&Buffer.byteLength(input.value)<=INVENTORY_SECRET_BYTES){
   try{return await send(endpoint,tls,input,INVENTORY_RESPONSE_BYTES,INVENTORY_REQUEST_BYTES,timeoutMs);}
   finally{input.value="";}
  }
  return {status:400,error:"OWNER_INVENTORY_REQUEST_INVALID"};
 };
}

export function configureOwnerInventory({origin,ca,cert,key,fingerprint},{lookup,timeoutMs}={}){
 const endpoint=new URL("/v1/external-profiles",origin);
 const tls={
  ca,cert,key,lookup,
  checkServerIdentity(host,peer){
   return checkServerIdentity(host,peer)||
    (peer.fingerprint256?.replaceAll(":","").toLowerCase()!==fingerprint
     ?Error("OPENBAO_SERVER_PIN_MISMATCH"):undefined);
  }
 };
 return {ownerInventory:createOwnerInventory(endpoint,tls,timeoutMs),sharedCredentials:async input=>{
  const {principal,...payload}=input??{};
  const expected=sharedRequest(payload,principal);
  try{
   if(!expected)return {status:400,error:"SHARED_REQUEST_INVALID"};
   return await sendRead(endpoint,tls,expected,144*1024,INVENTORY_REQUEST_BYTES,timeoutMs);
  }finally{
   if(Object.hasOwn(payload,"value"))payload.value="";
   if(expected&&Object.hasOwn(expected,"value"))expected.value="";
  }
 },consumerAccess:async input=>{
  const {principal,...payload}=input??{};
  const expected=consumerAccessRequest(payload,principal);
  try{
   if(!expected)return {status:400,error:"CONSUMER_ACCESS_REQUEST_INVALID"};
   return await sendRead(endpoint,tls,expected,64*1024,INVENTORY_REQUEST_BYTES,timeoutMs);
  }finally{
   if(Object.hasOwn(payload,"value"))payload.value="";
   if(expected&&Object.hasOwn(expected,"value"))expected.value="";
  }
 }};
}

function send(endpoint,tls,operation,limit=8192,requestLimit=4096,timeoutMs=20000){
 return new Promise((resolve,reject)=>{
  const payload=JSON.stringify(operation);
  if(Buffer.byteLength(payload)>requestLimit)return resolve({status:400,error:"ADMIN_REQUEST_INVALID"});
  const req=request(endpoint,{...tls,method:"POST",minVersion:"TLSv1.2",rejectUnauthorized:true,agent:false,
   headers:{"Content-Type":"application/json","Content-Length":Buffer.byteLength(payload)}},res=>{
   if(res.statusCode!==200){
    resolve({status:res.statusCode===409?409:503,remoteStatus:res.statusCode,error:"ADMIN_OPERATION_RECONCILE"});
    res.destroy();
    return;
   }
   let size=0;
   const chunks=[];
   res.on("error",reject);
   res.on("aborted",()=>reject(Error("ADMIN_RESPONSE_INTERRUPTED")));
   res.on("data",chunk=>{
    size+=chunk.length;
    if(size>limit){res.destroy(Error("ADMIN_RESPONSE_LIMIT"));return;}
    chunks.push(chunk);
   });
   res.on("end",()=>{
    try{
     const body=new TextDecoder("utf-8",{fatal:true}).decode(Buffer.concat(chunks));
     resolve({status:200,data:JSON.parse(body)});
    }
    catch{reject(Error("ADMIN_RESPONSE_INVALID"));}
   });
  });
  const timeout=setTimeout(()=>req.destroy(Error("ADMIN_TIMEOUT")),timeoutMs);
  req.on("close",()=>clearTimeout(timeout));
  req.on("error",reject);
  req.end(payload);
 });
}
