const ID=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const PRINCIPAL=/^[a-f0-9]{32}$/;
const PIN=/^[a-f0-9]{64}$/;
const SCOPE=/^[a-z0-9][a-z0-9:_-]{0,79}$/;
const match=(v,r)=>typeof v==="string"&&r.test(v);
const isObject=v=>Boolean(v)&&typeof v==="object"&&!Array.isArray(v);
const exact=(v,k)=>isObject(v)&&Object.keys(v).sort().join(",")===k;
const label=v=>typeof v==="string"&&Array.from(v).length>0&&Array.from(v).length<=120&&!/[\x00-\x1f\x7f]/u.test(v);
const version=v=>Number.isSafeInteger(v)&&v>=0&&v<Number.MAX_SAFE_INTEGER;
const scopes=v=>Array.isArray(v)&&v.length>=1&&v.length<=8&&v.every(s=>match(s,SCOPE))&&[...new Set(v)].sort().join(",")===v.join(",");

export function sharedRequest(input,principal){
 if(!isObject(input)||!match(principal,PRINCIPAL))return null;
 const {operation,name,app,fingerprint,expected,value,contract,source_id,scope}=input;
 if(["shared_list","shared_sources"].includes(operation)&&exact(input,"operation"))return {operation,principal};
 if(operation==="shared_link"&&exact(input,"name,operation,scope,source_id")&&match(name,ID)&&match(source_id,PRINCIPAL)&&scopes(scope))
  return {operation,principal,name,source_id,scope};
 if(operation==="shared_register"&&exact(input,"contract,operation")&&exact(contract,"label,name,provider,scope")&&
    match(contract.name,ID)&&match(contract.provider,ID)&&label(contract.label)&&scopes(contract.scope))return {operation,principal,contract};
 if(!match(name,ID))return null;
 if(operation==="shared_rotate"&&exact(input,"expected,name,operation,value")&&version(expected)&&
    typeof value==="string"&&value.length>0&&Buffer.byteLength(value)<=8192&&!/[\x00-\x1f\x7f]/u.test(value))
  return {operation,principal,name,expected,value};
 if(!match(app,ID))return null;
 if(operation==="shared_grant"&&exact(input,"app,fingerprint,name,operation")&&match(fingerprint,PIN))
  return {operation,principal,name,app,fingerprint};
 if(operation==="shared_revoke"&&exact(input,"app,name,operation"))return {operation,principal,name,app};
 return null;
}

export function sharedReceipt(req,data){
 if(req.operation==="shared_sources"&&Array.isArray(data?.sources)&&data.sources.length<=64&&typeof data.writable==="boolean"){
  const ids=new Set();
  return {writable:data.writable,sources:data.sources.map(row=>{
   if(!match(row?.id,PRINCIPAL)||ids.has(row.id)||typeof row.label!=="string"||
      Array.from(row.label).length<1||Array.from(row.label).length>160||/[\x00-\x1f\x7f]/u.test(row.label))throw Error("SHARED_RESPONSE_INVALID");
   ids.add(row.id);return {id:row.id,label:row.label};
  })};
 }
 if(req.operation==="shared_list"&&Array.isArray(data?.credentials)&&data.credentials.length<=32&&typeof data.writable==="boolean"){
  const names=new Set();
  return {writable:data.writable,...(data.source_mapping===true?{source_mapping:true}:{}),credentials:data.credentials.map(row=>{
   if(!match(row?.name,ID)||names.has(row.name)||!match(row.provider,ID)||!label(row.label)||!scopes(row.scope)||
     !(row.version===null||version(row.version))||!Array.isArray(row.apps)||row.apps.length>32)throw Error("SHARED_RESPONSE_INVALID");
   names.add(row.name);
   if(row.source_id!==undefined&&!match(row.source_id,PRINCIPAL))throw Error("SHARED_RESPONSE_INVALID");
   const apps=new Set();
   return {name:row.name,provider:row.provider,label:row.label,scope:row.scope,version:row.version,...(row.source_id?{source_id:row.source_id}:{}),apps:row.apps.map(grant=>{
    if(!match(grant?.app,ID)||apps.has(grant.app)||typeof grant.active!=="boolean")throw Error("SHARED_RESPONSE_INVALID");
    apps.add(grant.app);return {app:grant.app,active:grant.active};
   })};
  })};
 }
 if(isObject(data)&&(data.name===req.name||data.name===req.contract?.name)){
  if(["shared_register","shared_link"].includes(req.operation)&&data.state==="prepared")return {prepared:true};
  if(req.operation==="shared_rotate"&&data.version===req.expected+1)return {version:data.version};
  if(["shared_grant","shared_revoke"].includes(req.operation)&&data.app===req.app&&
      data.active===(req.operation==="shared_grant"))return {changed:true};
 }
 throw Error("SHARED_RESPONSE_INVALID");
}
