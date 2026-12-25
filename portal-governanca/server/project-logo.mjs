const LOGO_PATH=".github/portal-logo.png";
const TTL=5*60_000, RETRY=30_000, MAX_BYTES=128*1024;
const PNG_SIGNATURE=Buffer.from([137,80,78,71,13,10,26,10]);

export function decodeLogo(data){
 if(data?.type!=="file"||data.encoding!=="base64"||!Number.isSafeInteger(data.size)||data.size<45||data.size>MAX_BYTES||typeof data.content!=="string"||data.content.length>Math.ceil(MAX_BYTES/3)*4+4096)return null;
 const encoded=data.content.replace(/\r?\n/g,"");
 if(encoded.length>Math.ceil(MAX_BYTES/3)*4||!/^[A-Za-z0-9+/]+={0,2}$/.test(encoded))return null;
 const bytes=Buffer.from(encoded,"base64");
 if(bytes.length!==data.size||bytes.toString("base64")!==encoded||!bytes.subarray(0,8).equals(PNG_SIGNATURE))return null;
 if(bytes.readUInt32BE(8)!==13||bytes.toString("ascii",12,16)!=="IHDR")return null;
 const width=bytes.readUInt32BE(16),height=bytes.readUInt32BE(20);
 if(width<1||height<1||width>1024||height>1024)return null;
 let hasData=false;
 for(let offset=8;offset+12<=bytes.length;){
  const length=bytes.readUInt32BE(offset),type=bytes.toString("ascii",offset+4,offset+8),end=offset+12+length;
  if(end>bytes.length)return null;
  if(type==="IDAT"&&length>0)hasData=true;
  if(type==="IEND")return length===0&&hasData&&end===bytes.length?bytes:null;
  offset=end;
 }
 return null;
}

function isPrimary(role){
 const normalized=String(role||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().trim();
 return /^(?:principal|repositorio principal|primary|primary repository)(?:\s*(?:[—–:-]|\().*)?$/.test(normalized);
}

export function createProjectLogoLookup({read,clock=Date.now,log=()=>{}}){
 const cache=new Map(),pending=new Map();
 function remember(key,value){
  cache.delete(key);
  while(cache.size>=96)cache.delete(cache.keys().next().value);
  cache.set(key,value);
  return value;
 }
 async function check(repo,key,previous){
  try{
   const data=await read("/repos/"+repo.fullName+"/contents/"+LOGO_PATH+"?ref="+encodeURIComponent(repo.defaultBranch));
   const bytes=decodeLogo(data);
   if(!bytes)log("project_logo_invalid",{repository:repo.fullName});
   return remember(key,{bytes,expires:clock()+TTL});
  }catch(error){
   if(error?.status===404)return remember(key,{bytes:null,expires:clock()+TTL});
   if(error?.transient||error?.status===429||error?.status>=500)
    return remember(key,{bytes:previous?.bytes??null,unknown:!previous?.bytes,expires:clock()+RETRY});
   return remember(key,{bytes:null,unknown:true,expires:clock()+RETRY});
  }
 }
 async function cachedLogo(repo){
  if(!/^mmcromero\/[-A-Za-z0-9_.]{1,100}$/.test(repo.fullName)||!repo.defaultBranch)return {unknown:true};
  const key=JSON.stringify([repo.fullName,repo.defaultBranch]);
  const previous=cache.get(key);
  if(previous?.expires>clock())return previous;
  if(!pending.has(key))pending.set(key,check(repo,key,previous).finally(()=>pending.delete(key)));
  return pending.get(key);
 }
 const conflictLogged=new Set();
 return async function getLogo(project){
  const repos=project?.repositories||[];
  if(!repos.length)return null;
  const primary=repos.filter(repo=>isPrimary(repo.role));
  if(primary.length===1){
   const result=await cachedLogo(primary[0]);
   if(result.bytes||result.unknown)return result.bytes??null;
  }
  const found=await Promise.all(repos.filter(repo=>primary.length!==1||repo!==primary[0]).map(cachedLogo));
  const candidates=found.filter(result=>result.bytes);
  if(candidates.length===1&&!found.some(result=>result.unknown))return candidates[0].bytes;
  if(candidates.length>1&&!conflictLogged.has(project.id)){
   if(conflictLogged.size>=96)conflictLogged.delete(conflictLogged.values().next().value);
   conflictLogged.add(project.id);
   log("project_logo_ambiguous",{projectId:project.id});
  }else if(candidates.length<2)conflictLogged.delete(project.id);
  return null;
 };
}
