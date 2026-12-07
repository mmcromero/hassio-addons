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

export function readMcpPolicy(raw,targets){
 const v=JSON.parse(raw);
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

export function sharedMcpHandler({targets,domain,loadPolicy,sendJson,readJson,now=Date.now}){
 if(typeof domain?.dispatch!=='function')throw invalid();
 const verified=new WeakMap();
 const handleRpc=createKanbanMcpHandler({domain,readJson,sendJson,now,authenticatePeer:req=>verified.get(req)});
 return async (req,res)=>{
  const deny=()=>sendJson(res,403,{error:{code:'MCP_ACCESS_DENIED'}},{'Cache-Control':'no-store'});
  if(req.method!=='POST'||![rpc,statusPath].includes(req.url)||!req.socket.authorized||
     req.headers.origin!==undefined||req.headers['x-ingress-path']!==undefined||req.headers.authorization!==undefined)return deny();
  try{
   const raw=req.socket.getPeerCertificate()?.raw;
   if(!raw)return deny();
   const {grant,boardId,gatewayFingerprint}=readMcpPolicy(await loadPolicy(),targets);
   if(!timingSafeEqual(Buffer.from(hash(raw),'hex'),Buffer.from(gatewayFingerprint,'hex'))||grant.expiresAt<=now())return deny();
   const authenticated={...grant,expectedBoardId:boardId};
   const grantId=hash(JSON.stringify(authenticated)).slice(0,32);
   if(req.url===statusPath){
    const input=await readJson(req,64);
    if(!exact(input,''))return deny();
    return sendJson(res,200,{lease_id:grantId,expires_at:grant.expiresAt},{'Cache-Control':'no-store'});
   }
   if(req.headers['x-kanban-direct-grant']!==grantId)return deny();
   verified.set(req,authenticated);
   return await handleRpc(req,res);
  }catch{return sendJson(res,503,{error:{code:'MCP_UNAVAILABLE'}},{'Cache-Control':'no-store'});}
 };
}

export async function createSharedMcpServer({directory,targets,domain,sendJson,readJson}){
 const info=await lstat(directory);
 if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw invalid();
 const bytes=name=>readPrivate(path.join(directory,name),65536);
 const [cert,key,ca]=await Promise.all(['server.pem','server-key.pem','gateway-ca.pem'].map(bytes));
 const loadPolicy=()=>readPrivate(path.join(directory,'grant.json'),4096).then(v=>v.toString('utf8'));
 readMcpPolicy(await loadPolicy(),targets);
 const handler=sharedMcpHandler({targets,domain,loadPolicy,sendJson,readJson});
 return https.createServer({cert,key,ca,minVersion:'TLSv1.2',requestCert:true,rejectUnauthorized:true},handler);
}
