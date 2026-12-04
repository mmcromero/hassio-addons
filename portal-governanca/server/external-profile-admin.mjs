import {lstat} from "node:fs/promises";
import {configureCredentialAdmin} from "./credential-admin.mjs";
import {isIngressPeer} from "./ingress.mjs";

const ID=/^[a-f0-9]{32}$/;
const STATES=new Set(["empty","stored","authorized","suspended","expired","unconfirmed","unavailable"]);
const RECEIPTS={register:"prepared",store:"stored",authorize:"active",suspend:"suspended"};
const credentialId=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const isId=value=>typeof value==="string"&&ID.test(value);

export function ownerPrincipal(req,ingressMode,{allowMissingOrigin=false}={}){
 if(!ingressMode||!isIngressPeer(req.socket.remoteAddress))return null;
 const headers=req.headersDistinct;
 const principals=headers["x-remote-user-id"]??[];
 const origins=headers.origin??[];
 const hosts=headers.host??[];
 if(principals.length!==1||hosts.length!==1||origins.length>1||
    (!allowMissingOrigin&&origins.length!==1))return null;
 const [principal]=principals;
 const [host]=hosts;
 if(!isId(principal)||typeof host!=="string"||!host)return null;
 if(origins.length===1&&origins[0]!==`https://${host}`)return null;
 return principal;
}

export function externalProfileRequest(input,principal){
 if(!input||typeof input!=="object"||Array.isArray(input)||!isId(principal))return null;
 const {operation,reauth,profile,contract,value}=input;
 const keys=Object.keys(input).sort().join(",");
 if(operation==="list"&&keys==="operation,reauth")return {operation,reauth,principal};
 if(operation==="register"&&keys==="contract,operation,reauth")return {operation,reauth,principal,contract};
 if(!isId(profile))return null;
 if(operation==="store"&&keys==="operation,profile,reauth,value")return {operation,reauth,principal,profile,value};
 if((operation==="authorize"||operation==="suspend")&&keys==="operation,profile,reauth")return {operation,reauth,principal,profile};
 return null;
}

export function externalProfileReceipt(operation,data){
 if(operation==="list"&&Array.isArray(data?.profiles)&&data.profiles.length<=16){
  const profiles=data.profiles.map(row=>{
   if(!isId(row?.id)||!STATES.has(row.state)||typeof row.label!=="string"||row.label.length>240)throw Error("EXTERNAL_PROFILE_RESPONSE");
   return {id:row.id,label:row.label,state:row.state};
  });
  return {profiles};
 }
 if(Object.hasOwn(RECEIPTS,operation)&&data?.state===RECEIPTS[operation]){
  if(operation==="store"&&data.version===1&&["service","consumer","credential"].every(key=>typeof data[key]==="string"&&credentialId.test(data[key])))return {state:"stored",version:1};
  if(operation!=="store"&&isId(data.id))return {state:data.state,id:data.id};
 }
 throw Error("EXTERNAL_PROFILE_RESPONSE");
}

export async function configureExternalProfileAdmin(directory){
 if(!directory)return null;
 try{await lstat(directory);}
 catch(error){if(error.code==="ENOENT")return null;throw error;}
 return configureCredentialAdmin({
  PORTAL_CREDENTIAL_ADMIN_ENABLED:"true",PORTAL_CREDENTIAL_ADMIN_DIRECTORY:directory
 },{externalProfiles:true});
}
