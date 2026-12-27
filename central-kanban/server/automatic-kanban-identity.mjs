// Local transport identities only; provider tokens never enter Supervisor options.
import {X509Certificate,createPrivateKey,createPublicKey} from 'node:crypto';
import {execFile} from 'node:child_process';
import {lstat,mkdtemp,rename,rm} from 'node:fs/promises';
import {checkServerIdentity,connect} from 'node:tls';
import {isIP} from 'node:net';
import {promisify} from 'node:util';
import path from 'node:path';
import {readPrivate} from './credential-admin.mjs';
import {createSharedCredentialReader} from './shared-credential.mjs';
import {operationCredentials} from './shared-project-credentials.mjs';

const cn='45c28620-central-kanban';
const gw='45c28620-kanban-chatgpt-gateway';
const universalGw='mcp-universal';
const invalid=()=>Error('KANBAN_TRANSPORT_CONFIGURATION');
const fingerprint=x=>x.fingerprint256.replaceAll(':','').toLowerCase();
const clientUse='1.3.6.1.5.5.7.3.2';
const serverUse='1.3.6.1.5.5.7.3.1';
const exec=promisify(execFile);
const ownedDir=async d=>{
 const info=await lstat(d);
 if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw invalid();
};
function peerCert(bytes,host,use){
 const x=new X509Certificate(bytes);
 if(x.ca||!x.keyUsage?.includes(use)||x.checkHost(host,{subject:'never',wildcards:false})!==host||
    Date.parse(x.validFrom)>Date.now()||Date.parse(x.validTo)<=Date.now())throw invalid();
 return x;
}
function peerPin({hostname,port,ca,cert,key}){
 return new Promise((resolve,reject)=>{
  const s=connect({host:hostname,...(!isIP(hostname)&&{servername:hostname}),port:Number(port||443),
   ca,cert,key,rejectUnauthorized:true,minVersion:'TLSv1.2',
   checkServerIdentity:(_,peer)=>checkServerIdentity(hostname,peer)});
  s.once('secureConnect',()=>{
   const raw=s.getPeerCertificate()?.raw;
   s.destroy();
   if(!raw)reject(invalid());else resolve(fingerprint(new X509Certificate(raw)));
  });
  s.once('error',()=>reject(invalid()));
  s.setTimeout(7000,()=>s.destroy(invalid()));
 });
}
export async function reuseKanbanIdentity(directory){
 await ownedDir(directory);
 const get=(name,n)=>readPrivate(path.join(directory,name),n);
 const [raw,ca,cert,key]=await Promise.all([get('origin',512),...['ca.pem','client.pem','client-key.pem'].map(n=>get(n,65536))]);
 // Use exactly the owner-provisioned private binding already used by the
 // old connection; don't assume its local DNS alias or a non-default port.
 const boundOrigin=raw.toString('utf8').trim(),origin=new URL(boundOrigin);
 if(origin.protocol!=='https:'||origin.origin!==boundOrigin)throw Error('KANBAN_EXISTING_VAULT_ORIGIN_INVALID');
 const x=new X509Certificate(cert);
 if(Date.parse(x.validFrom)>Date.now()||Date.parse(x.validTo)<=Date.now()||
    !x.publicKey.export({type:'spki',format:'der'}).equals(createPublicKey(createPrivateKey(key)).export({type:'spki',format:'der'})))
   throw Error('KANBAN_EXISTING_VAULT_IDENTITY_INVALID');
 let transport;
 const app='central-kanban';
 const access=operationCredentials({reader:{async read(name){
  if(!transport){
   transport=peerPin({hostname:origin.hostname,port:origin.port,ca,cert,key}).then(serverFingerprint=>
    createSharedCredentialReader({origin:origin.href,ca,cert,key,app,serverFingerprint}))
    .catch(error=>{transport=null;throw error;});
  }
  return (await transport).read(name);
 }},repositoryRead:'github-repository-read',projectsWrite:'github-projects-write'});
 return {access,fingerprint:fingerprint(x)};
}
function ownerGateway(value,host){
 if(typeof value!=='string'||value.length>8192||!/^[A-Za-z0-9+/]+={0,2}$/.test(value))throw invalid();
 return peerCert(Buffer.from(value,'base64'),host,clientUse);
}
export async function prepareCatalogMcp(data,gatewayDer,operations,universalDer=''){
 // Two independently pinned service identities; never trust arbitrary SANs,
 // reuse the previous gateway's private key, or remove the legacy peer.
 const gateways=[],peerStatus={legacy:'not_configured',universal:'not_configured'};
 for(const [peer,value,host] of [['legacy',gatewayDer,gw],['universal',universalDer,universalGw]]){
  if(!value)continue;
  try{
   const x=ownerGateway(value,host);
   gateways.push(x);peerStatus[peer]='active';
  }catch{peerStatus[peer]='rejected_invalid_or_expired';}
 }
 if(new Set(gateways.map(fingerprint)).size!==gateways.length){
  // Shared certificate would defeat independent identity and revocation.
  peerStatus.legacy=peerStatus.universal='rejected_duplicate_identity';
  const error=invalid();error.peerStatus=peerStatus;throw error;
 }
 if(!gateways.length){
  const error=invalid();error.peerStatus=peerStatus;throw error;
 }
 const directory=path.join(data,'mcp-catalog-identity');
 try{await ownedDir(directory);}catch(e){
  if(e?.code!=='ENOENT')throw e;
  const work=await mkdtemp(path.join(data,'.mcp-catalog-'));
  try{
   await exec('openssl',['req','-x509','-newkey','rsa:3072','-nodes','-days','365','-subj','/CN='+cn,
    '-addext','subjectAltName=DNS:'+cn,'-addext','basicConstraints=critical,CA:FALSE',
    '-addext','keyUsage=critical,digitalSignature,keyEncipherment','-addext','extendedKeyUsage=serverAuth',
    '-out',path.join(work,'server.pem'),'-keyout',path.join(work,'server-key.pem')],{timeout:25000});
   // OpenSSL writes public certs as 0644; keep all these files private.
   const {chmod}=await import('node:fs/promises');
   await chmod(path.join(work,'server.pem'),0o600);
   await rename(work,directory);
  }finally{await rm(work,{recursive:true,force:true});}
 }
 await ownedDir(directory);
 const [cert,key]=await Promise.all(['server.pem','server-key.pem'].map(n=>readPrivate(path.join(directory,n),65536)));
 const server=peerCert(cert,cn,serverUse);
 const policies=gateways.map(gateway=>({mode:'owner-catalog',actor:'mmcromero',expiresAt:Math.min(Date.parse(gateway.validTo),Date.parse(server.validTo)),
  gatewayFingerprint:fingerprint(gateway),operations}));
 return {tls:{cert,key,ca:gateways.length===1?gateways[0].toString():gateways.map(gateway=>gateway.toString())},policy:policies[0],policies,
  peerStatus,publicProof:{fingerprint:fingerprint(server),der:server.raw.toString('base64')}};
}
