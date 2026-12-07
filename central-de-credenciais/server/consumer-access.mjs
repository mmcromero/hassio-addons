const id=/^[a-f0-9]{32}$/;
const pin=/^[a-f0-9]{64}$/;
const slug=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const scope=/^[a-z0-9][a-z0-9:_-]{0,79}$/;
const states=new Set(["empty","stored","authorized","suspended","expired","unconfirmed","unavailable"]);
const exact=(v,keys)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===keys;
const matches=(value,re)=>typeof value==="string"&&re.test(value);
const epoch=v=>Number.isSafeInteger(v)&&v>0&&v<=253402300799;
const label=v=>typeof v==="string"&&Array.from(v).length>0&&Array.from(v).length<=120&&!/[\x00-\x1f\x7f]/u.test(v);
const slot=v=>exact(v,"expires_at,profile")&&matches(v.profile,id)&&epoch(v.expires_at);

export function consumerAccessRequest(input,principal){
 if(!matches(principal,id)||!input||typeof input!=="object"||Array.isArray(input))return null;
 const {operation,profile,contract,binding,value}=input;
 let accepted=false;
 if(operation==="access_list")accepted=exact(input,"operation");
 if(operation==="access_prepare_pair")accepted=exact(input,"binding,operation")&&exact(binding,"fingerprint,projects,repository_read")&&
    matches(binding.fingerprint,pin)&&slot(binding.projects)&&slot(binding.repository_read)&&binding.projects.profile!==binding.repository_read.profile;
 if(operation==="access_prepare")accepted=exact(input,"contract,operation")&&
    exact(contract,"audience,consumer,credential,expires_at,fingerprint,label,purpose,scope,service")&&
    [contract.audience,contract.consumer,contract.credential,contract.service].every(v=>matches(v,slug))&&
    contract.audience!=="central-kanban-read"&&matches(contract.fingerprint,pin)&&epoch(contract.expires_at)&&
    label(contract.label)&&label(contract.purpose)&&Array.isArray(contract.scope)&&contract.scope.length>=1&&contract.scope.length<=8&&
    contract.scope.every(v=>matches(v,scope))&&[...new Set(contract.scope)].sort().join(",")===contract.scope.join(",");
 if(operation==="access_store")accepted=exact(input,"operation,profile,value")&&matches(profile,id)&&
    typeof value==="string"&&value.length>0&&Buffer.byteLength(value)<=8192&&!/[\x00-\x1f\x7f]/u.test(value);
 if(operation==="access_authorize"||operation==="access_suspend")accepted=exact(input,"operation,profile")&&matches(profile,id);
 return accepted?{...input,principal}:null;
}

export function consumerAccessReceipt(operation,data,request={}){
 if(operation==="access_list"&&Array.isArray(data?.profiles)&&data.profiles.length<=16&&typeof data.writable==="boolean"){
  const seen=new Set();
  const items=data.profiles.map(row=>{
   if(!matches(row?.id,id)||seen.has(row.id)||!label(row.label)||!states.has(row.state)||
      !(row.audience===""||matches(row.audience,slug))||!(row.expires_at===null||epoch(row.expires_at)))
    throw Error("CONSUMER_ACCESS_RESPONSE");
   seen.add(row.id);
   return {id:row.id,label:row.label,state:row.state,audience:row.audience,expires_at:row.expires_at};
  });
  return {profiles:items,writable:data.writable};
 }
 if(operation==="access_prepare_pair"&&Array.isArray(data?.profiles)&&data.profiles.length===2){
  const ids=new Set([request.binding?.repository_read?.profile,request.binding?.projects?.profile]);
  if(data.profiles.every(row=>matches(row?.id,id)&&ids.delete(row.id)&&["pending","active","suspended"].includes(row.state))&&!ids.size)
   return {prepared:true};
 }
 if(operation==="access_prepare"&&data?.state==="prepared"&&matches(data.id,id))return {prepared:true};
 if(operation==="access_store"&&data?.state==="stored"&&data.version===1)return {stored:true};
 if(["access_authorize","access_suspend"].includes(operation)&&matches(request.profile,id)&&request.profile===data?.id&&
    data?.state===(operation==="access_authorize"?"active":"suspended"))return {changed:true};
 throw Error("CONSUMER_ACCESS_RESPONSE");
}
