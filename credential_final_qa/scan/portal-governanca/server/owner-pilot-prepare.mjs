// New pilot-only identities; never replace another administrative configuration.
import fs from "node:fs";
import path from "node:path";
import {createHash,createPrivateKey,createPublicKey,X509Certificate,randomBytes,scryptSync} from "node:crypto";
import {execFileSync} from "node:child_process";
const root="/data/credential-admin",host="45c28620-portal-governanca",need=v=>{if(!v)throw Error("OWNER_PILOT_CONFIGURATION")};
process.umask(0o077);
const file=n=>path.join(root,n);
function read(n){const fd=fs.openSync(file(n),fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW|fs.constants.O_NONBLOCK);try{const s=fs.fstatSync(fd);need(s.isFile()&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size>0&&s.size<=65536);return fs.readFileSync(fd)}finally{fs.closeSync(fd)}}
function once(n,data){const b=Buffer.from(data);if(fs.existsSync(file(n))){need(read(n).equals(b));return}const fd=fs.openSync(file(n),"wx",0o600);try{fs.writeFileSync(fd,b);fs.fsyncSync(fd)}finally{fs.closeSync(fd)}}
function pin(x){return createHash("sha256").update(x.raw).digest("hex")}
function identity(name,kind){
 if(!fs.existsSync(file(name+".pem"))&&!fs.existsSync(file(name+"-key.pem"))){
  const d=fs.mkdtempSync(file(".identity-"));
  try{
   execFileSync("openssl",["req","-x509","-newkey","rsa:3072","-nodes","-days","90","-subj","/CN="+host+"-"+name,"-addext","subjectAltName=DNS:"+host,"-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage="+kind+"Auth","-out",path.join(d,"cert"),"-keyout",path.join(d,"key")],{stdio:"ignore",timeout:30000});
   fs.renameSync(path.join(d,"key"),file(name+"-key.pem"));fs.renameSync(path.join(d,"cert"),file(name+".pem"));
  }finally{fs.rmSync(d,{recursive:true,force:true})}
 }
 const x=new X509Certificate(read(name+".pem")),key=createPrivateKey(read(name+"-key.pem"));
 need(x.publicKey.export({type:"spki",format:"der"}).equals(createPublicKey(key).export({type:"spki",format:"der"}))&&Date.parse(x.validTo)>Date.now()+600000);
 console.log("OWNER_PORTAL_PUBLIC kind="+name+" sha256="+pin(x)+" cert_der_base64="+x.raw.toString("base64"));return pin(x);
}
function peer(v,kind,hostname){
 need(v&&Object.keys(v).sort().join(",")==="cert,sha"&&typeof v.cert==="string"&&v.cert.length<=8192&&/^[A-Za-z0-9+/=]+$/.test(v.cert)&&/^[a-f0-9]{64}$/.test(v.sha));
 const x=new X509Certificate(Buffer.from(v.cert,"base64"));need(pin(x)===v.sha&&x.keyUsage?.includes(kind==="server"?"1.3.6.1.5.5.7.3.1":"1.3.6.1.5.5.7.3.2")&&Date.parse(x.validTo)>Date.now()+600000);
 if(hostname)need(x.checkHost(hostname,{subject:"never",wildcards:false})===hostname);
 return x.toString();
}
try{
 const st=fs.lstatSync(root);need(st.isDirectory()&&st.uid===process.getuid()&&!(st.mode&0o077));
 if(!fs.existsSync(file("owner-pilot-marker"))){need(fs.readdirSync(root).length===0);once("owner-pilot-marker","fixture-21")}
 need(read("owner-pilot-marker").toString()==="fixture-21");
 const pins=[identity("mcp-server","server"),identity("client","client")];need(new Set(pins).size===2);
 const peers=JSON.parse(process.env.PORTAL_OWNER_PEERS||"{}");
 if(Object.keys(peers).length){
  need(Object.keys(peers).sort().join(",")==="bao_proof,bao_server,consumer_client");
  need(new Set([...pins,...Object.values(peers).map(v=>v.sha)]).size===5);
  once("ca.pem",peer(peers.bao_server,"server","45c28620-openbao"));
  once("proof-ca.pem",peer(peers.bao_proof,"client"));once("proof-fingerprint",peers.bao_proof.sha);
  once("direct-consumer-ca.pem",peer(peers.consumer_client,"client"));once("direct-consumer-fingerprint",peers.consumer_client.sha);
  once("origin","https://45c28620-openbao:18447");
  // No external administration secret: this pilot seeds locally in OpenBao.
  // Existing Portal reauthentication endpoint is locked until owner configures it.
  if(!fs.existsSync(file("reauth"))){const salt=randomBytes(16),password=randomBytes(32);once("reauth",salt.toString("hex")+":"+scryptSync(password,salt,32).toString("hex"));password.fill(0)}
  console.log("OWNER_PORTAL_IDENTITIES=READY");
 }else console.log("OWNER_PORTAL_IDENTITIES=PREPARED");
}catch{console.error("OWNER_PORTAL_IDENTITIES=FAIL");process.exitCode=1}
