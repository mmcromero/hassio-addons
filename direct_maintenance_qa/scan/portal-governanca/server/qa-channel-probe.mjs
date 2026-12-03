import {request} from "node:https";
import {checkServerIdentity} from "node:tls";
import {createHash,randomBytes,X509Certificate} from "node:crypto";
import {lstat} from "node:fs/promises";
import path from "node:path";
import {readPrivate} from "./credential-admin.mjs";

const HOST="45c28620-openbao";
const PORT=18446;
const PATH="/v1/credential-qa-channel";

function peerCertificate(encoded,fingerprint){
 if(typeof encoded!=="string"||encoded.length<100||encoded.length>8192||!/^[a-f0-9]{64}$/i.test(fingerprint))throw Error("QA_PEER_INVALID");
 const raw=Buffer.from(encoded,"base64");
 if(raw.toString("base64")!==encoded||createHash("sha256").update(raw).digest("hex")!==fingerprint.toLowerCase())throw Error("QA_PEER_INVALID");
 return new X509Certificate(raw);
}
async function privateDir(directory){
 const info=await lstat(directory);
 if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o777)!==0o700)throw Error("QA_PRIVATE_DIRECTORY");
}
export async function probeQaChannel({root,encoded,fingerprint,connectHost=HOST,port=PORT}){
 const peer=peerCertificate(encoded,fingerprint);
 await privateDir(root);
 const identity=path.join(root,"identity-v1");
 await privateDir(identity);
 const [cert,key]=await Promise.all(["client.pem","client-key.pem"].map(name=>readPrivate(path.join(identity,name),65536)));
 const nonce=randomBytes(16).toString("hex"),body=JSON.stringify({nonce});
 return new Promise((resolve,reject)=>{
  const req=request({hostname:connectHost,port,servername:HOST,path:PATH,method:"POST",agent:false,minVersion:"TLSv1.2",
   ca:peer.toString(),cert,key,rejectUnauthorized:true,
   checkServerIdentity:(_host,remote)=>checkServerIdentity(HOST,remote)||
    (createHash("sha256").update(remote.raw).digest("hex")===fingerprint.toLowerCase()?undefined:Error("QA_PEER_MISMATCH")),
   headers:{"Content-Type":"application/json","Content-Length":Buffer.byteLength(body)}},res=>{
    if(res.statusCode!==200){res.resume();reject(Error("QA_CHANNEL_DENIED"));return;}
    let raw="";res.setEncoding("utf8");
    res.on("error",reject);res.on("aborted",()=>reject(Error("QA_CHANNEL_INTERRUPTED")));
    res.on("data",chunk=>{raw+=chunk;if(raw.length>256)res.destroy(Error("QA_CHANNEL_LIMIT"));});
    res.on("end",()=>{
     try{const value=JSON.parse(raw);if(Object.keys(value).length!==2||value.nonce!==nonce||value.scope!=="synthetic-channel-probe-only")throw Error();resolve(true);}
     catch{reject(Error("QA_CHANNEL_RESPONSE"));}
    });
   });
  const timer=setTimeout(()=>req.destroy(Error("QA_CHANNEL_TIMEOUT")),5000);
  req.on("close",()=>clearTimeout(timer));req.on("error",reject);req.end(body);
 });
}
export async function runQaChannelProbe(env){
 if(env.PORTAL_CREDENTIAL_QA_PREPARE!=="true")return;
 const encoded=env.PORTAL_CREDENTIAL_QA_PEER_CERT||"",fingerprint=env.PORTAL_CREDENTIAL_QA_PEER_SHA||"";
 if(!encoded&&!fingerprint){console.log("CREDENTIAL_QA_CHANNEL=WAIT_PEER");return;}
 try{await probeQaChannel({root:"/data/credential-qa",encoded,fingerprint});console.log("CREDENTIAL_QA_CHANNEL=MTLS_PASS scope=synthetic-channel-probe-only");}
 catch{console.log("CREDENTIAL_QA_CHANNEL=MTLS_FAILED");}
}
