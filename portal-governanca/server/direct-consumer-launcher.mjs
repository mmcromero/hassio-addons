// Dedicated, unprivileged consumer process. Local private identity; public trust only in HA options.
import {lstat,readFile,open} from "node:fs/promises";
import {constants} from "node:fs";
import {X509Certificate,createPrivateKey,createPublicKey} from "node:crypto";
import path from "node:path";
import {createDirectConsumerService} from "./direct-consumer-service.mjs";

const embedded=process.argv[2]==="--embedded";
const destHost="45c28620-portal-governanca";
const host=embedded?destHost:"45c28620-direct-credential-consumer";
const dir=embedded?"/data/embedded-direct-consumer":"/data/direct-consumer";
const hex=/^[a-f0-9]{64}$/;
const exact=(o,k)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===[...k].sort().join(",");
function require(v){if(!v)throw Error("CONSUMER_CONFIGURATION")}
async function privateFile(name){
 const h=await open(path.join(dir,name),constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{const s=await h.stat();require(s.isFile()&&s.uid===process.getuid()&&!(s.mode&0o077)&&s.size>0&&s.size<=65536);return await h.readFile()}finally{await h.close()}
}
function publicCertificate(value,pin,purpose,hostname){
 require(typeof value==="string"&&value.length<=8192&&/^[A-Za-z0-9+/=]+$/.test(value)&&typeof pin==="string"&&hex.test(pin));
 const cert=new X509Certificate(Buffer.from(value,"base64"));
 require(cert.fingerprint256.replaceAll(":","").toLowerCase()===pin&&Date.parse(cert.validFrom)<=Date.now()&&Date.parse(cert.validTo)>Date.now()+600000);
 if(hostname)require(cert.checkHost(hostname,{subject:"never",wildcards:false})===hostname);
 const eku=purpose==="server"?"1.3.6.1.5.5.7.3.1":"1.3.6.1.5.5.7.3.2";
 require(cert.keyUsage?.includes(eku));
 return cert.toString();
}
async function identity(kind){
 const cert=await privateFile(kind+".pem"),key=await privateFile(kind+"-key.pem");
 const x=new X509Certificate(cert);const pub=createPublicKey(createPrivateKey(key)).export({type:"spki",format:"der"});
 require(x.publicKey.export({type:"spki",format:"der"}).equals(pub));
 const pin=x.fingerprint256.replaceAll(":","").toLowerCase();
 publicCertificate(x.raw.toString("base64"),pin,kind==="server"?"server":"client",host);
 return {cert,key,pin,public:x.raw.toString("base64")};
}
async function run(){
 require(process.argv.length===(embedded?3:2));
 const s=await lstat(dir);require(s.isDirectory()&&s.uid===process.getuid()&&!(s.mode&0o077));
 const config=JSON.parse(embedded?await privateFile("settings.json"):await readFile("/data/direct-consumer-options.json","utf8"));
 require(exact(config,["enabled","prepare_identity","delivery_cert","delivery_sha256","agent_cert","agent_sha256","portal_cert","portal_sha256"]));
 if(embedded)require(process.getuid()!==0&&config.enabled===true&&config.prepare_identity===false);
 if(config.prepare_identity||config.enabled){
  const server=await identity("server"),client=await identity("client");
  require(server.pin!==client.pin);
  for(const [kind,v] of [["server",server],["client",client]])console.log("DIRECT_PUBLIC_IDENTITY kind="+kind+" sha256="+v.pin+" cert_der_base64="+v.public);
  if(config.enabled){
   require(config.prepare_identity===false&&config.delivery_sha256!==config.agent_sha256);
   const delivery=publicCertificate(config.delivery_cert,config.delivery_sha256,"client");
   const agent=publicCertificate(config.agent_cert,config.agent_sha256,"client");
   const portal=publicCertificate(config.portal_cert,config.portal_sha256,"server",destHost);
   require(![server.pin,client.pin].includes(config.delivery_sha256)&&![server.pin,client.pin].includes(config.agent_sha256)&&![server.pin,client.pin].includes(config.portal_sha256));
   const service=createDirectConsumerService({tls:{cert:server.cert,key:server.key,ca:[delivery,agent]},deliveryFingerprint:config.delivery_sha256,agentFingerprint:config.agent_sha256,destination:"https://"+destHost+":8444/internal/kanban-mcp",destinationTLS:{ca:portal,cert:client.cert,key:client.key}});
   service.requestTimeout=20000;service.headersTimeout=10000;service.maxHeadersCount=32;
   service.on("error",()=>{console.error("DIRECT_CONSUMER=FAIL_LISTENER");process.exit(1)});
   service.listen(embedded?18447:18446,"0.0.0.0",()=>console.log("DIRECT_CONSUMER=READY"));
   for(const sig of ["SIGINT","SIGTERM"])process.on(sig,()=>{service.close(()=>process.exit(0));service.closeAllConnections()});
   return;
  }
  console.log("DIRECT_CONSUMER=IDENTITIES_PREPARED");
 }else console.log("DIRECT_CONSUMER=DISABLED");
 // A disabled/prepare-only add-on never opens a socket.
 setInterval(()=>{},60000);
}
run().catch(()=>{console.error("DIRECT_CONSUMER=FAIL_CONFIGURATION");process.exit(1)});
