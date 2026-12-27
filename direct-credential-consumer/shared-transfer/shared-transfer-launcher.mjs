// One-shot runtime; no listener. State/ACK prohibit blind replay.
import {X509Certificate} from 'node:crypto';
import {fetchAndSeal} from './shared-transfer.mjs';
import {privateDir,privateRead,exportCurrent} from './shared-transfer-state.mjs';
import {validateChain} from './shared-transfer-contract.mjs';
const dir='/data/shared-transfer',output='/config/shared-transfer';
try{
 privateDir(dir);privateDir(output);
 const cert=privateRead(dir+'/client.pem',16384);
 const result=await exportCurrent(dir,output,new X509Certificate(cert),async cfg=>{
  const ca=privateRead(dir+'/server-ca.pem',16384),leaf=privateRead(dir+'/server.pem',16384);
  const {serverCAPin,...requestConfig}=cfg;
  validateChain(leaf,ca,cfg.serverPin,serverCAPin,cfg.origin);
  return fetchAndSeal(requestConfig,{cert,key:privateRead(dir+'/client-key.pem',16384),ca});
 });
 console.log('SHARED_TRANSFER='+result);
}catch{console.error('SHARED_TRANSFER=BLOCKED');process.exitCode=1}
