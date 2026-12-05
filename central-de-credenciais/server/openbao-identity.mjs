import {createHash,X509Certificate,randomBytes} from "node:crypto";
import {execFile as execFileCallback} from "node:child_process";
import {constants} from "node:fs";
import {chmod,lstat,mkdir,mkdtemp,open,rename,rm,link,unlink} from "node:fs/promises";
import path from "node:path";
import {promisify} from "node:util";

const execFile=promisify(execFileCallback);
const SUBJECT="CN=central-de-credenciais";
const pending=new Map();

async function privateDirectory(directory,{create=true}={}){
 if(create)await mkdir(directory,{recursive:true,mode:0o700});
 const info=await lstat(directory);
 if(!info.isDirectory()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)!==0)
  throw Error("OPENBAO_IDENTITY_DIRECTORY_INVALID");
}
async function privateRead(file,limit){
 const handle=await open(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{
  const info=await handle.stat();
  if(!info.isFile()||info.uid!==process.getuid()||(info.mode&0o077)!==0||info.size<1||info.size>limit)
   throw Error("OPENBAO_IDENTITY_FILE_INVALID");
  const buffer=Buffer.alloc(limit+1);const {bytesRead}=await handle.read(buffer,0,buffer.length,0);
  if(bytesRead!==info.size)throw Error("OPENBAO_IDENTITY_FILE_INVALID");
  return buffer.subarray(0,bytesRead);
 }finally{await handle.close();}
}
async function openssl(args,cwd){
 try{return await execFile("openssl",args,{cwd,timeout:30000,maxBuffer:16384,windowsHide:true});}
 catch{throw Error("OPENBAO_IDENTITY_VALIDATION_FAILED");}
}
async function inspectIdentity(directory,{includeKey=false}={}){
 await privateDirectory(directory,{create:false});
 const certPath=path.join(directory,"client.pem"),keyPath=path.join(directory,"client-key.pem");
 let certificate,key;
 try{[certificate,key]=await Promise.all([privateRead(certPath,8192),privateRead(keyPath,16384)]);}
 catch{throw Error("OPENBAO_IDENTITY_INCOMPLETE");}
 const x509=new X509Certificate(certificate);
 if(x509.subject!==SUBJECT||!validNow(x509))
  throw Error("OPENBAO_IDENTITY_CERTIFICATE_INVALID");
 const [usage,basic,pubCert,pubKey,verified]=await Promise.all([
  openssl(["x509","-in",certPath,"-noout","-ext","extendedKeyUsage"],directory),
  openssl(["x509","-in",certPath,"-noout","-ext","basicConstraints"],directory),
  openssl(["x509","-in",certPath,"-pubkey","-noout"],directory),
  openssl(["pkey","-in",keyPath,"-pubout"],directory),
  openssl(["verify","-trusted",certPath,"-check_ss_sig","-purpose","sslclient",certPath],directory)
 ]);
 if(!usage.stdout.includes("TLS Web Client Authentication")||
    !basic.stdout.includes("CA:FALSE")||
    pubCert.stdout.trim()!==pubKey.stdout.trim()||
    !verified.stdout.includes(": OK"))
  throw Error("OPENBAO_IDENTITY_VALIDATION_FAILED");
 return {
  certificate:certificate.toString("utf8"),
  fingerprint:createHash("sha256").update(x509.raw).digest("hex"),
  subject:SUBJECT,
  expiresAt:new Date(x509.validTo).toISOString(),
  ...(includeKey?{key}:{})
 };
}
async function createIdentity(directory){
 await privateDirectory(directory);
 const identityPath=path.join(directory,"identity");
 try{
  const info=await lstat(identityPath);
  if(!info.isDirectory()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)!==0)
   throw Error("OPENBAO_IDENTITY_DIRECTORY_INVALID");
  return await inspectIdentity(identityPath);
 }catch(error){
  if(error.code!=="ENOENT")throw error;
 }
 const temp=await mkdtemp(path.join(directory,".identity-"));
 try{
  await openssl([
   "req","-x509","-newkey","rsa:3072","-nodes","-sha256","-days","365",
   "-subj","/"+SUBJECT,
   "-addext","basicConstraints=critical,CA:FALSE",
   "-addext","keyUsage=critical,digitalSignature,keyEncipherment",
   "-addext","extendedKeyUsage=clientAuth",
   "-keyout","client-key.pem","-out","client.pem"
  ],temp);
  await chmod(path.join(temp,"client-key.pem"),0o600);
  await chmod(path.join(temp,"client.pem"),0o600);
  await inspectIdentity(temp);
  await rename(temp,identityPath);
  await chmod(identityPath,0o700);
  return await inspectIdentity(identityPath);
 }catch(error){
  await rm(temp,{recursive:true,force:true});
  throw error;
 }
}
// Read-only inspection: never generates or repairs an identity.
export async function inspectCentralClientIdentity(directory){
 if(!directory)throw Error("OPENBAO_IDENTITY_DIRECTORY_INVALID");
 try{await privateDirectory(directory,{create:false});}catch(error){if(error?.code==="ENOENT")return null;throw error;}
 try{return await inspectIdentity(path.join(directory,"identity"));}catch(error){if(error?.code==="ENOENT")return null;throw error;}
}
export function ensureCentralClientIdentity(directory,{allowedRoot="/data/central"}={}){
 if(typeof directory!=="string"||typeof allowedRoot!=="string"||!path.isAbsolute(directory)||!path.isAbsolute(allowedRoot)||
    !path.resolve(directory).startsWith(path.resolve(allowedRoot)+path.sep))
  return Promise.reject(Error("OPENBAO_IDENTITY_PATH_INVALID"));
 const existing=pending.get(directory);if(existing)return existing;
 const task=createIdentity(directory).finally(()=>pending.delete(directory));
 pending.set(directory,task);return task;
}


