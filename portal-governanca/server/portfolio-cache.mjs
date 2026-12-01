import {randomUUID} from "node:crypto";
import {constants} from "node:fs";
import {mkdir,open,rename,unlink} from "node:fs/promises";
import path from "node:path";

const MAX_CACHE_BYTES=10*1024*1024;
const READ_FLAGS=constants.O_RDONLY|(constants.O_NOFOLLOW??0);
const WRITE_FLAGS=constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|(constants.O_NOFOLLOW??0);

function validSnapshot(value){
 return Boolean(value&&typeof value==="object"&&!Array.isArray(value)
  &&typeof value.source==="string"&&typeof value.checkedAt==="string"
  &&value.discovery&&typeof value.discovery==="object"&&Array.isArray(value.projects));
}

export function createPortfolioCache({filePath=""}={}){
 async function read(){
  if(!filePath)return null;
  let handle;
  try{
   handle=await open(filePath,READ_FLAGS);
   const info=await handle.stat();
   if(!info.isFile()||info.size>MAX_CACHE_BYTES)return null;
   const raw=await handle.readFile("utf8");
   const value=JSON.parse(raw);
   if(value?.schemaVersion!==1||!Number.isSafeInteger(value.savedAt)||value.savedAt<1||!validSnapshot(value.payload))return null;
   return{cachedAt:value.savedAt,payload:value.payload};
  }catch(error){
   if(error?.code==="ENOENT")return null;
   return null;
  }finally{
   if(handle)await handle.close().catch(()=>{});
  }
 }

 async function write(payload){
  if(!filePath)return false;
  if(!validSnapshot(payload))throw new TypeError("Snapshot GitHub inválido para persistência.");
  const serialized=JSON.stringify({schemaVersion:1,savedAt:Date.now(),payload})+"\n";
  if(Buffer.byteLength(serialized)>MAX_CACHE_BYTES)return false;
  const directory=path.dirname(filePath);
  await mkdir(directory,{recursive:true,mode:0o700});
  const temporary=path.join(directory,"."+path.basename(filePath)+"."+randomUUID()+".tmp");
  let handle;
  try{
   handle=await open(temporary,WRITE_FLAGS,0o600);
   await handle.writeFile(serialized,"utf8");
   await handle.sync();
   await handle.close();
   handle=null;
   await rename(temporary,filePath);
   return true;
  }catch(error){
   if(handle)await handle.close().catch(()=>{});
   await unlink(temporary).catch(()=>{});
   throw error;
  }
 }
 return{read,write};
}
