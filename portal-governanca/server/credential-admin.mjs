import {request} from "node:https";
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
 const requestLimit=externalProfiles?54000:4096;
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
 if(!externalProfiles)dispatch.readGrants=async()=>{
  const reply=await send(new URL("/v1/credential-grants",origin),{ca,cert,key},{},65536);
  if(reply.status!==200)throw Error("ADMIN_GRANTS_UNAVAILABLE");
  return reply.data;
 };
 return dispatch;
}

function send(endpoint,tls,operation,limit=8192,requestLimit=4096){
 return new Promise((resolve,reject)=>{
  const payload=JSON.stringify(operation);
  if(Buffer.byteLength(payload)>requestLimit)return resolve({status:400,error:"ADMIN_REQUEST_INVALID"});
  const req=request(endpoint,{...tls,method:"POST",minVersion:"TLSv1.2",agent:false,
   headers:{"Content-Type":"application/json","Content-Length":Buffer.byteLength(payload)}},res=>{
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
    if(res.statusCode!==200)return resolve({
     status:res.statusCode===409?409:503,error:"ADMIN_OPERATION_RECONCILE"
    });
    try{resolve({status:200,data:JSON.parse(Buffer.concat(chunks).toString("utf8"))});}
    catch{reject(Error("ADMIN_RESPONSE_INVALID"));}
   });
  });
  const timeout=setTimeout(()=>req.destroy(Error("ADMIN_TIMEOUT")),20000);
  req.on("close",()=>clearTimeout(timeout));
  req.on("error",reject);
  req.end(payload);
 });
}
