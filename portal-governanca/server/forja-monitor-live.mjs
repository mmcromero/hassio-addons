// Explicit live profile only. No fallback to mock after an authentication or transport failure.
import {open,lstat} from "node:fs/promises";
import {constants} from "node:fs";
import path from "node:path";
import {createCredentialHttpClient,privateLeaseProvider} from "./credential-http-client.mjs";
import {createTailscaleMonitorHttpClient,MONITOR_ROUTES} from "./forja-monitor-tailscale-http-client.mjs";
import {createPortalMonitor} from "./forja-monitor.mjs";
const contract={id:"monitor-reader-v1",service:"execution-monitor",consumer:"portal-monitor-reader",audience:"execution-monitor",ttl:300,scope:["monitor:read"]};
const routes=MONITOR_ROUTES;
async function readPrivate(file,max){
 if(!path.isAbsolute(file))throw Error("monitor_profile_path");
 const parent=await lstat(path.dirname(file));if(!parent.isDirectory()||parent.isSymbolicLink()||parent.uid!==process.getuid()||(parent.mode&0o077))throw Error("monitor_profile_directory");
 const f=await open(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{const s=await f.stat();if(!s.isFile()||s.uid!==process.getuid()||s.nlink!==1||(s.mode&0o077)||s.size<1||s.size>max)throw Error("monitor_profile_identity");return await f.readFile("utf8");}finally{await f.close();}
}
export async function createConfiguredPortalMonitor({configFile=process.env.PORTAL_FORJA_MONITOR_CONFIG,getPortfolio}={}){
 if(!configFile)return createPortalMonitor();
 try{
  const c=JSON.parse(await readPrivate(configFile,8192));
  if(c.mode!=="live"||typeof c.cacheFile!=="string")throw Error("monitor_profile_invalid");
  if(c.authMode==="tailscale-app-capabilities"){
   const expected=["authMode","cacheFile","connectAddress","mode","origin"];
   if(JSON.stringify(Object.keys(c).sort())!==JSON.stringify(expected))throw Error("monitor_profile_invalid");
   if(!path.isAbsolute(c.cacheFile)||c.cacheFile.includes("mock"))throw Error("monitor_profile_path");
   if(process.env.NODE_ENV==="production"&&(
    configFile!=="/data/forja-monitor-tailscale-v1/profile.json"||
    c.origin!=="https://forja-01.taila6d74.ts.net:8443"||
    c.connectAddress!=="100.91.192.102"||
    c.cacheFile!=="/data/portal-cache/forja-monitor-live-v1.json"
   ))throw Error("monitor_profile_path");
   const transport=createTailscaleMonitorHttpClient({origin:c.origin,connectAddress:c.connectAddress});
   return createPortalMonitor({file:c.cacheFile,mode:"live",transport,getPortfolio,scheduled:true});
  }
  if(c.authMode!==undefined&&c.authMode!=="bearer")throw Error("monitor_auth_mode");
  if(typeof c.origin!=="string"||typeof c.caFile!=="string"||typeof c.leaseFile!=="string")throw Error("monitor_profile_invalid");
  if(process.env.NODE_ENV==="production"&&(configFile!=="/data/forja-monitor/profile.json"||c.caFile!=="/data/forja-monitor/ca.pem"||c.leaseFile!=="/data/forja-monitor/lease.json"||c.cacheFile!=="/data/portal-cache/forja-monitor-live-v1.json"))throw Error("monitor_profile_path");
  const base=new URL(c.origin);
  if(!base.hostname.endsWith(".ts.net")&&!/^100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.\d{1,3}\.\d{1,3}$/.test(base.hostname))throw Error("monitor_private_origin_required");
  const ca=await readPrivate(c.caFile,65536);
  if(!path.isAbsolute(c.leaseFile)||c.cacheFile.includes("mock"))throw Error("monitor_profile_path");
  const provider=privateLeaseProvider(c.leaseFile);
  const transport=createCredentialHttpClient({contract,origin:c.origin,ca,routes,getLease:async()=>{const d=await lstat(path.dirname(c.leaseFile));if(!d.isDirectory()||d.isSymbolicLink()||d.uid!==process.getuid()||(d.mode&0o077))throw Error("monitor_lease_directory");return provider();},timeout:4000});
  return createPortalMonitor({file:c.cacheFile,mode:"live",transport,getPortfolio,scheduled:true});
 }catch{
  // Do not break the Portal, expose config values, or show fictitious live records.
  return async()=>({status:503,body:{error:"source_unavailable",message:"Monitor real indisponível.",retry_after_seconds:30}});
 }
}
