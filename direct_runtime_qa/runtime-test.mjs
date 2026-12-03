import https from "node:https";
import {readFileSync} from "node:fs";
import {createHash,X509Certificate} from "node:crypto";
import {createDirectConsumerService} from "./direct-consumer-service.mjs";
import {createKanbanMcpHandler,parseKanbanGrants} from "./kanban-mcp.mjs";
import {createCredentialProof} from "./credential-proof.mjs";
const [role,root]=process.argv.slice(2);
const crt=n=>readFileSync(root+"/"+n+".pem"),key=n=>readFileSync(root+"/"+n+"-key.pem");
const fp=n=>createHash("sha256").update(new X509Certificate(crt(n)).raw).digest("hex");
const peer=req=>createHash("sha256").update(req.socket.getPeerCertificate().raw).digest("hex");
function send(res,status,value,extra={}){const data=JSON.stringify(value);res.writeHead(status,{"Content-Type":"application/json","Content-Length":Buffer.byteLength(data),...extra});res.end(data)}
async function readJson(req,max){let size=0,parts=[];for await(const p of req){size+=p.length;if(size>max)throw Error("SIZE");parts.push(p)}return JSON.parse(Buffer.concat(parts))}
if(role==="consumer"){
 createDirectConsumerService({tls:{cert:crt("consumer"),key:key("consumer"),ca:[crt("delivery"),crt("agent"),crt("wrong")]},deliveryFingerprint:fp("delivery"),agentFingerprint:fp("agent"),destination:"https://127.0.0.1:18444/internal/kanban-mcp",destinationTLS:{ca:crt("portal"),cert:crt("consumer"),key:key("consumer")}}).listen(18446,"127.0.0.1");
}else{
 const loadGrants=()=>new Promise((resolve,reject)=>{
  const req=https.request("https://127.0.0.1:18447/v1/credential-grants",{method:"POST",ca:crt("admin"),cert:crt("manager"),key:key("manager"),headers:{"Content-Type":"application/json","Content-Length":2}},res=>{
   let data="";res.on("data",v=>data+=v);res.on("end",()=>{try{if(res.statusCode!==200)throw Error("GRANTS");resolve(parseKanbanGrants(data))}catch(e){reject(e)}});
  });req.setTimeout(5000,()=>req.destroy(Error("TIMEOUT")));req.on("error",reject);req.end("{}");
 });
 const proof=createCredentialProof();
 const handler=createKanbanMcpHandler({loadGrants,readJson,sendJson:(res,status,value,extra)=>{proof.observe(res.req,status);send(res,status,value,extra)},domain:{async dispatch(scope,op){
  if(scope.actor!=="homologacao-17"||scope.repositoryId!=="R_kgDOWD-y9Q"||scope.projectId!=="poc-kanban-mcp-001"||op!=="discover")throw Error("SCOPE");
  return {status:"confirmed",fixture:21,boardId:"PVT_kwHOAINYaM4BuQbZ",simulatedDomain:true};
 }}});
 https.createServer({cert:crt("portal"),key:key("portal"),ca:[crt("consumer"),crt("proof"),crt("wrong")],requestCert:true,rejectUnauthorized:true},async(req,res)=>{
  try{
   if(req.url==="/v1/credential-proof"&&peer(req)===fp("proof")){const result=await proof.verify(await readJson(req,4096),loadGrants);return send(res,result?200:409,result??{error:"NOT_OBSERVED"})}
   if(req.url==="/internal/kanban-mcp"&&peer(req)===fp("consumer"))return handler(req,res);
   send(res,403,{error:"FORBIDDEN"});
  }catch{send(res,503,{error:"UNAVAILABLE"})}
 }).listen(18444,"127.0.0.1");
}
