import {AsyncLocalStorage} from 'node:async_hooks';
import {lstat} from 'node:fs/promises';
import path from 'node:path';
import {readPrivate} from './credential-admin.mjs';
import {createSharedCredentialReader} from './shared-credential.mjs';

const nameRE=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const pinRE=/^[a-f0-9]{64}$/;
const unavailable=()=>Object.assign(Error('KANBAN_SHARED_CREDENTIAL_UNAVAILABLE'),{status:503,code:'KANBAN_SHARED_CREDENTIAL_UNAVAILABLE'});

export function operationCredentials({reader,repositoryRead,projectsWrite}){
 const context=new AsyncLocalStorage();
 let pending=Promise.resolve();
 function obtain(name){
  const scope=context.getStore();
  if(!scope)throw unavailable();
  if(!scope.has(name)){
   const read=pending.then(async()=>{
    try{
     const record=await reader.read(name);
     if(!record||typeof record.value!=='string'||!record.value)throw unavailable();
     return record.value;
    }catch{throw unavailable();}
   });
   pending=read.then(()=>undefined,()=>undefined);
   scope.set(name,read);
  }
  return scope.get(name);
 }
 return Object.freeze({
  run: action=>context.run(new Map(),action),
  repository:()=>obtain(repositoryRead),
  projects:()=>obtain(projectsWrite)
 });
}

export async function loadSharedProjectCredentials(directory){
 const info=await lstat(directory);
 if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw unavailable();
 const bytes=(name,limit)=>readPrivate(path.join(directory,name),limit);
 const [settings,origin,ca,cert,key]=await Promise.all([
  bytes('binding.json',4096).then(v=>JSON.parse(v.toString('utf8'))),
  bytes('origin',512).then(v=>v.toString('utf8').trim()),
  ...['ca.pem','client.pem','client-key.pem'].map(name=>bytes(name,65536))
 ]);
 if(!settings||Array.isArray(settings)||Object.keys(settings).sort().join(',')!=='app,projectsWrite,repositoryRead,serverFingerprint'||
    ![settings.app,settings.projectsWrite,settings.repositoryRead].every(v=>typeof v==='string'&&nameRE.test(v))||
    typeof settings.serverFingerprint!=='string'||!pinRE.test(settings.serverFingerprint))throw unavailable();
 const reader=createSharedCredentialReader({origin,ca,cert,key,app:settings.app,serverFingerprint:settings.serverFingerprint});
 return operationCredentials({reader,repositoryRead:settings.repositoryRead,projectsWrite:settings.projectsWrite});
}
