// Public-pinned TLS contract for the native HA OpenBao service.
import {createHash,createPublicKey,X509Certificate} from 'node:crypto';
const reject=()=>{throw Error('SHARED_TRANSFER_STAGE_BLOCKED')};
const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
export const hash=b=>createHash('sha256').update(b).digest('hex');
const pin=/^[a-f0-9]{64}$/,id=/^[a-z0-9][a-z0-9_-]{0,79}$/;
export function validateOrigin(origin){
 const url=new URL(origin);
 if(url.protocol!=='https:'||url.hostname!=='45c28620-openbao.local.hass.io'||url.pathname!=='/v1/external-credential'||url.port!=='18466'||url.username||url.password||url.search||url.hash)reject();
 return url;
}
export function validateChain(leafBytes,caBytes,serverPin,serverCAPin,origin){
 const url=validateOrigin(origin);
 const server=new X509Certificate(leafBytes),ca=new X509Certificate(caBytes);
 if(!pin.test(serverPin)||!pin.test(serverCAPin)||hash(server.raw)!==serverPin||hash(ca.raw)!==serverCAPin||server.ca||!ca.ca||!server.checkIssued(ca)||!server.verify(ca.publicKey)||server.checkHost(url.hostname,{subject:'never',wildcards:false})!==url.hostname)reject();
 return {server,ca};
}
export function validateContract(x,senderPin){
 if(!exact(x,'app,credential,nonce,origin,recipientKey,recipientPin,serverCA,serverCAPin,serverCertificate,serverPin,to')||![x.app,x.credential,x.to].every(v=>typeof v==='string'&&id.test(v))||![x.nonce,x.recipientPin,x.serverPin,x.serverCAPin,senderPin].every(v=>typeof v==='string'&&pin.test(v)))reject();
 const {server,ca}=validateChain(x.serverCertificate,x.serverCA,x.serverPin,x.serverCAPin,x.origin),receiver=createPublicKey(x.recipientKey);
 if(hash(receiver.export({format:'der',type:'spki'}))!==x.recipientPin||receiver.asymmetricKeyType!=='rsa'||receiver.asymmetricKeyDetails.modulusLength<3072)reject();
 const {serverCertificate,serverCA,...cfg}=x;
 return {server,ca,cfg:{...cfg,senderPin}};
}
