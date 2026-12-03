import fs from "node:fs";
import path from "node:path";
import https from "node:https";
import {spawn,execFileSync} from "node:child_process";
import {X509Certificate,createPrivateKey,createPublicKey} from "node:crypto";
import {OwnerOAuth,createOwnerPanel,createPublicGateway} from "../server/chatgpt-kanban-gateway.mjs";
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
 console.log("KANBAN_GATEWAY_PUBLIC sha256="+x.fingerprint256.replaceAll(":","").toLowerCase()+" cert_der_base64="+x.raw.toString("base64"));return {cert:c,key:k}
}
function transport(opts,id){
 need(/^[a-f0-9]{64}$/.test(opts.consumer_sha256)&&typeof opts.consumer_cert==="string"&&opts.consumer_cert.length<=8192&&/^[A-Za-z0-9+/=]+$/.test(opts.consumer_cert));
 const x=new X509Certificate(Buffer.from(opts.consumer_cert,"base64"));
 need(x.fingerprint256.replaceAll(":","").toLowerCase()===opts.consumer_sha256&&x.checkHost(consumerHost,{subject:"never",wildcards:false})===consumerHost&&x.keyUsage?.includes("1.3.6.1.5.5.7.3.1")&&Date.parse(x.validTo)>Date.now()+600000);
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
let daemon,publicServer,owner,origin="",stopping=false,panel,loginURL="";
const cli=(args,timeout=20000)=>execFileSync("tailscale",["--socket="+socket,...args],{encoding:"utf8",timeout,stdio:["ignore","pipe","pipe"]});
function status(){try{return JSON.parse(cli(["status","--json"]))}catch{return {}}}
async function run(){
 const opts=JSON.parse(privateFile("options.json",32768).toString("utf8")),id=identity();
 panel=createOwnerPanel(()=>owner,()=>origin+"/mcp",{loginURL:()=>loginURL});panel.listen(8099,"0.0.0.0");
 if(!opts.funnel_enabled&&!opts.prepare_tunnel){console.log("KANBAN_GATEWAY=PREPARED_NO_PUBLIC_ROUTE");return}
 need(!(opts.funnel_enabled&&opts.prepare_tunnel));
 const send=opts.funnel_enabled?transport(opts,id):null;
 if(send)await send("/v1/direct-agent/current",{}); // no public route without an existing confirmed lease
 if(!fs.existsSync(stateDir))fs.mkdirSync(stateDir,{mode:0o700});
 need(fs.lstatSync(stateDir).isDirectory());
 daemon=spawn("tailscaled",["--tun=userspace-networking","--socket="+socket,"--state="+path.join(stateDir,"tailscaled.state"),"--statedir="+stateDir],{stdio:"ignore"});
 daemon.on("error",()=>stop(1));daemon.on("exit",()=>{if(!stopping)stop(1)});
 for(let i=0;i<30&&!fs.existsSync(socket);i++){need(daemon.exitCode===null);await sleep(1000)}
 const current=status();if(current.BackendState!=="Running"){
  // Do not print a login token or automate the owner's account consent.
  console.log("KANBAN_GATEWAY=TAILNET_OWNER_LOGIN_REQUIRED");
  const login=spawn("tailscale",["--socket="+socket,"up","--hostname=kanban-chatgpt-mcp","--accept-routes=false","--accept-dns=false","--ssh=false","--netfilter-mode=off","--timeout=600s"],{stdio:["ignore","pipe","pipe"]});
  for(const stream of [login.stdout,login.stderr]){let buffer="";stream.on("data",chunk=>{buffer=(buffer+chunk.toString("utf8")).slice(-4096);const m=/https:\/\/login\.tailscale\.com\/a\/[A-Za-z0-9_-]{6,128}(?=\s|$)/.exec(buffer);if(m)loginURL=m[0]})} // display only in owner Ingress
  // A separately authenticated operator may approve the dedicated node in Tailscale.
  await new Promise((resolve,reject)=>{login.on("exit",c=>c===0?resolve():reject(Error("LOGIN")));login.on("error",reject)})
 }
 loginURL="";
 const s=status(),dns=String(s.Self?.DNSName||"").replace(/\.$/,"").toLowerCase();
 need(s.BackendState==="Running"&&s.Self?.HostName==="kanban-chatgpt-mcp"&&/^[a-z0-9.-]+\.ts\.net$/.test(dns));
 if(!send){cli(["funnel","reset"]);console.log("KANBAN_GATEWAY=TAILNET_READY_PRIVATE");return}
 origin="https://"+dns;owner=new OwnerOAuth(origin,file("oauth-state.json"));
 publicServer=createPublicGateway(owner,send);await new Promise((resolve,reject)=>{publicServer.once("error",reject);publicServer.listen(8765,"127.0.0.1",resolve)});
 cli(["funnel","--bg","--https=443","8765"],120000);
 console.log("KANBAN_GATEWAY=HTTPS_CANDIDATE "+origin+"/mcp");
}
function stop(code=0){if(stopping)return;stopping=true;publicServer?.close();panel?.close();daemon?.kill("SIGTERM");process.exit(code)}
process.on("SIGTERM",()=>stop());process.on("SIGINT",()=>stop());
run().catch(()=>{console.error("KANBAN_GATEWAY=UNAVAILABLE");stop(1)});
