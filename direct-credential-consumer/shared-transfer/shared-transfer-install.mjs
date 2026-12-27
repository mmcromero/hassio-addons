// Root-operated one-shot recipient. Receipt is metadata only; no reprocessing after token file exists.
import {lstatSync,openSync,fstatSync,closeSync,writeFileSync,readFileSync,fsyncSync,fchownSync,linkSync,unlinkSync,mkdirSync,rmdirSync,constants} from 'node:fs';
import {dirname,basename,join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {makeAck} from './shared-transfer-state.mjs';
import {consumeEnvelope} from './shared-transfer-receiver.mjs';
const reject=()=>{throw Error('SHARED_TRANSFER_INSTALL_BLOCKED')};
function statOrNull(p){try{return lstatSync(p)}catch(e){if(e.code==='ENOENT')return null;throw e}}
function readPrivate(p,uid,max){const fd=openSync(p,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);try{const s=fstatSync(fd);if(!s.isFile()||s.nlink!==1||s.uid!==uid||(s.mode&0o077)||s.size<1||s.size>max)reject();return readFileSync(fd)}finally{closeSync(fd)}}
function syncDir(p){const fd=openSync(p,constants.O_RDONLY|constants.O_DIRECTORY|constants.O_NOFOLLOW);try{fsyncSync(fd)}finally{closeSync(fd)}}
function publish(p,bytes,uid,gid){
 const d=dirname(p),stage=join(d,'.'+basename(p)+'.'+randomBytes(12).toString('hex'));
 const fd=openSync(stage,constants.O_WRONLY|constants.O_CREAT|constants.O_EXCL|constants.O_NOFOLLOW,0o600);
 try{try{writeFileSync(fd,bytes);fchownSync(fd,uid,gid);fsyncSync(fd)}finally{closeSync(fd)}linkSync(stage,p);syncDir(d)}finally{unlinkSync(stage)}
 syncDir(d);
}
export async function installOnce({env,expected,identity,destination,receipt,uid,gid,validateProvider}){
 const own=process.getuid(),dir=dirname(destination);
 // Actual production wrapper requires root; fixture can use its own disposable uid.
 const d=lstatSync(dir),r=lstatSync(dirname(receipt));
 if(!d.isDirectory()||d.uid!==own||(d.mode&0o022)||!r.isDirectory()||r.uid!==own||(r.mode&0o077))reject();
 const expectedReceipt={schema:1,credential:expected.credential,app:expected.app,nonce:expected.nonce,version:expected.version,sender:expected.sender,recipient:expected.recipient,to:expected.to};
 const existing=statOrNull(destination);
 if(existing){
  const rec=statOrNull(receipt);if(!rec)reject();
  if(!existing.isFile()||existing.uid!==uid||existing.gid!==gid||existing.nlink!==1||(existing.mode&0o077))reject();
  if(!readPrivate(receipt,own,4096).equals(Buffer.from(JSON.stringify(expectedReceipt))))reject();
  return {state:'already_installed',version:expected.version,ack:makeAck(expectedReceipt,identity.receiverKey)};
 }
 const lock=receipt+'.lock';mkdirSync(lock,{mode:0o700});
 try{
  if(statOrNull(destination)||statOrNull(receipt))reject();
  await consumeEnvelope(env,expected,identity,async (value)=>{
   if(await validateProvider(value)!==true)return false;
   // The first successful provider check reserves the exact destination. Never overwrite.
   publish(destination,value,uid,gid);
   return true;
  });
  publish(receipt,Buffer.from(JSON.stringify(expectedReceipt)),own,process.getgid());
  return {state:'installed',version:expected.version,ack:makeAck(expectedReceipt,identity.receiverKey)};
 }finally{rmdirSync(lock)}
}
