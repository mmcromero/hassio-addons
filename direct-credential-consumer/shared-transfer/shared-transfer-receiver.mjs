// Receiver core. Private key never leaves Forja. Caller validates real provider before persistence.
import {createHash,createPrivateKey,createPublicKey,X509Certificate,privateDecrypt,verify,constants,createDecipheriv} from 'node:crypto';
const require=v=>{if(!v)throw Error("SHARED_TRANSFER_INVALID")};
const hash=b=>createHash('sha256').update(b).digest('hex');
const b64=(v,len,max=len)=>{require(typeof v==='string'&&/^[A-Za-z0-9+/]+={0,2}$/.test(v));const b=Buffer.from(v,'base64');require(b.length>=len&&b.length<=max&&b.toString('base64')===v);return b};
const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
export async function consumeEnvelope(env,expected,identity,validateAndStore){
 let key,plain;
 try{
  require(exact(env,'ciphertext,iv,meta,signature,tag,wrapped')&&exact(env.meta,'app,credential,nonce,recipient,schema,sender,to,version'));
  const {meta,iv,wrapped,ciphertext,tag,signature}=env;
  require(meta.schema===1&&Number.isSafeInteger(meta.version)&&meta.version>0&&meta.version===expected.version);
  for(const field of ['app','credential','nonce','recipient','sender','to'])require(meta[field]===expected[field]);
  const sender=new X509Certificate(identity.senderCert),pk=createPrivateKey(identity.receiverKey);
  require(hash(sender.raw)===expected.sender&&hash(createPublicKey(pk).export({format:'der',type:'spki'}))===expected.recipient&&pk.asymmetricKeyType==='rsa'&&pk.asymmetricKeyDetails.modulusLength>=3072);
  const unsigned={meta,iv,wrapped,ciphertext,tag};
  require(verify('sha256',Buffer.from(JSON.stringify(unsigned)),{key:sender.publicKey,padding:constants.RSA_PKCS1_PSS_PADDING,saltLength:32},b64(signature,256,1024)));
  const aad=Buffer.from(JSON.stringify(meta)),withLabel=createHash('sha256').update(aad).digest();
  key=privateDecrypt({key:pk,padding:constants.RSA_PKCS1_OAEP_PADDING,oaepHash:'sha256',oaepLabel:withLabel},b64(wrapped,384,1024));
  require(key.length===32);
  const dec=createDecipheriv('aes-256-gcm',key,b64(iv,12));dec.setAAD(aad);dec.setAuthTag(b64(tag,16));
  plain=Buffer.concat([dec.update(b64(ciphertext,1,8192)),dec.final()]);require(plain.length>0&&plain.length<=8192);
  require(await validateAndStore(plain,meta)===true);
  return {state:'accepted',version:meta.version,nonce:meta.nonce};
 }catch{throw Error("SHARED_TRANSFER_INVALID")}
 finally{key?.fill(0);plain?.fill(0)}
}
