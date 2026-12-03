// Explicit bounded synthetic QA. Uses the installed Kanban domain, never copies its GitHub credentials.
// G6: only pre-existing private fixture #21, no host ports or production grant store.
import https from "node:https";
import {X509Certificate,createHash,createPrivateKey,createPublicKey} from "node:crypto";
import {execFileSync} from "node:child_process";
import {lstat,mkdir,mkdtemp,rename,rm,readFile} from "node:fs/promises";
import path from "node:path";
import {readPrivate} from "./credential-admin.mjs";
import {createKanbanMcpHandler,parseKanbanGrants} from "./kanban-mcp.mjs";
import {createCredentialProof} from "./credential-proof.mjs";
import {createAgentJournal} from "./kanban-agent.mjs";
const root="/data/credential-live-qa",host="45c28620-portal-governanca",baoHost="45c28620-direct-live-qa";
const expectedBoard="PVT_kwHOAINYaM4BuQbZ",repo="mmcromero/poc-kanban-mcp-001",repoId="R_kgDOWD-y9Q",project="poc-kanban-mcp-001";
const ops=["discover","get_board","get_card","verify","ensure_board","add_issue","edit_draft","move","reorder","configure_columns"];
const need=v=>{if(!v)throw Error("LIVE_QA_CONFIGURATION")};
const digest=v=>createHash("sha256").update(v).digest("hex");
const pem=async name=>readPrivate(path.join(root,name),65536);
const openssl=args=>execFileSync("openssl",args,{stdio:"ignore",timeout:30000});
function cert(value,pin,kind,name){
 need(typeof value==="string"&&value.length<=8192&&/^[A-Za-z0-9+/=]+$/.test(value)&&/^[a-f0-9]{64}$/.test(pin));
 const x=new X509Certificate(Buffer.from(value,"base64"));need(digest(x.raw)===pin&&Date.parse(x.validFrom)<=Date.now()&&Date.parse(x.validTo)>Date.now()+900000);
 need(x.keyUsage?.includes(kind==="server"?"1.3.6.1.5.5.7.3.1":"1.3.6.1.5.5.7.3.2"));
 if(name)need(x.checkHost(name,{subject:"never",wildcards:false})===name);
 return x.toString();
}
async function identity(kind){
 const file=kind+".pem",keyFile=kind+"-key.pem";
 const existing=await lstat(path.join(root,file)).catch(e=>e.code==="ENOENT"?null:Promise.reject(e));
 const existingKey=await lstat(path.join(root,keyFile)).catch(e=>e.code==="ENOENT"?null:Promise.reject(e));
 if(!existing&&!existingKey){
  const stage=await mkdtemp(path.join(root,".id-"));
  try{
   openssl(["req","-x509","-newkey","rsa:2048","-nodes","-sha256","-days","2","-subj","/CN="+host,"-addext","subjectAltName=DNS:"+host,"-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage="+kind+"Auth","-out",path.join(stage,file),"-keyout",path.join(stage,keyFile)]);
   // process umask is set in runLiveDirectQa; no overwrite of an existing key.
   await rename(path.join(stage,keyFile),path.join(root,keyFile));await rename(path.join(stage,file),path.join(root,file));
  }finally{await rm(stage,{recursive:true,force:true})}
 }
 const c=await pem(file),k=await pem(keyFile),x=new X509Certificate(c);
 need(x.publicKey.export({type:"spki",format:"der"}).equals(createPublicKey(createPrivateKey(k)).export({type:"spki",format:"der"})));
 const pin=digest(x.raw),publicValue=x.raw.toString("base64");cert(publicValue,pin,kind,host);
 console.log("LIVE_QA_PORTAL_PUBLIC kind="+kind+" sha256="+pin+" cert_der_base64="+publicValue);
 return {cert:c,key:k,pin};
}
export async function runLiveDirectQa(env,projectKanban,readJson,sendJson){
 const raw=env.PORTAL_LIVE_DIRECT_QA||"";if(!raw)return;
 need(raw.length<=32768);
 const opt=JSON.parse(raw);
 need(!["PORTAL_CREDENTIAL_ADMIN_ENABLED","PORTAL_KANBAN_MCP_MANAGED_GRANTS","PORTAL_KANBAN_MCP_TLS_ENABLED","PORTAL_KANBAN_MCP_ENABLED","PORTAL_KANBAN_MCP_ALLOW_N8N","PORTAL_KANBAN_DIRECT_ENABLED"].some(k=>env[k]==="true"));
 need(opt.stage==="prepare"||opt.stage==="run");
 const priorUmask=process.umask(0o077);
 let server,client;
 try{
  await mkdir(root,{mode:0o700}).catch(e=>{if(e.code!=="EEXIST")throw e});
  const s=await lstat(root);need(s.isDirectory()&&s.uid===process.getuid()&&!(s.mode&0o077));
  server=await identity("server");client=await identity("client");need(server.pin!==client.pin);
 }finally{process.umask(priorUmask)}
 if(opt.stage==="prepare"){console.log("LIVE_QA_PORTAL=PREPARED");return}
 const bao=cert(opt.bao_cert,opt.bao_sha,"server",baoHost),proofCa=cert(opt.proof_cert,opt.proof_sha,"client"),consumerCa=cert(opt.consumer_cert,opt.consumer_sha,"client");
 need(new Set([server.pin,client.pin,opt.bao_sha,opt.proof_sha,opt.consumer_sha]).size===5);
 const loadGrants=()=>new Promise((resolve,reject)=>{
  const req=https.request("https://"+baoHost+":18447/v1/credential-grants",{method:"POST",ca:bao,cert:client.cert,key:client.key,minVersion:"TLSv1.2",agent:false,headers:{"Content-Type":"application/json","Content-Length":2}},res=>{
   const chunks=[];let size=0;res.on("data",c=>{size+=c.length;if(size>65536)res.destroy(Error("SIZE"));else chunks.push(c)});res.on("error",reject);
   res.on("end",()=>{try{need(res.statusCode===200);const grants=parseKanbanGrants(Buffer.concat(chunks).toString("utf8"));
    need(grants.length<=2&&grants.every(g=>g.actor==="homologacao-17"&&g.projectId===project&&g.repository===repo&&g.repositoryId===repoId&&g.operations.length===ops.length&&g.operations.every(o=>ops.includes(o))&&g.expiresAt<=Date.now()+900000));resolve(grants)
   }catch(e){reject(e)}});
  });req.setTimeout(10000,()=>req.destroy(Error("TIMEOUT")));req.on("error",reject);req.end("{}");
 });
 const proof=createCredentialProof(),actual=projectKanban.agentDomain(createAgentJournal(path.join(root,"journal")));
 const domain={async dispatch(scope,op,args){
  need(scope.projectId===project&&scope.repository===repo&&scope.repositoryId===repoId&&ops.includes(op));
  const value=await actual.dispatch({...scope,expectedBoardId:expectedBoard},op,args);
  if(value.status==="confirmed"){
   if(op==="discover")need(value.boardId===expectedBoard);
   if(op==="get_board")need(value.board?.id===expectedBoard);
  }
  return value;
 }};
 const handler=createKanbanMcpHandler({domain,loadGrants,readJson,sendJson:(res,status,value,headers)=>{proof.observe(res.req,status);sendJson(res,status,value,headers)}});
 const listener=https.createServer({cert:server.cert,key:server.key,ca:[proofCa,consumerCa],minVersion:"TLSv1.2",requestCert:true,rejectUnauthorized:true},async(req,res)=>{
  try{
   const peer=req.socket.getPeerCertificate()?.raw;
   if(!peer||!req.socket.authorized||req.method!=="POST"||req.headers.origin!==undefined||req.headers["x-ingress-path"]!==undefined)return sendJson(res,403,{error:"FORBIDDEN"});
   const pin=digest(peer);
   if(req.url==="/v1/credential-proof"&&pin===opt.proof_sha){const result=await proof.verify(await readJson(req,4096),loadGrants);return sendJson(res,result?200:409,result??{error:"NOT_OBSERVED"})}
   if(req.url==="/internal/kanban-mcp"&&pin===opt.consumer_sha)return await handler(req,res);
   return sendJson(res,403,{error:"FORBIDDEN"});
  }catch{return sendJson(res,503,{error:"LIVE_QA_UNAVAILABLE"})}
 });
 listener.requestTimeout=25000;listener.headersTimeout=10000;
 listener.on("error",()=>console.warn("LIVE_QA_PORTAL=LISTENER_FAILED"));
 listener.listen(8444,"0.0.0.0",()=>console.log("LIVE_QA_PORTAL=READY scope=fixture_21_g6"));
 const timeout=setTimeout(()=>{listener.close();listener.closeAllConnections();console.log("LIVE_QA_PORTAL=EXPIRED")},900000);timeout.unref();
}