const OPENBAO_HOST="45c28620-openbao";
const OPENBAO_ORIGIN="https://45c28620-openbao:18447";
const SERVER_SUBJECT="CN=45c28620-openbao-server";

function validNow(certificate){
 const now=Date.now();
 return Date.parse(certificate.validFrom)<=now&&Date.parse(certificate.validTo)>now+600000;
}

async function validateServerCertificate(directory,certificate){
 if(typeof certificate!=="string"||certificate.length<1||certificate.length>8192||
    certificate.split("-----BEGIN CERTIFICATE-----").length!==2||
    certificate.split("-----END CERTIFICATE-----").length!==2||certificate.includes("PRIVATE KEY"))
  throw Error("OPENBAO_SERVER_CERTIFICATE_INVALID");
 const temp=await mkdtemp(path.join(directory,".server-cert-"));
 const certPath=path.join(temp,"server.pem");
 try{
  const handle=await open(certPath,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);
  try{await handle.writeFile(certificate);await handle.sync();}finally{await handle.close();}
  const x509=new X509Certificate(certificate);
  if(!validNow(x509))throw Error("OPENBAO_SERVER_CERTIFICATE_INVALID");
  const [usage,basic,keyUsage,verified]=await Promise.all([
   openssl(["x509","-in",certPath,"-noout","-ext","extendedKeyUsage"],temp),
   openssl(["x509","-in",certPath,"-noout","-ext","basicConstraints"],temp),
   openssl(["x509","-in",certPath,"-noout","-ext","keyUsage"],temp),
   openssl(["verify","-trusted",certPath,"-check_ss_sig","-purpose","sslserver",certPath],temp)
  ]);
  if(x509.subject!==SERVER_SUBJECT||
     !x509.checkHost(OPENBAO_HOST,{subject:"never",wildcards:false})||
     !usage.stdout.includes("TLS Web Server Authentication")||
     !basic.stdout.includes("CA:FALSE")||
     !keyUsage.stdout.includes("Digital Signature")||
     !keyUsage.stdout.includes("Key Encipherment")||
     !verified.stdout.includes(": OK"))
   throw Error("OPENBAO_SERVER_CERTIFICATE_INVALID");
  return createHash("sha256").update(x509.raw).digest("hex");
 }catch(error){
  if(error?.message==="OPENBAO_SERVER_CERTIFICATE_INVALID")throw error;
  throw Error("OPENBAO_SERVER_CERTIFICATE_INVALID");
 }finally{
  await rm(temp,{recursive:true,force:true});
 }
}
async function writePrivateOnce(directory,name,value){
 const target=path.join(directory,name);
 const data=Buffer.isBuffer(value)?value:Buffer.from(value,"utf8");
 try{
  const existing=await privateRead(target,65536);
  if(!existing.equals(data))throw Error("OPENBAO_SERVER_CERTIFICATE_ALREADY_CONFIGURED");
  return;
 }catch(error){
  if(error?.code!=="ENOENT")throw error;
 }
 const temporary=path.join(directory,"."+name+"."+randomBytes(8).toString("hex")+".tmp");
 const handle=await open(temporary,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);
 try{await handle.writeFile(data);await handle.sync();}finally{await handle.close();}
 try{await link(temporary,target);}catch(error){
  if(error?.code!=="EEXIST")throw error;
  const existing=await privateRead(target,65536);
  if(!existing.equals(data))throw Error("OPENBAO_SERVER_CERTIFICATE_ALREADY_CONFIGURED");
 }finally{await unlink(temporary).catch(()=>{});}
 const dir=await open(directory,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);
 try{await dir.sync();}finally{await dir.close();}
}
export async function configureOpenBaoConnection(directory,serverCertificate,{allowedRoot="/data/central"}={}){
 if(typeof directory!=="string"||typeof allowedRoot!=="string"||!path.isAbsolute(directory)||!path.isAbsolute(allowedRoot)||
    !path.resolve(directory).startsWith(path.resolve(allowedRoot)+path.sep))
  throw Error("OPENBAO_IDENTITY_PATH_INVALID");
 await privateDirectory(directory);
 await ensureCentralClientIdentity(directory,{allowedRoot});
 const fingerprint=await validateServerCertificate(directory,serverCertificate);
 const caPath=path.join(directory,"ca.pem");
 try{
  const existing=await privateRead(caPath,8192);
  const existingFingerprint=createHash("sha256").update(new X509Certificate(existing).raw).digest("hex");
  if(existingFingerprint!==fingerprint)throw Error("OPENBAO_SERVER_CERTIFICATE_ALREADY_CONFIGURED");
 }catch(error){if(error?.code!=="ENOENT")throw error;}
 const originPath=path.join(directory,"origin");
 try{
  const existing=(await privateRead(originPath,512)).toString("utf8").trim();
  if(existing!==OPENBAO_ORIGIN)throw Error("OPENBAO_SERVER_CERTIFICATE_ALREADY_CONFIGURED");
 }catch(error){if(error?.code!=="ENOENT")throw error;}
 await writePrivateOnce(directory,"ca.pem",serverCertificate);
 await writePrivateOnce(directory,"origin",OPENBAO_ORIGIN+"\n");
 return {configured:true,origin:OPENBAO_ORIGIN,fingerprint};
}


export async function loadOpenBaoConnection(directory){
 let ca,origin;
 try{
  await privateDirectory(directory,{create:false});
  origin=(await privateRead(path.join(directory,"origin"),512)).toString("utf8").trim();
  ca=await privateRead(path.join(directory,"ca.pem"),8192);
 }catch(error){
  if(error?.code==="ENOENT")return null;
  throw error;
 }
 if(origin!==OPENBAO_ORIGIN)throw Error("OPENBAO_ORIGIN_INVALID");
 const fingerprint=await validateServerCertificate(directory,ca.toString("utf8"));
 const {certificate:cert,key}=await inspectIdentity(path.join(directory,"identity"),{includeKey:true});
 return {origin,ca,cert,key,fingerprint};
}
