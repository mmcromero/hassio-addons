// Standard local MCP stdio bridge to the pinned mTLS consumer.
// Never returns a bearer, never retries an ambiguous tool call.
import https from "node:https";
import {open,lstat} from "node:fs/promises";
import {constants} from "node:fs";
import {createInterface} from "node:readline";
import path from "node:path";
import {pathToFileURL} from "node:url";
const protocol="2025-11-25",hex=/^[a-f0-9]{64}$/,lease=/^[a-f0-9]{32}$/;
const need=v=>{if(!v)throw Error("DIRECT_AGENT_RECONCILE")};
const error=(id,code,message)=>({jsonrpc:"2.0",id,error:{code,message}});
export function createBridge(request,now=Date.now,{strictNotifications=false,beforeCall=()=>{}}={}){
 let active=null,initialized=false,ready=false;
 async function choose(){
  const v=await request("/v1/direct-agent/current",{});
  need(typeof v?.lease_id==="string"&&lease.test(v.lease_id)&&Number.isSafeInteger(v.expires_at)&&v.expires_at>now());
  if(active?.lease===v.lease_id)return active;
  const r=await request("/v1/direct-agent",{lease_id:v.lease_id,session_id:null,message:{jsonrpc:"2.0",id:0,method:"initialize",params:{protocolVersion:protocol}}});
  need(r.status===200&&typeof r.session_id==="string"&&hex.test(r.session_id)&&r.body?.result?.protocolVersion===protocol);
  const candidate={lease:v.lease_id,sid:r.session_id,init:r.body.result};
  if(ready){
   const note=await request("/v1/direct-agent",{lease_id:candidate.lease,session_id:candidate.sid,message:{jsonrpc:"2.0",method:"notifications/initialized"}});
   need(note.status===202);
  }
  active=candidate;return active;
 }
 return async function dispatch(message){
  const hasId=message&&Object.hasOwn(message,"id"),id=hasId&&(Number.isSafeInteger(message.id)||typeof message.id==="string"&&message.id.length<=200)?message.id:null;
  if(!message||Array.isArray(message)||message.jsonrpc!=="2.0"||typeof message.method!=="string"||hasId&&id===null)return error(id,-32600,"Invalid request");
  try{
   if(message.method==="initialize"&&hasId){
    need(!initialized&&message.params?.protocolVersion===protocol);
    const s=await choose();initialized=true;return {jsonrpc:"2.0",id,result:s.init};
   }
   if(message.method==="notifications/initialized"&&!hasId){
    need(initialized&&!ready);const s=await choose();
    const reply=await request("/v1/direct-agent",{lease_id:s.lease,session_id:s.sid,message});need(reply.status===202);ready=true;return undefined;
   }
   if(!hasId)return undefined;
   if(!["ping","tools/list","tools/call"].includes(message.method))return error(id,-32601,"Method not found");
   need(ready);const s=await choose();
   beforeCall();
   const r=await request("/v1/direct-agent",{lease_id:s.lease,session_id:s.sid,message});
   need(r.status===200&&r.body?.jsonrpc==="2.0"&&r.body.id===id&&(Object.hasOwn(r.body,"result")||Object.hasOwn(r.body,"error")));
   return r.body;
  }catch{
   active=null;if(!hasId){if(strictNotifications)throw Error("DIRECT_NOTIFICATION_UNCONFIRMED");return undefined;}
   return error(id,-32001,"Direct channel unavailable; reconcile using the original operationId");
  }
 };
}
async function privateFile(root,name,max){
 const f=await open(path.join(root,name),constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{const s=await f.stat();need(s.isFile()&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size>0&&s.size<=max);return await f.readFile()}finally{await f.close()}
}
async function transport(root){
 const s=await lstat(root);need(s.isDirectory()&&s.uid===process.getuid()&&!(s.mode&0o077));
 const origin=new URL((await privateFile(root,"origin",512)).toString("utf8").trim());
 need(origin.protocol==="https:"&&origin.pathname==="/"&&!origin.username&&!origin.password&&!origin.search&&!origin.hash);
 const [ca,cert,key]=await Promise.all(["ca.pem","client.pem","client-key.pem"].map(n=>privateFile(root,n,65536)));
 return (route,value)=>new Promise((resolve,reject)=>{
  const body=JSON.stringify(value);if(Buffer.byteLength(body)>32768)return reject(Error("DIRECT_LIMIT"));
  const req=https.request(new URL(route,origin),{ca,cert,key,rejectUnauthorized:true,minVersion:"TLSv1.2",agent:false,method:"POST",headers:{"Content-Type":"application/json","Content-Length":Buffer.byteLength(body)}},res=>{
   if(res.statusCode!==200){res.resume();reject(Error("DIRECT_UNAVAILABLE"));return}
   const parts=[];let size=0;res.on("data",v=>{size+=v.length;if(size>131072)res.destroy(Error("DIRECT_LIMIT"));else parts.push(v)});res.on("error",reject);res.on("end",()=>{try{resolve(JSON.parse(Buffer.concat(parts).toString("utf8")))}catch{reject(Error("DIRECT_RESPONSE"))}});
  });
  req.setTimeout(60000,()=>req.destroy(Error("DIRECT_TIMEOUT")));req.on("error",reject);req.end(body);
 });
}
async function main(){
 need(process.argv.length===3&&typeof process.getuid==="function");
 const dispatch=createBridge(await transport(path.resolve(process.argv[2])));
 for await(const line of createInterface({input:process.stdin,crlfDelay:Infinity})){
  let result;
  if(Buffer.byteLength(line)>32768)result=error(null,-32600,"Request too large");
  else try{result=await dispatch(JSON.parse(line))}catch{result=error(null,-32700,"Invalid JSON")}
  if(result!==undefined)process.stdout.write(JSON.stringify(result)+"\n");
 }
}
if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href)main().catch(()=>{process.stderr.write("DIRECT_AGENT_CONFIGURATION_FAILED\n");process.exitCode=1});
