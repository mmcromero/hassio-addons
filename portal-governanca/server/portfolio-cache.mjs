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

export function assessPortfolioSnapshot(value){
 if(!validSnapshot(value))return{quality:"invalid",usable:false,complete:false,projects:0,repositories:0,warnings:0,statusCounts:{}};
 const warnings=Array.isArray(value.discovery.warnings)?value.discovery.warnings:[];
 const repositories=value.projects.flatMap(project=>Array.isArray(project?.repositories)?project.repositories:[]);
 const statusCounts={};
 for(const repository of repositories){
  const status=typeof repository?.snapshot?.status==="string"?repository.snapshot.status:"not_queried";
  statusCounts[status]=(statusCounts[status]||0)+1;
 }
 const complete=warnings.length===0&&repositories.every(repository=>repository?.snapshot?.status==="ok");
 const usable=complete||value.projects.length>0;
 return{
  quality:complete?"complete":usable?"partial":"unusable",
  usable,complete,projects:value.projects.length,repositories:repositories.length,
  warnings:warnings.length,statusCounts
 };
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
  const nextQuality=assessPortfolioSnapshot(payload);
  if(!filePath)return{written:false,reason:"disabled",quality:nextQuality.quality};
  if(!nextQuality.usable)return{written:false,reason:"not_usable",quality:nextQuality.quality};
  const existing=await read();
  const existingQuality=existing?assessPortfolioSnapshot(existing.payload):null;
  if(existingQuality?.complete&&!nextQuality.complete){
   return{written:false,reason:"preserved_complete",quality:nextQuality.quality};
  }
  const serialized=JSON.stringify({schemaVersion:1,savedAt:Date.now(),payload})+"\n";
  if(Buffer.byteLength(serialized)>MAX_CACHE_BYTES)return{written:false,reason:"too_large",quality:nextQuality.quality};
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
   return{written:true,reason:"written",quality:nextQuality.quality};
  }catch(error){
   if(handle)await handle.close().catch(()=>{});
   await unlink(temporary).catch(()=>{});
   throw error;
  }
 }
 return{read,write};
}
