import https from 'node:https';
import path from 'node:path';
import {lstat} from 'node:fs/promises';
import {createHash,timingSafeEqual} from 'node:crypto';
import {readPrivate} from './credential-admin.mjs';
import {createKanbanMcpHandler, parseKanbanGrants} from './kanban-mcp.mjs';
import {agentOperations} from './kanban-agent.mjs';

const pinRE=/^[a-f0-9]{64}$/;
const boardRE=/^PVT_[A-Za-z0-9_=-]{1,100}$/;
const operations=new Set(agentOperations);
const rpc='/internal/kanban-mcp-shared';
const statusPath=rpc+'/status';
const hash=v=>createHash('sha256').update(v).digest('hex');
const exact=(v,k)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
const invalid=()=>Error('SHARED_MCP_CONFIGURATION');

export function readMcpPolicy(raw,targets,{catalog=false}={}){
 const v=JSON.parse(raw);
 if(v?.mode==='owner-catalog'){
  if(!catalog||!exact(v,'actor,expiresAt,gatewayFingerprint,mode,operations')||
    v.actor!=='mmcromero'||!pinRE.test(v.gatewayFingerprint??'')||
    !Number.isSafeInteger(v.expiresAt)||!Array.isArray(v.operations)||!v.operations.length||
    new Set(v.operations).size!==v.operations.length||!v.operations.every(op=>operations.has(op)))throw invalid();
  return {gatewayFingerprint:v.gatewayFingerprint,grant:{actor:v.actor,expiresAt:v.expiresAt,
    operations:v.operations,tokenHash:v.gatewayFingerprint,catalog:true}};
 }
 if(!exact(v,'actor,boardId,expiresAt,gatewayFingerprint,operations,projectId,repository,repositoryId')||
    !pinRE.test(v.gatewayFingerprint??'')||!boardRE.test(v.boardId??'')||
    !Array.isArray(v.operations)||!v.operations.every(op=>operations.has(op))||
    !targets.some(t=>t.projectId===v.projectId&&t.repository===v.repository))throw invalid();
 const {boardId,gatewayFingerprint,...scope}=v;
 // The existing MCP session binding uses tokenHash internally. No bearer with
 // this value is accepted: this handler only authenticates the TLS peer.
 const [grant]=parseKanbanGrants(JSON.stringify({version:1,grants:[{...scope,tokenHash:gatewayFingerprint}]}));
 return {grant,boardId,gatewayFingerprint};
}

function readPeerPolicies(raw,targets,{catalog=false}={}){
 const data=JSON.parse(raw);
 if(!Array.isArray(data))return [readMcpPolicy(raw,targets,{catalog})];
 if(!catalog||data.length<1||data.length>2||data.some(p=>p?.mode!=='owner-catalog'))throw invalid();
 const peers=data.map(p=>readMcpPolicy(JSON.stringify(p),targets,{catalog}));
 if(new Set(peers.map(p=>p.gatewayFingerprint)).size!==peers.length)throw invalid();
 return peers;
}
export function sharedMcpHandler({targets,domain,loadPolicy,sendJson,readJson,now=Date.now,
 catalog,runWithCredentials=action=>action()}){
 if(typeof domain?.dispatch!=='function')throw invalid();
 const verified=new WeakMap();
 const handleRpc=createKanbanMcpHandler({domain,readJson,sendJson,now,catalog,authenticatePeer:req=>verified.get(req)});
 return async (req,res)=>{
  const deny=()=>sendJson(res,403,{error:{code:'MCP_ACCESS_DENIED'}},{'Cache-Control':'no-store'});
  if(req.method!=='POST'||![rpc,statusPath].includes(req.url)||!req.socket.authorized||
     req.headers.origin!==undefined||req.headers['x-ingress-path']!==undefined||req.headers.authorization!==undefined)return deny();
  try{
   const raw=req.socket.getPeerCertificate()?.raw;
   if(!raw)return deny();
   const pins=readPeerPolicies(await loadPolicy(),targets,{catalog:!!catalog});
   const peer=pins.find(p=>timingSafeEqual(Buffer.from(hash(raw),'hex'),Buffer.from(p.gatewayFingerprint,'hex')));
   if(!peer||peer.grant.expiresAt<=now())return deny();
   const {grant,boardId}=peer;
   const authenticated=boardId?{...grant,expectedBoardId:boardId}:grant;
   const grantId=hash(JSON.stringify(authenticated)).slice(0,32);
   if(req.url===statusPath){
    const input=await readJson(req,64);
    if(!exact(input,''))return deny();
    return sendJson(res,200,{lease_id:grantId,expires_at:grant.expiresAt},{'Cache-Control':'no-store'});
   }
   if(req.headers['x-kanban-direct-grant']!==grantId)return deny();
   verified.set(req,authenticated);
   return await runWithCredentials(()=>handleRpc(req,res));
  }catch{return sendJson(res,503,{error:{code:'MCP_UNAVAILABLE'}},{'Cache-Control':'no-store'});}
 };
}

export async function createSharedMcpServer({directory,targets,domain,sendJson,readJson,catalog,runWithCredentials,transport}){
 let settings,loadPolicy;
 if(transport){
  if(!catalog||transport.policy?.mode!=='owner-catalog')throw invalid();
  settings=transport.tls;
  loadPolicy=async()=>JSON.stringify(transport.policies||transport.policy);
 }else{
  const info=await lstat(directory);
  if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw invalid();
  const bytes=name=>readPrivate(path.join(directory,name),65536);
  const [cert,key,ca]=await Promise.all(['server.pem','server-key.pem','gateway-ca.pem'].map(bytes));
  settings={cert,key,ca};
  loadPolicy=()=>readPrivate(path.join(directory,'grant.json'),4096).then(v=>v.toString('utf8'));
 }
 readPeerPolicies(await loadPolicy(),targets,{catalog:!!catalog});
 const handler=sharedMcpHandler({targets,domain,loadPolicy,sendJson,readJson,catalog,runWithCredentials});
 return https.createServer({...settings,minVersion:'TLSv1.2',requestCert:true,rejectUnauthorized:true},handler);
}
