// Standalone reusable consumer. Do NOT import into the Portal destination process.
// All identities are pinned. No bearer is sent to administrators or agent callers.
import https from "node:https";
import {createHash} from "node:crypto";
import {createDirectConsumer} from "./direct-consumer.mjs";

const fp=raw=>createHash("sha256").update(raw).digest("hex");
const hash=/^[a-f0-9]{64}$/;
async function body(req){
 const chunks=[];let size=0;
 if(req.headers.origin!==undefined||req.headers["transfer-encoding"]!==undefined)throw Error("REQUEST");
 for await(const c of req){size+=c.length;if(size>32768)throw Error("SIZE");chunks.push(c);}
 return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}
function send(res,status,value){
 const payload=JSON.stringify(value);res.writeHead(status,{"Content-Type":"application/json","Content-Length":Buffer.byteLength(payload),"Cache-Control":"no-store"});res.end(payload);
}
export function createDirectConsumerService({tls,deliveryFingerprint,agentFingerprint,destination,destinationTLS}){
 if(!hash.test(deliveryFingerprint)||!hash.test(agentFingerprint)||deliveryFingerprint===agentFingerprint)throw Error("IDENTITIES");
 const url=new URL(destination);
 if(url.protocol!=="https:"||url.username||url.password||url.search||url.hash||url.pathname!=="/internal/kanban-mcp")throw Error("DESTINATION");
 const call=(bearer,message,sid)=>new Promise((resolve,reject)=>{
  const data=JSON.stringify(message);
  if(Buffer.byteLength(data)>32768)return reject(Error("SIZE"));
  const req=https.request(url,{...destinationTLS,method:"POST",minVersion:"TLSv1.2",agent:false,
    headers:{Authorization:"Bearer "+bearer,"Content-Type":"application/json","Content-Length":Buffer.byteLength(data),...(sid?{"Mcp-Session-Id":sid,"Mcp-Protocol-Version":"2025-11-25"}:{})}},res=>{
    const parts=[];let size=0;res.on("data",chunk=>{size+=chunk.length;if(size>65536)res.destroy(Error("SIZE"));else parts.push(chunk);});res.on("error",reject);
    res.on("end",()=>{try{resolve({status:res.statusCode,session_id:res.headers["mcp-session-id"]??null,body:size?JSON.parse(Buffer.concat(parts).toString("utf8")):{}});}catch{reject(Error("RESPONSE"));}});
   });
  req.setTimeout(45000,()=>req.destroy(Error("TIMEOUT")));req.on("error",reject);req.end(data);
 });
 const probe=async(bearer,mode)=>{
  const first=await call(bearer,{jsonrpc:"2.0",id:1,method:"initialize",params:{protocolVersion:"2025-11-25"}});
  if(mode==="denied")return first.status===401;
  if(first.status!==200||!first.session_id)return false;
  const ready=await call(bearer,{jsonrpc:"2.0",method:"notifications/initialized"},first.session_id);
  if(ready.status!==202)return false;
  const used=await call(bearer,{jsonrpc:"2.0",id:2,method:"tools/call",params:{name:"kanban_discover",arguments:{}}},first.session_id);
  if(used.status!==200||used.body.result?.isError!==false)return false;
  const result=JSON.parse(used.body.result.content[0].text);
  return ["confirmed","already_present"].includes(result.status);
 };
 const consumer=createDirectConsumer({probe,invoke:call});
 return https.createServer({...tls,minVersion:"TLSv1.2",requestCert:true,rejectUnauthorized:true},async(req,res)=>{
  try{
   const raw=req.socket.getPeerCertificate().raw;
   if(req.method!=="POST"||!req.socket.authorized||!raw)return send(res,403,{error:"FORBIDDEN"});
   const identity=fp(raw);
   if(req.url==="/v1/direct-consumer"&&identity===deliveryFingerprint)return send(res,200,await consumer(await body(req)));
   if(req.url==="/v1/direct-agent/current"&&identity===agentFingerprint){
    const v=await body(req);if(!v||Array.isArray(v)||typeof v!=="object"||Object.keys(v).length)throw Error("REQUEST");
    return send(res,200,consumer.current());
   }
   if(req.url==="/v1/direct-agent"&&identity===agentFingerprint){
    const v=await body(req);
    if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="lease_id,message,session_id"||
      !v.message||v.message.jsonrpc!=="2.0"||typeof v.message.method!=="string"||
      !(v.session_id===null||typeof v.session_id==="string"&&hash.test(v.session_id)))throw Error("REQUEST");
    return send(res,200,await consumer.invoke(v.lease_id,v.message,v.session_id));
   }
   return send(res,403,{error:"FORBIDDEN"});
  }catch{return send(res,409,{error:"DIRECT_RECONCILE"});}
 });
}
