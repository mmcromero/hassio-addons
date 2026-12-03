// Memory-only direct consumer. Only invoke from the pinned mTLS router.
import {createHash} from "node:crypto";
const lease=/^[a-f0-9]{32}$/,hash=/^[a-f0-9]{64}$/;
const digest=value=>createHash("sha256").update(value,"ascii").digest("hex");
const equalKeys=(v,keys)=>Object.keys(v).sort().join(",")===[...keys].sort().join(",");
export function createDirectConsumer({probe,invoke,now=Date.now,max=100}){
 const entries=new Map();
 const prune=()=>{for(const [id,entry] of entries)if(entry.expires<=now())entries.delete(id);};
 const receipt=id=>({lease_id:id,credential_id:id.slice(0,16),state:"direct_consumer_verified"});
 async function dispatch(v){
  if(!v||typeof v!=="object"||Array.isArray(v)||typeof v.lease_id!=="string"||typeof v.token_hash!=="string"||!lease.test(v.lease_id)||!hash.test(v.token_hash)||!Number.isSafeInteger(v.expires_at))throw Error("DIRECT_INVALID");
  const {operation,lease_id:id,token_hash:h,expires_at:expires}=v;
  const keys=["operation","lease_id","token_hash","expires_at"];
  if(!equalKeys(v,operation==="deliver"?[...keys,"bearer"]:keys))throw Error("DIRECT_INVALID");
  prune();
  const old=entries.get(id);
  if(old&&(old.hash!==h||old.expires!==expires))throw Error("DIRECT_COLLISION");
  if(operation==="deliver"){
   if(expires<=now()||expires>now()+900000||typeof v.bearer!=="string"||!hash.test(v.bearer)||digest(v.bearer)!==h)throw Error("DIRECT_BINDING");
   if(!old&&entries.size>=max)throw Error("DIRECT_LIMIT");
   if(old&&old.bearer!==v.bearer)throw Error("DIRECT_COLLISION");
   entries.set(id,{hash:h,expires,bearer:v.bearer,confirmed:old?.confirmed??false});
   return receipt(id);
  }
  if(operation==="inspect"){
   if(!old||expires<=now())throw Error("DIRECT_ABSENT");
   return receipt(id);
  }
  if(operation==="used"||operation==="denied"){
   if(!old||operation==="used"&&expires<=now())throw Error("DIRECT_ABSENT");
   if(await probe(old.bearer,operation)!==true)throw Error("DIRECT_PROOF");
   if(operation==="used"&&entries.get(id)===old&&old.expires>now())old.confirmed=true;
   return {observation:operation};
  }
  if(operation==="remove"){
   // Caller may only remove after the independently checked destination denial.
   entries.delete(id);
   return {state:"consumer_absent"};
  }
  throw Error("DIRECT_OPERATION");
 }
 // Agent-facing calls are separate from provisioning and never return the bearer.
 dispatch.invoke=async function(id,message,sessionId){
  if(typeof id!=="string"||!lease.test(id)||typeof invoke!=="function")throw Error("DIRECT_INVALID");
  prune();
  const entry=entries.get(id);
  if(!entry||entry.expires<=now())throw Error("DIRECT_ABSENT");
  return invoke(entry.bearer,message,sessionId);
 };
 dispatch.current=()=>{
  prune();const valid=[...entries.entries()].filter(([,v])=>v.confirmed).sort((a,b)=>b[1].expires-a[1].expires);
  if(!valid.length||valid.length>1&&valid[0][1].expires===valid[1][1].expires)throw Error("DIRECT_ABSENT");
  return {lease_id:valid[0][0],expires_at:valid[0][1].expires};
 };
 return dispatch;
}
