import {randomUUID} from "node:crypto";
import {constants} from "node:fs";
import {mkdir,open,rename,unlink} from "node:fs/promises";
import path from "node:path";
const MAX_CACHE_BYTES=10*1024*1024,READ_FLAGS=constants.O_RDONLY|(constants.O_NOFOLLOW??0),WRITE_FLAGS=constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|(constants.O_NOFOLLOW??0);
const nullableText=(v,max=512)=>v===null||(typeof v==="string"&&v.length<=max),validDate=v=>typeof v==="string"&&Number.isFinite(Date.parse(v));
function validCatalog(v){
 if(!v||typeof v!=="object"||Array.isArray(v)||v.owner!=="mmcromero"||v.marker!==".portal-governanca.json"||!validDate(v.checkedAt)||!Array.isArray(v.repositories)||v.repositories.length>10000||(v.updatedAt!==undefined&&!validDate(v.updatedAt))||(v.warnings!==undefined&&!Array.isArray(v.warnings)))return false;
 const seen=new Set();for(const r of v.repositories){if(!r||typeof r!=="object"||Array.isArray(r)||typeof r.fullName!=="string"||!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(r.fullName)||seen.has(r.fullName)||typeof r.defaultBranch!=="string"||r.defaultBranch.length>255||typeof r.description!=="string"||r.description.length>2000||r.htmlUrl!=="https://github.com/"+r.fullName||typeof r.archived!=="boolean"||!["available","registered","disabled","invalid","unavailable"].includes(r.markerStatus)||!nullableText(r.nodeId,256)||!nullableText(r.projectId,120)||!nullableText(r.projectName,120)||!nullableText(r.projectDomain,120)||!nullableText(r.projectSummary,2000)||!nullableText(r.role,120))return false;if(r.error!==undefined&&r.error!==null&&(typeof r.error!=="object"||typeof r.error.code!=="string"||typeof r.error.message!=="string"))return false;seen.add(r.fullName);}
 if(v.warnings&&v.warnings.some(w=>!w||typeof w.repository!=="string"||typeof w.code!=="string"||typeof w.message!=="string"))return false;return true;
}
export function createRepositoryCatalogCache({filePath=""}={}){
 async function read(){if(!filePath)return null;let h;try{h=await open(filePath,READ_FLAGS);const st=await h.stat();if(!st.isFile()||st.size>MAX_CACHE_BYTES)return null;const v=JSON.parse(await h.readFile("utf8"));if(v?.schemaVersion!==1||!Number.isSafeInteger(v.savedAt)||v.savedAt<1||!validCatalog(v.payload))return null;return{cachedAt:v.savedAt,payload:v.payload};}catch{return null;}finally{if(h)await h.close().catch(()=>{});}}
 async function write(payload){if(!filePath)return{written:false,reason:"disabled"};if(!validCatalog(payload))return{written:false,reason:"invalid"};const body=JSON.stringify({schemaVersion:1,savedAt:Date.now(),payload})+"\n";if(Buffer.byteLength(body)>MAX_CACHE_BYTES)return{written:false,reason:"too_large"};const dir=path.dirname(filePath);await mkdir(dir,{recursive:true,mode:0o700});const tmp=path.join(dir,"."+path.basename(filePath)+"."+randomUUID()+".tmp");let h;try{h=await open(tmp,WRITE_FLAGS,0o600);await h.writeFile(body,"utf8");await h.sync();await h.close();h=null;await rename(tmp,filePath);return{written:true,reason:"written"};}catch(e){if(h)await h.close().catch(()=>{});await unlink(tmp).catch(()=>{});throw e;}}
 return{read,write};
}
