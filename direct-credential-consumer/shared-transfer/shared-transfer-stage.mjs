// Stage a public-metadata transaction; preserve the dedicated sender identity.
import {X509Certificate} from 'node:crypto';
import {hash} from './shared-transfer-contract.mjs';
import {privateDir,privateRead,putImmutable,stage} from './shared-transfer-state.mjs';
const d='/data/shared-transfer',out='/config/shared-transfer';
const reject=()=>{throw Error('SHARED_TRANSFER_STAGE_BLOCKED')};
try{
 privateDir(d);privateDir(out);
 const cert=new X509Certificate(privateRead(d+'/client.pem',16384)),senderPin=hash(cert.raw);
 const mode=process.argv[2];
 if(mode==='prepare'){
  putImmutable(out+'/identity.json',Buffer.from(JSON.stringify({schema:1,fingerprint:senderPin,certificate:cert.toString()})));
  console.log('SHARED_TRANSFER=IDENTITY_READY');
 }else if(mode==='stage'){
  const cfg=JSON.parse(privateRead('/data/shared-transfer-options.json',65536).toString('utf8'));
  const result=await stage(d,out,cfg,cert);
  console.log('SHARED_TRANSFER='+result);
 }else reject();
}catch{console.error('SHARED_TRANSFER=STAGE_BLOCKED');process.exitCode=1}
