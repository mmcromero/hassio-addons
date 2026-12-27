// Stage an immutable one-shot transfer contract with only public metadata.
import {readFileSync,lstatSync,fstatSync,openSync,closeSync,writeFileSync,fsyncSync,linkSync,unlinkSync,constants} from 'node:fs';
import {createHash,createPublicKey,X509Certificate} from 'node:crypto';
const d='/data/shared-transfer',out='/config/shared-transfer';
const reject=()=>{throw Error('SHARED_TRANSFER_STAGE_BLOCKED')};
const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
function read(p,max){const fd=openSync(p,constants.O_RDONLY|constants.O_NONBLOCK|constants.O_NOFOLLOW);try{const s=fstatSync(fd);if(!s.isFile()||s.uid!==process.getuid()||s.nlink!==1||(s.mode&0o077)||s.size<1||s.size>max)reject();return readFileSync(fd)}finally{closeSync(fd)}}
function put(p,b){try{const old=read(p,65536);if(!old.equals(b))reject();return}catch(e){if(e.code!=='ENOENT')throw e};const fd=openSync(p,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);try{writeFileSync(fd,b);fsyncSync(fd)}finally{closeSync(fd)}}
const hash=b=>createHash('sha256').update(b).digest('hex'), pin=/^[a-f0-9]{64}$/,id=/^[a-z0-9][a-z0-9_-]{0,79}$/;
try{
 for(const p of [d,out]){const s=lstatSync(p);if(!s.isDirectory()||s.uid!==process.getuid()||(s.mode&0o077))reject()}
 const cert=new X509Certificate(read(d+'/client.pem',16384)), senderPin=hash(cert.raw);
 const mode=process.argv[2];if(mode==='prepare'){
  put(out+'/identity.json',Buffer.from(JSON.stringify({schema:1,fingerprint:senderPin,certificate:cert.toString()})));
  console.log('SHARED_TRANSFER=IDENTITY_READY');process.exit(0);
 }
 if(mode!=='stage')reject();
 const x=JSON.parse(read('/data/shared-transfer-options.json',32768).toString('utf8'));
 if(!exact(x,'app,credential,nonce,origin,recipientKey,recipientPin,serverCertificate,serverPin,to')||![x.app,x.credential,x.to].every(v=>typeof v==='string'&&id.test(v))||![x.nonce,x.recipientPin,x.serverPin].every(v=>typeof v==='string'&&pin.test(v)))reject();
 const url=new URL(x.origin);if(url.protocol!=='https:'||url.hostname!=='45c28620-openbao'||url.pathname!=='/v1/external-credential'||!url.port||url.username||url.password||url.search||url.hash)reject();
 const server=new X509Certificate(x.serverCertificate),receiver=createPublicKey(x.recipientKey);
 if(hash(server.raw)!==x.serverPin||server.checkHost(url.hostname,{subject:'never',wildcards:false})!==url.hostname||hash(receiver.export({format:'der',type:'spki'}))!==x.recipientPin||receiver.asymmetricKeyType!=='rsa'||receiver.asymmetricKeyDetails.modulusLength<3072)reject();
 const {serverCertificate,...cfg}=x;
 put(d+'/server.pem',Buffer.from(server.toString()));put(d+'/transfer.json',Buffer.from(JSON.stringify({...cfg,senderPin})));
 console.log('SHARED_TRANSFER=CONTRACT_STAGED');
}catch{console.error('SHARED_TRANSFER=STAGE_BLOCKED');process.exitCode=1}
