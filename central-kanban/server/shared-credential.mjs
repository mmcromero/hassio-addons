/** Server-only client. Local app identity is not a provider credential. */
import {request} from "node:https";
import {checkServerIdentity} from "node:tls";

const ID=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const PIN=/^[a-f0-9]{64}$/;
const MAX=16*1024;
const valid=(v,re)=>typeof v==="string"&&re.test(v);
const fail=()=>Error("SHARED_CREDENTIAL_UNAVAILABLE");

export function createSharedCredentialReader({origin, app, ca, cert, key, serverFingerprint, timeoutMs=5000}){
 const remote=new URL(origin);
 if(remote.protocol!=="https:"||remote.username||remote.password||remote.pathname!=="/"||remote.search||remote.hash||
    !valid(app,ID)||!valid(serverFingerprint,PIN)||!(ca&&cert&&key)||
    !Number.isInteger(timeoutMs)||timeoutMs<100||timeoutMs>20000)throw Error("SHARED_CLIENT_CONFIG");
 const endpoint=new URL("/v1/external-credential",remote);
 function read(name){
  if(!valid(name,ID))throw Error("SHARED_CREDENTIAL_NAME");
  const payload=JSON.stringify({shared_credential:name,app});
  return new Promise((resolve,reject)=>{
   const req=request(endpoint,{method:"POST",ca,cert,key,agent:false,rejectUnauthorized:true,minVersion:"TLSv1.2",
     checkServerIdentity(host,peer){
      return checkServerIdentity(host,peer)||(peer.fingerprint256?.replaceAll(":","").toLowerCase()!==serverFingerprint?fail():undefined);
     },headers:{"Content-Type":"application/json","Content-Length":Buffer.byteLength(payload)}},res=>{
     if(res.statusCode!==200){res.destroy();reject(fail());return;}
     let size=0;const chunks=[];
     res.on("data",chunk=>{size+=chunk.length;if(size>MAX){res.destroy(fail());return;}chunks.push(chunk);});
     res.on("aborted",()=>reject(fail()));
     res.on("error",()=>reject(fail()));
     res.on("end",()=>{
      try{
       const data=JSON.parse(Buffer.concat(chunks).toString("utf8"));
       if(!data||Object.keys(data).sort().join(",")!=="name,value,version"||data.name!==name||!Number.isSafeInteger(data.version)||data.version<=0||
          typeof data.value!=="string"||Buffer.byteLength(data.value)<1||Buffer.byteLength(data.value)>8192)throw fail();
       resolve({value:data.value,version:data.version});
      }catch{reject(fail());}
     });
   });
   const timeout=setTimeout(()=>req.destroy(fail()),timeoutMs);
   req.on("close",()=>clearTimeout(timeout));
   req.on("error",()=>reject(fail()));
   req.end(payload);
  });
 }
 return {read};
}
