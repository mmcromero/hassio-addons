// Private one-shot transport: dedicated consumer mTLS -> encrypted envelope for its pinned recipient.
// Never log or return credential bytes. This is not an agent-facing tool.
import https from "node:https";
import {checkServerIdentity} from "node:tls";
import {createHash,createPublicKey,createPrivateKey,X509Certificate,randomBytes,createCipheriv,publicEncrypt,sign,constants} from "node:crypto";
const require=(ok)=>{if(!ok)throw Error("SHARED_TRANSFER_REJECTED")};
const pin=/^[a-f0-9]{64}$/, id=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const digest=b=>createHash("sha256").update(b).digest("hex");
const b64=b=>b.toString("base64");
const canonical=v=>Buffer.from(JSON.stringify(v),"utf8");
const exact=(v,keys)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===keys;
const publicDER=k=>createPublicKey(k).export({format:"der",type:"spki"});
export async function fetchAndSeal(config, identity, {request=https.request}={}){
 let plaintext,key,body;
 try{
  require(exact(config,"app,credential,nonce,origin,recipientKey,recipientPin,senderPin,serverPin,to")&&
    [config.app,config.credential,config.to].every(v=>typeof v==="string"&&id.test(v))&&
    [config.nonce,config.recipientPin,config.serverPin,config.senderPin].every(v=>typeof v==="string"&&pin.test(v)));
  const url=new URL(config.origin);
  require(url.protocol==="https:"&&!url.username&&!url.password&&!url.search&&!url.hash&&url.pathname==="/v1/external-credential");
  require(Buffer.isBuffer(identity.ca)&&Buffer.isBuffer(identity.cert)&&Buffer.isBuffer(identity.key));
  const cert=new X509Certificate(identity.cert), recipient=createPublicKey(config.recipientKey);
  require(digest(cert.raw)===config.senderPin&&publicDER(identity.key).equals(cert.publicKey.export({format:"der",type:"spki"}))&&digest(recipient.export({format:"der",type:"spki"}))===config.recipientPin&&
    recipient.asymmetricKeyType==="rsa"&&recipient.asymmetricKeyDetails.modulusLength>=3072);
  const payload=canonical({shared_credential:config.credential,app:config.app});
  body=await new Promise((resolve,reject)=>{
   const req=request(url,{method:"POST",minVersion:"TLSv1.2",rejectUnauthorized:true,agent:false,ca:identity.ca,cert:identity.cert,key:identity.key,
    checkServerIdentity:(host,peer)=>{
      const error=checkServerIdentity(host,peer);
      // tls.checkServerIdentity performs ordinary hostname verification even with explicit pin.
      return error??(peer.raw&&digest(peer.raw)===config.serverPin?undefined:Error("PIN"));
    },
    headers:{"Content-Type":"application/json","Content-Length":payload.length}},res=>{
     if(res.statusCode!==200){res.resume();reject(Error("CREDENTIAL_UNAVAILABLE"));return;}
     let n=0;const chunks=[];res.on("data",b=>{n+=b.length;if(n>16000)res.destroy(Error("SIZE"));else chunks.push(b)});
     res.on("error",reject);res.on("end",()=>resolve(Buffer.concat(chunks)));
   });
   req.setTimeout(15000,()=>req.destroy(Error("TIMEOUT")));req.on("error",reject);req.end(payload);
  });
  const row=JSON.parse(body.toString("utf8")); require(exact(row,"name,value,version")&&row.name===config.credential&&Number.isSafeInteger(row.version)&&row.version>0&&typeof row.value==="string"&&Buffer.byteLength(row.value)>0&&Buffer.byteLength(row.value)<=8192);
  plaintext=Buffer.from(row.value,"utf8");row.value="";
  const meta={schema:1,credential:config.credential,app:config.app,to:config.to,version:row.version,nonce:config.nonce,sender:config.senderPin,recipient:config.recipientPin};
  const aad=canonical(meta),iv=randomBytes(12);key=randomBytes(32);
  const cipher=createCipheriv("aes-256-gcm",key,iv);cipher.setAAD(aad);
  const ciphertext=Buffer.concat([cipher.update(plaintext),cipher.final()]);
  const wrapped=publicEncrypt({key:recipient,padding:constants.RSA_PKCS1_OAEP_PADDING,oaepHash:"sha256",oaepLabel:createHash("sha256").update(aad).digest()},key);
  const unsigned={meta,iv:b64(iv),wrapped:b64(wrapped),ciphertext:b64(ciphertext),tag:b64(cipher.getAuthTag())};
  return {...unsigned,signature:b64(sign("sha256",canonical(unsigned),{key:createPrivateKey(identity.key),padding:constants.RSA_PKCS1_PSS_PADDING,saltLength:32}))};
 }catch{throw Error("SHARED_TRANSFER_REJECTED")}
 finally{plaintext?.fill(0);key?.fill(0);body?.fill(0);}
}
