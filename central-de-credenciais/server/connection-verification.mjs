import {inspectCentralClientIdentity} from "./openbao-identity.mjs";
import {configureExternalProfileAdmin} from "./external-profile-admin.mjs";
import {readOwnerInventory} from "./inventory-read.mjs";

// No pairing, creation, secret read or write: validate local identity and perform
// the existing authenticated inventory_list over the pinned mTLS transport.
export async function verifyOwnerConnection(directory,principal,report=()=>{},deps={}){
 const inspect=deps.inspect||inspectCentralClientIdentity;
 const configure=deps.configure||configureExternalProfileAdmin;
 const read=deps.read||readOwnerInventory;
 let identity,admin;
 const result=(state,live,expiresAt)=>({verification:{state,checkedAt:new Date().toISOString(),...(expiresAt?{expiresAt}:{})},live});
 const unavailable=code=>({status:{state:"unavailable",write_enabled:false,stage:"connection_verification",code},items:[]});
 try{identity=await inspect(directory);}catch{return result("identity_invalid",unavailable("OPENBAO_IDENTITY_INVALID"));}
 if(!identity)return result("identity_missing",unavailable("OPENBAO_IDENTITY_MISSING"));
 try{admin=await configure(directory);}catch{return result("configuration_invalid",unavailable("OPENBAO_ADMIN_CONFIGURATION_INVALID"),identity.expiresAt);}
 if(!admin)return result("configuration_missing",unavailable("OPENBAO_ADMIN_NOT_CONFIGURED"),identity.expiresAt);
 const live=await read(admin,principal,report);
 return result(["ready","blocked"].includes(live.status.state)?"verified":"connection_failed",live,identity.expiresAt);
}
