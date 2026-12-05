import http from "node:http";
import {timingSafeEqual} from "node:crypto";
const equal=(a,b)=>typeof a==="string"&&typeof b==="string"&&a.length===b.length&&timingSafeEqual(Buffer.from(a),Buffer.from(b));
const loopback=peer=>peer==="127.0.0.1"||peer==="::1"||peer==="::ffff:127.0.0.1";
function send(res,status,value){const body=value===null?"":JSON.stringify(value);res.writeHead(status,{"Cache-Control":"no-store","Content-Type":"application/json; charset=utf-8","Content-Length":Buffer.byteLength(body)});res.end(body);}
async function readMessage(req){
 if(req.headers["content-type"]?.split(";")[0]!=="application/json")throw Object.assign(new Error("INVALID_CONTENT_TYPE"),{status:415});
 const declared=req.headers["content-length"];
 if(declared!==undefined&&(!/^\d+$/.test(declared)||Number(declared)>65536))throw Object.assign(new Error("REQUEST_TOO_LARGE"),{status:413});
 const chunks=[];let size=0;for await(const chunk of req){size+=chunk.length;if(size>65536)throw Object.assign(new Error("REQUEST_TOO_LARGE"),{status:413});chunks.push(chunk);}
 try{return JSON.parse(Buffer.concat(chunks).toString("utf8"));}catch{throw Object.assign(new Error("INVALID_JSON"),{status:400});}
}
export function createMetadataInternalServer({dispatch,token}={}){
 if(typeof dispatch!=="function"||! /^[A-Za-z0-9_-]{43}$/.test(token||""))throw new Error("MCP_INTERNAL_CONFIGURATION_INVALID");
 return http.createServer(async(req,res)=>{
  if(req.method!=="POST"||req.url!=="/dispatch"||!loopback(req.socket.remoteAddress)||!equal(req.headers["x-central-mcp-internal-token"],token))return send(res,404,{error:"not_found"});
  let message;
  try{
   message=await readMessage(req);
   if(!message||Array.isArray(message)||message.jsonrpc!=="2.0"||typeof message.method!=="string")return send(res,400,{jsonrpc:"2.0",id:message?.id??null,error:{code:-32600,message:"Invalid request"}});
   const reply=await dispatch(message);
   if(reply===undefined){res.writeHead(202,{"Cache-Control":"no-store"});return res.end();}
   return send(res,200,reply);
  }catch(error){
   const id=message&&typeof message==="object"&&!Array.isArray(message)&&Object.hasOwn(message,"id")?message.id:null;
   if(error?.status===413||error?.status===415)return send(res,error.status,{jsonrpc:"2.0",id,error:{code:error.status===413?-32000:-32001,message:"Request rejected"}});
   return send(res,503,{jsonrpc:"2.0",id,error:{code:-32603,message:"Internal dispatch unavailable"}});
  }
 });
}
