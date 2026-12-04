import {request as httpsRequest} from "node:https";
import {isIP} from "node:net";

const HOST="forja-01.taila6d74.ts.net";
const ORIGIN="https://"+HOST+":8443";
const check=ok=>{if(!ok)throw Error("MONITOR_PROFILE_INVALID");};

export const MONITOR_ROUTES=Object.freeze([
 {path:/^\/v1\/health$/},
 {path:/^\/v1\/workflows$/,query:["cursor","limit"]},
 {path:/^\/v1\/executions$/,query:["cursor","limit","source","project_id","repository","state"]},
 {path:/^\/v1\/executions\/forja-01:(executor|broker|admin):[a-f0-9]{32}$/},
 {path:/^\/v1\/executions\/forja-01:(executor|broker|admin):[a-f0-9]{32}\/events$/,query:["cursor","limit"]},
 {path:/^\/v1\/executions\/forja-01:(executor|broker|admin):[a-f0-9]{32}\/logs$/,query:["cursor","limit"],limit:16384}
]);

function validTailscaleIPv4(value){
 if(typeof value!=="string"||isIP(value)!==4)return false;
 const p=value.split(".").map(Number);
 return p.length===4&&p[0]===100&&p[1]>=64&&p[1]<=127&&p.every(n=>Number.isInteger(n)&&n>=0&&n<=255);
}

function pinnedLookup(address){
 return (hostname,options,callback)=>{
  if(typeof options==="function"){callback=options;options={};}
  if(hostname!==HOST)return callback(Error("MONITOR_DESTINATION_REJECTED"));
  if(options?.all)return callback(null,[{address,family:4}]);
  callback(null,address,4);
 };
}

// No Bearer, CA file, proxy, or DNS dependency. Tailscale Serve injects the
// capability header on the Forja host; TLS still validates the public ts.net cert.
export function createTailscaleMonitorHttpClient({
 origin=ORIGIN,connectAddress,timeout=4000,maxBytes=262144,requestImpl=httpsRequest
}={}){
 const base=new URL(origin);
 check(base.protocol==="https:"&&base.hostname===HOST&&base.port==="8443"&&
  base.origin===origin&&base.pathname==="/"&&!base.username&&!base.password&&!base.search&&!base.hash);
 check(validTailscaleIPv4(connectAddress));
 check(Number.isSafeInteger(timeout)&&timeout>0&&timeout<=30000);
 check(Number.isSafeInteger(maxBytes)&&maxBytes>=1024&&maxBytes<=1048576);
 check(typeof requestImpl==="function");

 const policies=MONITOR_ROUTES.map(r=>({
  path:new RegExp(r.path.source,r.path.flags),
  query:new Set(r.query??[]),
  limit:r.limit??maxBytes
 }));
 check(policies.every(r=>r.path.source.startsWith("^")&&r.path.source.endsWith("$")&&
  !r.path.global&&!r.path.sticky&&Number.isSafeInteger(r.limit)&&r.limit>0&&r.limit<=maxBytes));
 const lookup=pinnedLookup(connectAddress);

 return async(route,query=new URLSearchParams(),{signal}={})=>{
  check(typeof route==="string"&&route.startsWith("/")&&!/[?#%\\]/.test(route)&&
   !route.includes("//")&&!route.split("/").some(x=>x==="."||x===".."));
  const policy=policies.find(r=>r.path.test(route));
  check(policy&&query instanceof URLSearchParams);
  const keys=[...query.keys()];
  check(keys.length===new Set(keys).size&&keys.every(k=>policy.query.has(k))&&query.toString().length<=4096);
  const url=new URL(route,base);
  check(url.origin===origin&&url.pathname===route);
  url.search=query.toString();

  return await new Promise((resolve,reject)=>{
   let settled=false;
   const fail=()=>{
    if(settled)return;
    settled=true;
    reject(Error("MONITOR_HTTPS_FAILED"));
   };
   try{
    const req=requestImpl(url,{
     method:"GET",
     agent:false,
     rejectUnauthorized:true,
     servername:HOST,
     lookup,
     signal:signal??AbortSignal.timeout(timeout),
     headers:{Accept:"application/json"}
    },res=>{
     const status=res.statusCode;
     if(!Number.isSafeInteger(status)||status<100||status>599||(status>=300&&status<400)){
      res.destroy?.();fail();return;
     }
     const declared=res.headers?.["content-length"];
     if(declared!==undefined&&(!/^\d+$/.test(String(declared))||Number(declared)>policy.limit)){
      res.destroy?.();fail();return;
     }
     const chunks=[];let bytes=0;
     res.on("data",chunk=>{
      if(settled)return;
      const part=Buffer.from(chunk);bytes+=part.length;
      if(bytes>policy.limit){res.destroy?.();fail();return;}
      chunks.push(part);
     });
     res.on("error",fail);
     res.on("aborted",fail);
     res.on("end",()=>{
      if(settled)return;
      try{
       check(/^application\/json(?:;|$)/i.test(res.headers?.["content-type"]??""));
       const body=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(Buffer.concat(chunks)));
       settled=true;resolve({status,body});
      }catch{fail();}
     });
    });
    req.on("error",fail);
    req.end();
   }catch{fail();}
  });
 };
}
