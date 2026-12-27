import {readFileSync,lstatSync,fstatSync,openSync,closeSync,writeFileSync,fsyncSync,linkSync,unlinkSync,renameSync,mkdirSync,rmdirSync,readdirSync,constants} from 'node:fs';
import {X509Certificate,createPublicKey,createPrivateKey,randomBytes,sign,verify,constants as crypto} from 'node:crypto';
import {join} from 'node:path';
import {hash,validateContract,validateChain} from './shared-transfer-contract.mjs';
const reject=()=>{throw Error('SHARED_TRANSFER_STATE_BLOCKED')};
const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
const nonceRE=/^[a-f0-9]{64}$/;
const id=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const maxHistory=16;
const stateName='transfer-state.json';
const bytes=v=>Buffer.from(JSON.stringify(v),'utf8');
const same=(a,b)=>hash(bytes(a))===hash(bytes(b));
function statOrNull(p){try{return lstatSync(p)}catch(e){if(e.code==='ENOENT')return null;throw e}}
export function privateDir(p){const s=lstatSync(p);if(!s.isDirectory()||s.uid!==process.getuid()||(s.mode&0o077))reject()}
export function privateRead(p,max){const fd=openSync(p,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);try{const s=fstatSync(fd);if(!s.isFile()||s.uid!==process.getuid()||s.nlink!==1||(s.mode&0o077)||s.size<1||s.size>max)reject();return readFileSync(fd)}finally{closeSync(fd)}}
export function syncDir(p){const fd=openSync(p,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);try{fsyncSync(fd)}finally{closeSync(fd)}}
function writeNew(p,b){const fd=openSync(p,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);try{writeFileSync(fd,b);fsyncSync(fd)}finally{closeSync(fd)}}
export function putImmutable(p,b){try{if(!privateRead(p,65536).equals(b))reject();return}catch(e){if(e.code!=='ENOENT')throw e};writeNew(p,b)}
function atomicState(d,s){
 const p=join(d,stateName),tmp=join(d,'.state-'+randomBytes(12).toString('hex'));
 if(statOrNull(p))privateRead(p,131072);
 try{writeNew(tmp,bytes(s));renameSync(tmp,p);syncDir(d)}finally{if(statOrNull(tmp))unlinkSync(tmp)}
}
export async function locked(d,fn){
 privateDir(d);const lock=join(d,'.transaction-lock');mkdirSync(lock,{mode:0o700});syncDir(d);
 try{return await fn()}finally{rmdirSync(lock);syncDir(d)}
}
function receiptFor(cfg,r){
 if(!exact(r,'app,credential,nonce,recipient,schema,sender,to,version')||r.schema!==1||
    !Number.isSafeInteger(r.version)||r.version<=0||r.credential!==cfg.credential||r.app!==cfg.app||r.nonce!==cfg.nonce||
    r.sender!==cfg.senderPin||r.recipient!==cfg.recipientPin||r.to!==cfg.to)reject();
 return {schema:1,credential:r.credential,app:r.app,nonce:r.nonce,version:r.version,sender:r.sender,recipient:r.recipient,to:r.to};
}
export function makeAck(receipt,receiverKey){
 const r=receiptFor({credential:receipt.credential,app:receipt.app,nonce:receipt.nonce,senderPin:receipt.sender,recipientPin:receipt.recipient,to:receipt.to},receipt);
 if(hash(createPublicKey(receiverKey).export({format:'der',type:'spki'}))!==r.recipient)reject();
 return {receipt:r,signature:sign('sha256',bytes(r),{key:createPrivateKey(receiverKey),padding:crypto.RSA_PKCS1_PSS_PADDING,saltLength:32}).toString('base64')};
}
function verifyAck(cfg,ack){
 if(!exact(ack,'receipt,signature')||typeof ack.signature!=='string'||! /^[A-Za-z0-9+/]+={0,2}$/.test(ack.signature)||ack.signature.length>2048)reject();
 const r=receiptFor(cfg,ack.receipt),key=createPublicKey(cfg.recipientKey),sig=Buffer.from(ack.signature,'base64');
 if(hash(key.export({format:'der',type:'spki'}))!==cfg.recipientPin||!verify('sha256',bytes(r),{key,padding:crypto.RSA_PKCS1_PSS_PADDING,saltLength:32},sig))reject();
 return r;
}
// Each v6 successor is cryptographically bound to the precise preceding
// recipient receipt and new public contract. Old full requests cannot be
// replayed even after bounded metadata retention evicts their nonce.
export function deriveNonce(previousReceipt,next){
 const prior={schema:1,credential:previousReceipt.credential,app:previousReceipt.app,nonce:previousReceipt.nonce,version:previousReceipt.version,sender:previousReceipt.sender,recipient:previousReceipt.recipient,to:previousReceipt.to};
 return hash(bytes({domain:'shared-transfer-next-v6',prior,app:next.app,credential:next.credential,origin:next.origin,recipient:next.recipientPin,server:next.serverPin,serverCA:next.serverCAPin,to:next.to}));
}
function verifyLegacy(cfg,proof){
 if(!exact(proof,'receipt,sha256')||!nonceRE.test(proof.sha256||''))reject();
 const r=receiptFor(cfg,proof.receipt);if(hash(bytes(r))!==proof.sha256)reject();
 return r;
}
function rawContract(d,cfg,senderPin){
 const {senderPin:stored,...rest}=cfg;
 if(stored!==senderPin)reject();
 const result=validateContract({...rest,serverCertificate:privateRead(join(d,'server.pem'),16384).toString(),serverCA:privateRead(join(d,'server-ca.pem'),16384).toString()},senderPin);
 if(!same(result.cfg,cfg))reject();return cfg;
}
function validateHistory(h){
 if(!Array.isArray(h)||h.length>maxHistory||new Set(h.map(x=>x.nonce)).size!==h.length)reject();
 for(const x of h){if(!exact(x,'app,credential,nonce,receiptSha,recipient,to')||![x.nonce,x.receiptSha,x.recipient].every(v=>nonceRE.test(v||''))||![x.app,x.credential,x.to].every(v=>id.test(v||'')))reject()}
}
function readState(d,senderPin){
 const p=join(d,stateName);if(!statOrNull(p))return null;
 const s=JSON.parse(privateRead(p,131072).toString('utf8'));
 if(!['staged','exporting','exported','completing'].includes(s.phase)||s.schema!==1)reject();
 if(!exact(s,s.phase==='completing'?'current,history,next,phase,receipt,schema':s.phase==='exported'?'current,history,phase,receipt,schema':'current,history,phase,schema'))reject();
 rawContract(d,s.current,senderPin);validateHistory(s.history);
 if(s.history.some(x=>x.nonce===s.current.nonce))reject();
 if(s.phase==='exported')receiptFor(s.current,s.receipt);
 if(s.phase==='completing'){
  rawContract(d,s.next,senderPin);compatible(s.current,s.next,s.history);
  receiptFor(s.current,s.receipt);
 }
 return s;
}
function compatible(old,next,history){
 // Service/sender/transport stable. New destination key is explicitly pinned
 // by the existing authorized operator contract; never reuse old nonce.
 for(const k of ['app','senderPin','origin','serverPin','serverCAPin'])if(old[k]!==next[k])reject();
 if(old.nonce===next.nonce||history.some(x=>x.nonce===next.nonce))reject();
}
function pendingTemporary(out){return readdirSync(out).some(n=>/^\.envelope-/.test(n))}
function checkEnvelope(out,cfg,senderCert){
 const p=join(out,'envelope.json');if(!statOrNull(p))return null;
 const env=JSON.parse(privateRead(p,65536).toString('utf8'));
 if(!exact(env,'ciphertext,iv,meta,signature,tag,wrapped')||!exact(env.meta,'app,credential,nonce,recipient,schema,sender,to,version'))reject();
 const receipt=receiptFor(cfg,env.meta);
 const {signature,...unsigned}=env;
 if(typeof signature!=='string'||!verify('sha256',bytes(unsigned),{key:senderCert.publicKey,padding:crypto.RSA_PKCS1_PSS_PADDING,saltLength:32},Buffer.from(signature,'base64')))reject();
 return {path:p,receipt};
}
function finish(d,out,s,senderCert){
 if(pendingTemporary(out))reject();
 const old=s.current;
 const r=receiptFor(old,s.receipt);
 const pending=checkEnvelope(out,old,senderCert);
 if(pending){if(!same(pending.receipt,r))reject();unlinkSync(pending.path);syncDir(out)}
 const closed={nonce:r.nonce,credential:r.credential,app:r.app,to:r.to,recipient:r.recipient,receiptSha:hash(bytes(r))};
 const history=[...s.history,closed].slice(-maxHistory);
 atomicState(d,{schema:1,phase:'staged',current:s.next,history});
 return 'CONTRACT_STAGED';
}
export async function stage(d,out,input,senderCert){
 privateDir(out);const senderPin=hash(senderCert.raw);
 return locked(d,()=>{
  if(pendingTemporary(out))reject();
  const {previousAck,legacyReceipt,...contract}=input;
  const {server,ca,cfg}=validateContract(contract,senderPin);
  const old=readState(d,senderPin);
  if(old){
   if(old.phase==='completing'){
    if(!same(old.next,cfg)||legacyReceipt!==undefined||!same(verifyAck(old.current,previousAck),old.receipt))reject();
    return finish(d,out,old,senderCert);
   }
   if(old.current.nonce===cfg.nonce){
    if(!same(old.current,cfg))reject();
    return 'ALREADY_STAGED';
   }
   if(legacyReceipt!==undefined||!['exported','exporting'].includes(old.phase))reject();
   compatible(old.current,cfg,old.history);
   const receipt=verifyAck(old.current,previousAck);
   if(cfg.nonce!==deriveNonce(receipt,cfg))reject();
   // Even exporting can be reconciled only by recipient's signed durable ACK.
   const pending=checkEnvelope(out,old.current,senderCert);
   if(old.phase==='exporting'&&!pending)reject();
   if(pending&&!same(pending.receipt,receipt))reject();
   if(old.phase==='exported'&&!same(old.receipt,receipt))reject();
   const next={...old,phase:'completing',next:cfg,receipt};
   atomicState(d,next);return finish(d,out,next,senderCert);
  }
  const legacy=join(d,'transfer.json');
  if(statOrNull(legacy)){
   if(previousAck!==undefined||legacyReceipt===undefined||statOrNull(join(out,'envelope.json')))reject();
   const oldCfg=rawContract(d,JSON.parse(privateRead(legacy,32768).toString()),senderPin);
   compatible(oldCfg,cfg,[]);
   const receipt=verifyLegacy(oldCfg,legacyReceipt);
   // Legacy adoption is a one-time owner-authorized reconciliation using the
   // independently checked recipient receipt. No claim of cryptographic proof
   // from absent envelope; future rotations always need signed ACK.
   const history=[{nonce:oldCfg.nonce,credential:oldCfg.credential,app:oldCfg.app,to:oldCfg.to,recipient:oldCfg.recipientPin,receiptSha:hash(bytes(receipt))}];
   atomicState(d,{schema:1,phase:'staged',current:cfg,history});
   return 'CONTRACT_STAGED';
  }
  if(previousAck!==undefined||legacyReceipt!==undefined||statOrNull(join(out,'envelope.json')))reject();
  putImmutable(join(d,'server.pem'),Buffer.from(server.toString()));
  putImmutable(join(d,'server-ca.pem'),Buffer.from(ca.toString()));
  syncDir(d);
  atomicState(d,{schema:1,phase:'staged',current:cfg,history:[]});
  return 'CONTRACT_STAGED';
 });
}
export async function exportCurrent(d,out,senderCert,fetchReceipt){
 privateDir(out);const senderPin=hash(senderCert.raw);
 return locked(d,async()=>{
  if(pendingTemporary(out))reject();
  const s=readState(d,senderPin);if(!s||s.phase==='completing')reject();
  const existing=checkEnvelope(out,s.current,senderCert);
  if(s.phase==='exported'||s.phase==='exporting'){
   if(!existing)reject();
   if(s.phase==='exporting')atomicState(d,{...s,phase:'exported',receipt:existing.receipt});
   else if(!same(s.receipt,existing.receipt))reject();
   return 'ALREADY_EXPORTED';
  }
  if(existing)reject();
  atomicState(d,{...s,phase:'exporting'});
  const receipt=await fetchReceipt(s.current);
  const p=join(out,'envelope.json'),tmp=join(out,'.envelope-'+s.current.nonce+'.tmp');
  try{writeNew(tmp,bytes(receipt));linkSync(tmp,p);syncDir(out)}finally{if(statOrNull(tmp))unlinkSync(tmp)}
  const written=checkEnvelope(out,s.current,senderCert);if(!written)reject();
  atomicState(d,{...s,phase:'exported',receipt:written.receipt});
  return 'ENVELOPE_READY';
 });
}
