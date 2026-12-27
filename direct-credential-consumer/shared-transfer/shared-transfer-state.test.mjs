import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,readFileSync,existsSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {X509Certificate,generateKeyPairSync,sign,constants} from 'node:crypto';
import {stage,exportCurrent,makeAck,deriveNonce} from './shared-transfer-state.mjs';
import {hash,validateContract} from './shared-transfer-contract.mjs';
const root=mkdtempSync(join(tmpdir(),'consumer-renewal-'));
const makeDirs=name=>{const r=join(root,name),d=join(r,'data'),out=join(r,'out');mkdirSync(r,{mode:0o700});mkdirSync(d,{mode:0o700});mkdirSync(out,{mode:0o700});return {d,out}};
const f=n=>readFileSync(n),sender=new X509Certificate(f('client.pem')),senderPin=hash(sender.raw),senderKey=f('client.key');
const receiver=generateKeyPairSync('rsa',{modulusLength:3072}),receiverKey=receiver.privateKey.export({format:'pem',type:'pkcs8'});
const pub=receiver.publicKey.export({format:'pem',type:'spki'}).toString();
const conf={app:'publisher',credential:'worker',nonce:'a'.repeat(64),origin:'https://45c28620-openbao.local.hass.io:18466/v1/external-credential',recipientKey:pub,recipientPin:hash(receiver.publicKey.export({format:'der',type:'spki'})),serverCertificate:f('server.pem').toString(),serverPin:hash(new X509Certificate(f('server.pem')).raw),serverCA:f('ca.pem').toString(),serverCAPin:hash(new X509Certificate(f('ca.pem')).raw),to:'worker'};
const state=d=>JSON.parse(readFileSync(join(d,'transfer-state.json'),'utf8'));
const receipt=cfg=>({schema:1,credential:cfg.credential,app:cfg.app,nonce:cfg.nonce,version:1,sender:senderPin,recipient:cfg.recipientPin,to:cfg.to});
const next=(prev,fields)=>{const v={...conf,...fields};return {...v,nonce:deriveNonce(receipt(prev),v)}};
const newer=next(conf,{credential:'d1',to:'d1'}),third=next(newer,{credential:'third',to:'third'});
const fakeEnvelope=cfg=>{
 const unsigned={meta:receipt(cfg),iv:'synthetic',wrapped:'synthetic',ciphertext:'synthetic',tag:'synthetic'};
 return {...unsigned,signature:sign('sha256',Buffer.from(JSON.stringify(unsigned)),{key:senderKey,padding:constants.RSA_PKCS1_PSS_PADDING,saltLength:32}).toString('base64')};
};
try{
 const {d,out}=makeDirs('new');
 assert.equal(await stage(d,out,conf,sender),'CONTRACT_STAGED');
 assert.equal(await stage(d,out,conf,sender),'ALREADY_STAGED');
 await assert.rejects(stage(d,out,{...conf,credential:'changed'},sender));
 await assert.rejects(stage(d,out,newer,sender));
 let calls=0;
 const exp=()=>exportCurrent(d,out,sender,async cfg=>{calls++;return fakeEnvelope(cfg)});
 assert.equal(await exp(),'ENVELOPE_READY');assert.equal(await exp(),'ALREADY_EXPORTED');assert.equal(calls,1);
 const ack=makeAck(receipt(conf),receiverKey);
 await assert.rejects(stage(d,out,newer,sender));
 await assert.rejects(stage(d,out,{...newer,previousAck:{...ack,signature:'AAAA'}},sender));
 const wrongVersion=makeAck({...receipt(conf),version:2},receiverKey);
 await assert.rejects(stage(d,out,{...newer,nonce:deriveNonce(wrongVersion.receipt,newer),previousAck:wrongVersion},sender));
 assert.equal(state(d).receipt.version,1);assert(existsSync(join(out,'envelope.json')));
 await assert.rejects(stage(d,out,{...newer,app:'wrong-app',previousAck:ack},sender));
 await assert.rejects(stage(d,out,{...newer,nonce:'f'.repeat(64),previousAck:ack},sender));
 await assert.rejects(stage(d,out,{...newer,serverPin:'f'.repeat(64),previousAck:ack},sender));
 assert(existsSync(join(out,'envelope.json')));assert.equal(state(d).current.nonce,conf.nonce);
 assert.equal(await stage(d,out,{...newer,previousAck:ack},sender),'CONTRACT_STAGED');
 assert(!existsSync(join(out,'envelope.json')));assert.equal(state(d).history.length,1);
 assert.equal(state(d).history[0].nonce,conf.nonce);
 assert.equal(await stage(d,out,{...newer,previousAck:ack},sender),'ALREADY_STAGED');
 await assert.rejects(stage(d,out,{...conf,previousAck:ack},sender));
 await assert.rejects(stage(d,out,{...third,previousAck:ack},sender));
 assert.equal(await exp(),'ENVELOPE_READY');
 const ack2=makeAck(receipt(newer),receiverKey);
 assert.equal(await stage(d,out,{...third,previousAck:ack2},sender),'CONTRACT_STAGED');
 assert.equal(state(d).history.length,2);assert.equal(await exp(),'ENVELOPE_READY');assert.equal(calls,3);
 await assert.rejects(stage(d,out,{...newer,previousAck:makeAck(receipt(third),receiverKey)},sender));
 assert.equal(state(d).current.nonce,third.nonce);
 // Archive stays bounded; an old nonce cannot be reused with the current
 // signed receipt even after eviction because nonce derives from predecessor.
 let prev=third;
 for(let i=0;i<18;i++){
  const upcoming=next(prev,{credential:'next-'+i,to:'next-'+i});
  const previousAck=makeAck(receipt(prev),receiverKey);
  assert.equal(await stage(d,out,{...upcoming,previousAck},sender),'CONTRACT_STAGED');
  assert.equal(await exp(),'ENVELOPE_READY');
  prev=upcoming;
 }
 assert.equal(state(d).history.length,16);assert(!state(d).history.some(x=>x.nonce===conf.nonce));
 await assert.rejects(stage(d,out,{...conf,previousAck:makeAck(receipt(prev),receiverKey)},sender));
 // legacy .5 one-time reconciliation requires prior matching receipt metadata + hash
 const legacy=makeDirs('legacy'),old=validateContract(conf,senderPin);
 for(const [n,b] of [['server.pem',old.server.toString()],['server-ca.pem',old.ca.toString()],['transfer.json',JSON.stringify(old.cfg)]])writeFileSync(join(legacy.d,n),b,{mode:0o600});
 await assert.rejects(stage(legacy.d,legacy.out,newer,sender));
 const r=receipt(conf),proof={receipt:r,sha256:hash(Buffer.from(JSON.stringify(r)))};
 await assert.rejects(stage(legacy.d,legacy.out,{...newer,legacyReceipt:{...proof,sha256:'f'.repeat(64)}},sender));
 writeFileSync(join(legacy.out,'envelope.json'),JSON.stringify(fakeEnvelope(conf)),{mode:0o600});
 await assert.rejects(stage(legacy.d,legacy.out,{...newer,legacyReceipt:proof},sender));
 rmSync(join(legacy.out,'envelope.json'));
 assert.equal(await stage(legacy.d,legacy.out,{...newer,legacyReceipt:proof},sender),'CONTRACT_STAGED');
 assert.equal(state(legacy.d).history[0].nonce,conf.nonce);
 await assert.rejects(stage(legacy.d,legacy.out,{...third,legacyReceipt:proof},sender));
 // Failed/ambiguous export cannot be silently overwritten or retried.
 const blocked=makeDirs('blocked');
 await stage(blocked.d,blocked.out,conf,sender);
 await assert.rejects(exportCurrent(blocked.d,blocked.out,sender,async()=>{throw Error('synthetic failure')}));
 await assert.rejects(exportCurrent(blocked.d,blocked.out,sender,async()=>{throw Error('must not call')}));
 await assert.rejects(stage(blocked.d,blocked.out,{...newer,previousAck:ack},sender));
 // Existing files are immutable; stage never touches key/token.
 assert.equal(state(blocked.d).phase,'exporting');
 console.log('SHARED_TRANSFER_RENEWAL=PASS second and third, pending, invalid ACK, replay, legacy receipt, ambiguous export');
}finally{rmSync(root,{recursive:true,force:true})}
