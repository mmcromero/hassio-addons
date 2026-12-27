import {installOnce} from './shared-transfer-install.mjs';
import {mkdtempSync,mkdirSync,rmSync,readFileSync as readFixture,existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import https from 'node:https';
import {readFileSync} from 'node:fs';
import {X509Certificate,createHash,generateKeyPairSync,privateDecrypt,verify,constants,createDecipheriv} from 'node:crypto';
import {consumeEnvelope} from './shared-transfer-receiver.mjs';
import {fetchAndSeal} from './shared-transfer.mjs';
const f=n=>readFileSync(new URL(n,import.meta.url));
const digest=b=>createHash('sha256').update(b).digest('hex');
const pin=fname=>digest(new X509Certificate(f(fname)).raw);
const receiver=generateKeyPairSync('rsa',{modulusLength:3072});
const pub=receiver.publicKey.export({format:'pem',type:'spki'}).toString();
const pubPin=digest(receiver.publicKey.export({format:'der',type:'spki'}));
const token='synthetic-fixture-credential-only';
const identity={cert:f('client.pem'),key:f('client.key'),ca:f('ca.pem')};
let calls=0, wrongShape=false;
const server=https.createServer({cert:f('server.pem'),key:f('server.key'),ca:f('client.pem'),requestCert:true,rejectUnauthorized:true},(req,res)=>{
 let s='';req.on('data',d=>s+=d);req.on('end',()=>{calls++;
 const c=JSON.parse(s),peer=req.socket.getPeerCertificate();
 if(req.url!=='/v1/external-credential'||!req.socket.authorized||digest(peer.raw)!==pin('client.pem')||c.app!=='fixture-consumer'||c.shared_credential!=='fixture-name'){res.writeHead(403);res.end();return}
 res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify({name:wrongShape?'wrong':'fixture-name',version:3,value:token}));
 });
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const request=(url,opts,cb)=>https.request(url,{...opts,lookup:(name,options,done)=>done(null,[{address:'127.0.0.1',family:4}])},cb);
const config={app:'fixture-consumer',credential:'fixture-name',nonce:'a'.repeat(64),origin:'https://45c28620-openbao.local.hass.io:'+server.address().port+'/v1/external-credential',recipientKey:pub,recipientPin:pubPin,serverPin:pin('server.pem'),senderPin:pin('client.pem'),to:'forja-fixture'};
try{
 const env=await fetchAndSeal(config,identity,{request});assert(!JSON.stringify(env).includes(token));assert.equal(env.meta.version,3);
 const {signature,...unsigned}=env;assert(verify('sha256',Buffer.from(JSON.stringify(unsigned)),{key:new X509Certificate(identity.cert).publicKey,padding:constants.RSA_PKCS1_PSS_PADDING,saltLength:32},Buffer.from(signature,'base64')));
 const aad=Buffer.from(JSON.stringify(env.meta));const key=privateDecrypt({key:receiver.privateKey,padding:constants.RSA_PKCS1_OAEP_PADDING,oaepHash:'sha256',oaepLabel:createHash('sha256').update(aad).digest()},Buffer.from(env.wrapped,'base64'));
 const decrypt=createDecipheriv('aes-256-gcm',key,Buffer.from(env.iv,'base64'));decrypt.setAAD(aad);decrypt.setAuthTag(Buffer.from(env.tag,'base64'));assert.equal(Buffer.concat([decrypt.update(Buffer.from(env.ciphertext,'base64')),decrypt.final()]).toString(),token);
 assert(!verify('sha256',Buffer.from(JSON.stringify({...unsigned,meta:{...env.meta,nonce:'b'.repeat(64)}})),{key:new X509Certificate(identity.cert).publicKey,padding:constants.RSA_PKCS1_PSS_PADDING,saltLength:32},Buffer.from(signature,'base64')));
 let before=calls;await assert.rejects(fetchAndSeal({...config,recipientPin:'b'.repeat(64)},identity,{request}),/SHARED_TRANSFER_REJECTED/);assert.equal(calls,before);
 await assert.rejects(fetchAndSeal({...config,senderPin:'b'.repeat(64)},identity,{request}),/SHARED_TRANSFER_REJECTED/);assert.equal(calls,before);
 await assert.rejects(fetchAndSeal({...config,serverPin:'b'.repeat(64)},identity,{request}),/SHARED_TRANSFER_REJECTED/);assert.equal(calls,before);
 await assert.rejects(fetchAndSeal({...config,credential:'other-name'},identity,{request}),/SHARED_TRANSFER_REJECTED/);assert.equal(calls,before+1);
 wrongShape=true;await assert.rejects(fetchAndSeal(config,identity,{request}),/SHARED_TRANSFER_REJECTED/);
 wrongShape=false;const newEnv=await fetchAndSeal(config,identity,{request});const expected={...newEnv.meta};const receiverIdentity={senderCert:identity.cert,receiverKey:receiver.privateKey.export({format:'pem',type:'pkcs8'})};let persisted=false;const result=await consumeEnvelope(newEnv,expected,receiverIdentity,async bytes=>{assert.equal(bytes.toString(),token);persisted=true;return true});assert.equal(result.state,'accepted');assert(persisted);await assert.rejects(consumeEnvelope({...newEnv,meta:{...newEnv.meta,nonce:'b'.repeat(64)}},expected,receiverIdentity,()=>{throw Error('must not run')}));await assert.rejects(consumeEnvelope(newEnv,expected,receiverIdentity,()=>false));const td=mkdtempSync(join(tmpdir(),'transfer-install-'));try{mkdirSync(join(td,'receipt'),{mode:0o700}); const dest=join(td,'token'),receipt=join(td,'receipt','ok.json');const installArgs={env:newEnv,expected,identity:receiverIdentity,destination:dest,receipt,uid:process.getuid(),gid:process.getgid(),validateProvider:async b=>{assert.equal(b.toString(),token);return true}};await assert.rejects(installOnce({...installArgs,validateProvider:async()=>false}));assert(!existsSync(dest));assert.equal((await installOnce(installArgs)).state,'installed');assert.equal(readFixture(dest).toString(),token);assert.equal((await installOnce({...installArgs,validateProvider:()=>{throw Error('replay')}})).state,'already_installed');await assert.rejects(installOnce({...installArgs,expected:{...expected,version:4}}));}finally{rmSync(td,{recursive:true,force:true})}console.log('SHARED_TRANSFER_FIXTURE=PASS mTLS pin grant name recipient signature tamper encryption');
}finally{await new Promise(resolve=>server.close(resolve))}
