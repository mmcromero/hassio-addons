import fs from "node:fs";
import path from "node:path";
import https from "node:https";
import {spawn,execFile,execFileSync} from "node:child_process";
import {resolve4,resolve6} from "node:dns/promises";
import {promisify} from "node:util";
import {pathToFileURL} from "node:url";
import {X509Certificate,createPrivateKey,createPublicKey} from "node:crypto";
import {OwnerOAuth,createOwnerPanel,createPublicGateway} from "../server/chatgpt-kanban-gateway.mjs";
import {createCentralSharedTransport} from "../scripts/central-kanban-shared-transport.mjs";
const root="/data/kanban-gateway",host="45c28620-kanban-chatgpt-gateway",consumerHost="45c28620-direct-credential-consumer";
const need=v=>{if(!v)throw Error("GATEWAY_CONFIGURATION")};
process.umask(0o077);
const file=n=>path.join(root,n);
function privateFile(n,max=65536){const fd=fs.openSync(file(n),fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW|fs.constants.O_NONBLOCK);try{const s=fs.fstatSync(fd);need(s.isFile()&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size>0&&s.size<=max);return fs.readFileSync(fd)}finally{fs.closeSync(fd)}}
function identity(){
 const cert=file("agent.pem"),key=file("agent-key.pem");
 if(!fs.existsSync(cert)&&!fs.existsSync(key)){
  const d=fs.mkdtempSync(file(".id-"));try{execFileSync("openssl",["req","-x509","-newkey","rsa:3072","-nodes","-days","90","-subj","/CN="+host,"-addext","subjectAltName=DNS:"+host,"-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage=clientAuth","-out",path.join(d,"cert"),"-keyout",path.join(d,"key")],{stdio:"ignore",timeout:30000});fs.renameSync(path.join(d,"key"),key);fs.renameSync(path.join(d,"cert"),cert)}finally{fs.rmSync(d,{recursive:true,force:true})}
 }
 const c=privateFile("agent.pem"),k=privateFile("agent-key.pem"),x=new X509Certificate(c);
 need(x.publicKey.export({type:"spki",format:"der"}).equals(createPublicKey(createPrivateKey(k)).export({type:"spki",format:"der"}))&&x.keyUsage?.includes("1.3.6.1.5.5.7.3.2")&&Date.parse(x.validTo)>Date.now()+600000);
 need(Date.parse(x.validFrom)<=Date.now()&&x.checkHost(host,{subject:"never",wildcards:false})===host);
 console.log("KANBAN_GATEWAY_PUBLIC sha256="+x.fingerprint256.replaceAll(":","").toLowerCase()+" cert_der_base64="+x.raw.toString("base64"));return {cert:c,key:k}
}
function transport(opts,id){
 need(/^[a-f0-9]{64}$/.test(opts.consumer_sha256)&&typeof opts.consumer_cert==="string"&&opts.consumer_cert.length<=8192&&/^[A-Za-z0-9+/=]+$/.test(opts.consumer_cert));
 const x=new X509Certificate(Buffer.from(opts.consumer_cert,"base64"));
 need(x.fingerprint256.replaceAll(":","").toLowerCase()===opts.consumer_sha256&&x.checkHost(consumerHost,{subject:"never",wildcards:false})===consumerHost&&x.keyUsage?.includes("1.3.6.1.5.5.7.3.1")&&Date.parse(x.validTo)>Date.now()+600000&&Date.parse(x.validFrom)<=Date.now());
 return (route,value)=>new Promise((resolve,reject)=>{
  need(["/v1/direct-agent","/v1/direct-agent/current"].includes(route));const b=JSON.stringify(value);if(Buffer.byteLength(b)>32768)return reject(Error("LIMIT"));
  const r=https.request("https://"+consumerHost+":18446"+route,{...id,ca:x.toString(),minVersion:"TLSv1.2",rejectUnauthorized:true,agent:false,method:"POST",headers:{"Content-Type":"application/json","Content-Length":Buffer.byteLength(b)}},res=>{
   if(res.statusCode!==200){res.resume();return reject(Error("CONSUMER"))}
   let size=0;const chunks=[];res.on("data",v=>{size+=v.length;if(size>131072)res.destroy(Error("LIMIT"));else chunks.push(v)});res.on("error",reject);res.on("end",()=>{try{resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")))}catch{reject(Error("RESPONSE"))}})
  });r.setTimeout(60000,()=>r.destroy(Error("TIMEOUT")));r.on("error",reject);r.end(b)
 })
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const stateDir=file("tailscale"),socket=file("tailscaled.sock");
const loginPattern=/^https:\/\/login\.tailscale\.com\/a\/[A-Za-z0-9_-]{6,128}$/;
const nodeName="kanban-chatgpt-mcp";
const capabilityPorts="https://tailscale.com/cap/funnel-ports";
const exec=promisify(execFile);
let daemon,publicServer,owner,origin="",stopping=false,panel,loginURL="",login,stage="startup";
let tailState="Preparando a conexão privada.";
let publicReady=false;

const cli=async(args,timeout=12000)=>(await exec("tailscale",["--socket="+socket,...args],
 {encoding:"utf8",timeout,maxBuffer:262144})).stdout;

async function status(){
 try{return JSON.parse(await cli(["status","--json"]))}catch{return {}}
}

export function tailnetQualification(s){
 const states=["Running","NeedsLogin","NeedsMachineAuth","Stopped","Starting","NoState","InUseOtherUser"];
 const state=states.includes(s.BackendState)?s.BackendState:"Unknown";
 const dns=String(s.Self?.DNSName||"").replace(/\.$/,"").toLowerCase();
 const correctNode=s.Self?.HostName===nodeName&&/^[a-z0-9-]+(?:\.[a-z0-9-]+)+\.ts\.net$/.test(dns);
 const caps=s.Self?.CapMap??{};
 const has=cap=>Object.hasOwn(caps,cap)||s.Self?.Capabilities?.includes(cap)===true;
 const attributes=new Set([...Object.keys(caps),...(s.Self?.Capabilities??[])]);
 const port443=[...attributes].some(attribute=>{
  if(!attribute.startsWith(capabilityPorts+"?"))return false;
  const ports=new URL(attribute).searchParams.get("ports");
  return ports?.split(",").some(range=>{
   if(!/^\d+(?:-\d+)?$/.test(range))return false;
   const [low,high=low]=range.trim().split("-").map(Number);
   return low<=443&&443<=high;
  });
 });
 const eligible=state==="Running"&&correctNode&&s.CurrentTailnet?.MagicDNSEnabled===true&&
  has("https")&&has("funnel")&&port443;
 return {state,dns:correctNode?dns:"",eligible,authURL:loginPattern.test(s.AuthURL||"")?s.AuthURL:""};
}

async function removeFunnel(){
 const config=JSON.parse(await cli(["funnel","status","--json"]));
 if(Object.values(config.AllowFunnel||{}).some(value=>value===true))await cli(["funnel","reset"]);
}

function requestLogin(){
 const child=spawn("tailscale",["--socket="+socket,"up","--hostname="+nodeName,"--accept-routes=false",
  "--accept-dns=false","--ssh=false","--netfilter-mode=off","--timeout=0s"],
  {stdio:["ignore","pipe","pipe"]});
 login=child;
 // Drain output without logging login links. Use only the current LocalAPI URL.
 child.stdout.resume();child.stderr.resume();
 child.on("error",()=>{if(login===child)login=null;console.log("KANBAN_GATEWAY=LOGIN_PROCESS_ERROR")});
 child.on("exit",code=>{
  if(login===child)login=null;
  console.log("KANBAN_GATEWAY=LOGIN_PROCESS_EXIT code="+(Number.isInteger(code)?code:"signal"));
 });
}

async function confirmed(send){
 try{
  const lease=await send("/v1/direct-agent/current",{});
  return /^[a-f0-9]{32}$/.test(lease?.lease_id)&&Number.isSafeInteger(lease.expires_at)&&lease.expires_at>Date.now();
 }catch{return false}
}

async function run(){
 const opts=JSON.parse(privateFile("options.json",32768).toString("utf8")),id=identity();
 panel=createOwnerPanel(()=>publicReady?owner:undefined,()=>origin+"/mcp",
  {loginURL:()=>loginURL,tailState:()=>tailState});panel.listen(8099,"0.0.0.0");
 if(!opts.funnel_enabled&&!opts.prepare_tunnel){
  tailState="Preparação da conexão desativada.";
  console.log("KANBAN_GATEWAY=PREPARED_NO_PUBLIC_ROUTE");return;
 }
 need(!(opts.funnel_enabled&&opts.prepare_tunnel));
 let direct;
 if(opts.funnel_enabled&&opts.central_shared_backend){
  if(opts.central_catalog_server_cert){
   const raw=opts.central_catalog_server_cert;
   need(typeof raw==="string"&&raw.length<=8192&&/^[A-Za-z0-9+/]+={0,2}$/.test(raw));
   const server=new X509Certificate(Buffer.from(raw,"base64")),hostname="45c28620-central-kanban";
   need(!server.ca&&server.checkHost(hostname,{subject:"never",wildcards:false})===hostname&&
    server.keyUsage?.includes("1.3.6.1.5.5.7.3.1")&&Date.parse(server.validFrom)<=Date.now()&&Date.parse(server.validTo)>Date.now());
   direct={origin:"https://"+hostname+":8444",ca:server.toString(),
    pin:server.fingerprint256.replaceAll(":","").toLowerCase(),id};
  } else direct={origin:privateFile("direct-origin",512).toString("utf8").trim(),ca:privateFile("direct-ca.pem"),
    pin:privateFile("direct-server-fingerprint",128).toString("ascii").trim(),id};
 }
 const central=direct?createCentralSharedTransport(direct):null;
 const send=opts.funnel_enabled&&!central?transport(opts,id):null;
 if(!fs.existsSync(stateDir))fs.mkdirSync(stateDir,{mode:0o700});
 const st=fs.lstatSync(stateDir);
 need(st.isDirectory()&&st.uid===process.getuid()&&!(st.mode&0o077));
 stage="daemon";
 daemon=spawn("tailscaled",["--tun=userspace-networking","--socket="+socket,
  "--state="+path.join(stateDir,"tailscaled.state"),"--statedir="+stateDir],{stdio:"ignore"});
 daemon.on("error",()=>stop(1));
 daemon.on("exit",()=>{if(!stopping)stop(1)});
 stage="readiness";
 let last="",nextLogin=0,nextFunnel=0,routingNormalized=false,activeGrant=null;
 const transition=(key,message)=>{
  tailState=message;
  if(last!==key){console.log("KANBAN_GATEWAY="+key);last=key}
 };
 const deactivate=async()=>{
  publicReady=false;activeGrant=null;
  if(publicServer){
   publicServer.closeAllConnections();publicServer.close();publicServer=null;
  }
  if(routingNormalized)await removeFunnel();
 };
 while(!stopping){
  const state=await status();
  const q=tailnetQualification(state);
  loginURL=q.state==="NeedsLogin"?q.authURL:"";
  if(q.state!=="Unknown"&&!routingNormalized){
   await removeFunnel();
   routingNormalized=true;
  }
  const grant=central&&q.eligible&&q.state==="Running"?await central.current().catch(()=>null):null;
  if(central&&publicServer&&activeGrant!==grant?.lease_id)await deactivate();
  if(q.state!=="Running"){
   if(publicServer)await deactivate();
   if(["NeedsLogin","Stopped","NoState"].includes(q.state)&&!login&&!loginURL&&Date.now()>=nextLogin){
    nextLogin=Date.now()+60000;requestLogin();
   }
   const messages={
    NeedsMachineAuth:"O nó dedicado aguarda aprovação na administração do Tailscale.",
    NeedsLogin:loginURL?"Autorize a solicitação vigente do nó dedicado.":"Aguardando URL de autorização do nó dedicado.",
    InUseOtherUser:"O estado dedicado pertence a outra conta Tailscale.",
   };
   transition("TAILNET_STATE "+q.state,messages[q.state]||"Aguardando o nó dedicado Tailscale.");
  }else if(!send&&!central){
   transition("TAILNET_READY_PRIVATE",q.dns?"Nó dedicado conectado. Entrada pública desativada.":
    "O Tailscale está conectado. A identidade DNS do nó dedicado está pendente.");
  }else if(!q.eligible||!(central?grant:await confirmed(send))){
   if(publicServer)await deactivate();
   transition(q.eligible?"WAITING_CONFIRMED_LEASE":"TAILNET_PREREQUISITES_MISSING",
    q.eligible?(central?"Aguardando vínculo autorizado na Central Kanban.":"O nó está conectado. Aguardando lease confirmado pelo consumidor."):
     "Confira identidade do nó, MagicDNS, HTTPS e permissão de Funnel na porta 443.");
  }else if(!publicServer&&Date.now()>=nextFunnel){
   nextFunnel=Date.now()+60000;
   try{
    origin="https://"+q.dns;
    activeGrant=grant?.lease_id??null;
    owner=new OwnerOAuth(origin,file(central?"oauth-shared-"+activeGrant+".json":"oauth-state.json"));
    publicServer=createPublicGateway(owner,central?central.bind(activeGrant):send,{centralShared:Boolean(central)});
    await new Promise((resolve,reject)=>{
     publicServer.once("error",reject);publicServer.listen(8765,"127.0.0.1",resolve);
    });
    await cli(["funnel","--bg","--https=443","8765"],30000);
    const routes=JSON.parse(await cli(["funnel","status","--json"]));
    need(routes.AllowFunnel?.[q.dns+":443"]===true);
    publicReady=true;
   }catch{
    await deactivate();
    transition("FUNNEL_UNCONFIRMED","A rota do nó dedicado não foi confirmada.");
   }
  }
  if(publicReady){
   const answers=await Promise.allSettled([resolve4(q.dns),resolve6(q.dns)]);
   const dnsReady=answers.some(answer=>answer.status==="fulfilled"&&answer.value.length>0);
   transition(dnsReady?"HTTPS_CANDIDATE":"WAITING_PUBLIC_DNS",dnsReady?
    "Rota configurada e DNS resolvido. Verifique o HTTPS de uma rede externa.":
    "Rota configurada. Aguardando a resolução DNS.");
  }
  await sleep(5000);
 }
}

function stop(code=0){
 if(stopping)return;
 stopping=true;publicReady=false;
 publicServer?.closeAllConnections();publicServer?.close();
 panel?.close();login?.kill("SIGTERM");daemon?.kill("SIGTERM");
 process.exit(code);
}

if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href){
 process.on("SIGTERM",()=>stop());process.on("SIGINT",()=>stop());
 run().catch(()=>{console.error("KANBAN_GATEWAY=UNAVAILABLE stage="+stage);stop(1)});
}
