// Stage an immutable one-shot transfer contract with only public metadata.
import {readFileSync,lstatSync,fstatSync,openSync,closeSync,writeFileSync,fsyncSync,linkSync,unlinkSync,constants} from 'node:fs';
import {X509Certificate} from 'node:crypto';
import {hash,validateContract} from './shared-transfer-contract.mjs';
const d='/data/shared-transfer',out='/config/shared-transfer';
const reject=()=>{throw Error('SHARED_TRANSFER_STAGE_BLOCKED')};
const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
function read(p,max){const fd=openSync(p,constants.O_RDONLY|constants.O_NONBLOCK|constants.O_NOFOLLOW);try{const s=fstatSync(fd);if(!s.isFile()||s.uid!==process.getuid()||s.nlink!==1||(s.mode&0o077)||s.size<1||s.size>max)reject();return readFileSync(fd)}finally{closeSync(fd)}}
function put(p,b){try{const old=read(p,65536);if(!old.equals(b))reject();return}catch(e){if(e.code!=='ENOENT')throw e};const fd=openSync(p,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);try{writeFileSync(fd,b);fsyncSync(fd)}finally{closeSync(fd)}}
try{
 for(const p of [d,out]){const s=lstatSync(p);if(!s.isDirectory()||s.uid!==process.getuid()||(s.mode&0o077))reject()}
 const cert=new X509Certificate(read(d+'/client.pem',16384)), senderPin=hash(cert.raw);
 const mode=process.argv[2];if(mode==='prepare'){
  put(out+'/identity.json',Buffer.from(JSON.stringify({schema:1,fingerprint:senderPin,certificate:cert.toString()})));
  console.log('SHARED_TRANSFER=IDENTITY_READY');process.exit(0);
 }
 if(mode!=='stage')reject();
 const x=JSON.parse(read('/data/shared-transfer-options.json',32768).toString('utf8'));
 const {server,ca,cfg}=validateContract(x,senderPin);
 put(d+'/server.pem',Buffer.from(server.toString()));put(d+'/server-ca.pem',Buffer.from(ca.toString()));put(d+'/transfer.json',Buffer.from(JSON.stringify(cfg)));
 console.log('SHARED_TRANSFER=CONTRACT_STAGED');
}catch{console.error('SHARED_TRANSFER=STAGE_BLOCKED');process.exitCode=1}
