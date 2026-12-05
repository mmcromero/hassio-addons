import {createInterface} from "node:readline";
import {lstat,readFile} from "node:fs/promises";
const endpoint=process.env.CENTRAL_MCP_INTERNAL_URL||"http://127.0.0.1:18100/dispatch";
const tokenFile=process.env.CENTRAL_MCP_INTERNAL_TOKEN_FILE||"/tmp/central-mcp/internal-token";
const emit=value=>process.stdout.write(JSON.stringify(value)+"\n");
const failure=(id,code,message)=>({jsonrpc:"2.0",id,error:{code,message}});
async function loadToken(){
 const info=await lstat(tokenFile);
 if(!info.isFile()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)!==0||info.size!==43)throw new Error("INTERNAL_TOKEN_FILE_INVALID");
 const value=(await readFile(tokenFile,"utf8")).trim();
 if(!/^[A-Za-z0-9_-]{43}$/.test(value))throw new Error("INTERNAL_TOKEN_INVALID");
 return value;
}
const target=new URL(endpoint);
if(target.protocol!=="http:"||target.hostname!=="127.0.0.1"||!/^\d{1,5}$/.test(target.port)||Number(target.port)<1||Number(target.port)>65535||target.pathname!=="/dispatch"||target.search||target.hash){process.stderr.write("CENTRAL_MCP_INTERNAL_ENDPOINT_INVALID\n");process.exit(1);}
let token;try{token=await loadToken();}catch{process.stderr.write("CENTRAL_MCP_INTERNAL_TOKEN_UNAVAILABLE\n");process.exit(1);}
const input=createInterface({input:process.stdin,crlfDelay:Infinity});
for await(const line of input){
 if(!line)continue;
 if(Buffer.byteLength(line)>65536){emit(failure(null,-32600,"Invalid request"));continue;}
 let message;try{message=JSON.parse(line);}catch{emit(failure(null,-32700,"Parse error"));continue;}
 const hasId=message&&typeof message==="object"&&!Array.isArray(message)&&Object.hasOwn(message,"id");
 try{
  const response=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/json","X-Central-MCP-Internal-Token":token},body:line,signal:AbortSignal.timeout(30000)});
  if(response.status===202)continue;
  if(!response.ok)throw new Error("INTERNAL_DISPATCH_FAILED");
  emit(await response.json());
 }catch{if(hasId)emit(failure(message.id,-32603,"Internal dispatch unavailable"));}
}
