const STATES=new Set(["empty","stored","unconfirmed","unavailable"]);
const VAULT_STATES=new Set(["locked","unlocked","not_initialized","unknown"]);
const RISK=new Set(["SWAP_DETECTED","MONITOR_UNAVAILABLE","MONITOR_STALE","OK","NORMAL","NO_SWAP"]);
export function inventoryDiagnostic(error){
 const code=error?.code;
 if(["ENOTFOUND","EAI_AGAIN"].includes(code))return "OPENBAO_DNS";
 if(["ECONNREFUSED","ECONNRESET","EHOSTUNREACH","ENETUNREACH"].includes(code))return "OPENBAO_CONNECTION";
 if(code==="ETIMEDOUT"||error?.message==="ADMIN_TIMEOUT")return "OPENBAO_TIMEOUT";
 if(typeof code==="string"&&(/^(?:ERR_TLS_|CERT_|UNABLE_TO_|DEPTH_ZERO_)/.test(code)||code==="SELF_SIGNED_CERT_IN_CHAIN"||error?.message==="OPENBAO_SERVER_PIN_MISMATCH"))return "OPENBAO_TLS";
 if(error?.message==="ADMIN_RESPONSE_INVALID"||error?.message==="ADMIN_RESPONSE_LIMIT")return "OPENBAO_INVENTORY_RESPONSE_INVALID";
 return "OPENBAO_TRANSPORT";
}
export async function readOwnerInventory(admin,principal,report=()=>{}){
 const failed=(code,remoteStatus)=>{const diagnostic={stage:"inventory_list",code,...(Number.isInteger(remoteStatus)&&remoteStatus>=100&&remoteStatus<=599?{remoteStatus}:{})};report(diagnostic);return {status:{state:"unavailable",write_enabled:false,...diagnostic},items:[]};};
 if(!/^[a-f0-9]{32}$/.test(String(principal||"")))return failed("OWNER_SESSION_INVALID");
 if(typeof admin?.ownerInventory!=="function")return failed("OPENBAO_ADMIN_NOT_CONFIGURED");
 let reply;try{reply=await admin.ownerInventory({operation:"inventory_list",principal});}catch(error){return failed(inventoryDiagnostic(error));}
 if(reply?.status!==200)return failed("OPENBAO_REMOTE_REJECTED",reply?.remoteStatus??reply?.status);
 const data=reply.data;
 if(!Array.isArray(data?.credentials)||data.credentials.length>256||typeof data.write_enabled!=="boolean")return failed("OPENBAO_INVENTORY_RESPONSE_INVALID");
 const items=[];
 for(const row of data.credentials){
  if(!/^[a-f0-9]{32}$/.test(row?.id||"")||typeof row.credential!=="string"||typeof row.label!=="string"||Array.from(row.label).length>160||items.some(item=>item.id===row.id))return failed("OPENBAO_INVENTORY_RESPONSE_INVALID");
  const validCredential=/^[a-z0-9][a-z0-9_-]{0,79}$/.test(row.credential);
  if(!validCredential&&!(row.credential===""&&row.state==="unavailable"))return failed("OPENBAO_INVENTORY_RESPONSE_INVALID");
  items.push({id:row.id,credential:row.credential,label:row.label,state:STATES.has(row.state)?row.state:"unavailable"});
 }
 const risk=RISK.has(data.risk_state)?data.risk_state:"MONITOR_UNAVAILABLE";
 report({stage:"inventory_list",code:"OPENBAO_INVENTORY_READ",remoteStatus:200,records:items.length});
 return {status:{state:data.write_enabled?"ready":"blocked",write_enabled:data.write_enabled,risk_state:risk,...(VAULT_STATES.has(data.vault_state)?{vault_state:data.vault_state}:{})},items};
}

export function reconcileVaultState(catalogState,rowState){
 if(!rowState)return catalogState;
 if(rowState==="stored")return "stored";
 if(rowState==="empty")return ["stored","unconfirmed"].includes(catalogState)?"unconfirmed":"pending";
 if(rowState==="unavailable"||rowState==="unconfirmed")return catalogState==="stored"?"stored":"unconfirmed";
 return catalogState;
}
