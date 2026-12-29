// Dedicated private, metadata-only MCP. Never proxies the vault/UI or a provider.
import http from 'node:http';
import https from 'node:https';
import {timingSafeEqual} from 'node:crypto';
import {openSync,closeSync,fstatSync,readFileSync,constants} from 'node:fs';
import {actorId, matches, pinOf} from '../clients/delivery-protocol.mjs';
const TOKEN=/^[A-Za-z0-9_-]{43}$/;
const HOST='45c28620-central-de-credenciais:18101';
const METHODS=new Set(['initialize','notifications/initialized','ping','tools/list','tools/call']);
const TOOLS=new Set(['credential_prepare','credential_request_status','credential_edit','credential_delete','credential_list','credential_capabilities']);
const USE_TOOLS=new Set(['credential_use','credential_use_status']);
const equal=(a,b)=>{if(typeof a!=='string')return false;const aa=Buffer.from(a),bb=Buffer.from(b);return aa.length===bb.length&&timingSafeEqual(aa,bb);};
function peerOk(peer){
 const p=(peer||'').replace(/^::ffff:/,'');
 if(p==='::1'||p==='127.0.0.1')return true;
 const a=p.split('.').map(Number);
 return a.length===4&&a.every(x=>Number.isInteger(x)&&x>=0&&x<=255)&&(a[0]===10||a[0]===172&&a[1]>=16&&a[1]<=31||a[0]===192&&a[1]===168);
}
export function readNativeToken(file,uid=process.getuid()){
 const fd=openSync(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{
  const s=fstatSync(fd);
  if(!s.isFile()||s.uid!==uid||s.nlink!==1||(s.mode&0o077)!==0||![43,44].includes(s.size))throw Error('NATIVE_CREDENTIAL_INVALID');
  const b=readFileSync(fd);const raw=b.toString('ascii').replace(/\n$/,'');
  if(b.length!==s.size||!TOKEN.test(raw)||!b.equals(Buffer.from(raw+(b.length===44?'\n':''),'ascii')))throw Error('NATIVE_CREDENTIAL_INVALID');
  return raw;
 }finally{closeSync(fd);}
}
function send(res,status,value){const body=value===null?'':JSON.stringify(value);res.writeHead(status,{'Cache-Control':'no-store','Content-Type':'application/json; charset=utf-8','Content-Length':Buffer.byteLength(body)});res.end(body);}
async function readMessage(req){
 if(req.headers['content-type']?.split(';')[0]!=='application/json')throw Error('BAD_CONTENT_TYPE');
 const declaration=req.headers['content-length'];
 if(declaration!==undefined&&(!/^\d+$/.test(declaration)||Number(declaration)>65536))throw Error('REQUEST_TOO_LARGE');
 const chunks=[];let size=0;for await(const chunk of req){size+=chunk.length;if(size>65536)throw Error('REQUEST_TOO_LARGE');chunks.push(chunk);}
 try{return JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{throw Error('BAD_JSON');}
}
export function createNativeMetadataServer({dispatch,token,onRequest=()=>{},tls}={}){
 if(typeof dispatch!=='function'||!TOKEN.test(token||''))throw Error('NATIVE_CONFIGURATION_INVALID');
 const host=tls?'45c28620-central-de-credenciais:18102':HOST;
 const handler=async(req,res)=>{
  // No public host port, no ingress route, no Origin, fixed private DNS name,
  // private peer address and dedicated bearer. The HTTP gateway never accepts
  // a raw provider/vault credential.
  if(req.method!=='POST'||req.url!=='/mcp'||req.headers.host?.toLowerCase()!==host||
      req.headers.origin!==undefined||req.headers['x-ingress-path']!==undefined||
      !peerOk(req.socket.remoteAddress)||!equal(req.headers.authorization,'Bearer '+token))
     return send(res,404,{error:'not_found'});
  const peer=tls&&req.socket.getPeerCertificate().raw;
  if(tls&&(!req.socket.authorized||!peer||pinOf(peer)!==tls.fingerprint))
     return send(res,404,{error:'not_found'});
  let msg;
  try{
   msg=await readMessage(req);
   if(!msg||Array.isArray(msg)||msg.jsonrpc!=='2.0'||!METHODS.has(msg.method)||
       (msg.method!=='notifications/initialized'&&!(Number.isSafeInteger(msg.id)||typeof msg.id==='string'&&msg.id.length<=200)))
     return send(res,400,{jsonrpc:'2.0',id:null,error:{code:-32600,message:'Invalid request'}});
   const use=msg.method==='tools/call'&&USE_TOOLS.has(msg.params?.name);
   const actors=req.headersDistinct['x-credential-actor']??[];
   if(msg.method==='tools/call'&&(!msg.params||!(TOOLS.has(msg.params.name)||use&&tls&&actors.length===1&&matches(actorId,actors[0]))||Object.keys(msg.params).some(k=>!['name','arguments'].includes(k))))
     return send(res,200,{jsonrpc:'2.0',id:msg.id,error:{code:-32602,message:'Tool denied'}});
   const result=await dispatch(msg,use?actors[0]:undefined);
   onRequest();
   if(result===undefined){res.writeHead(202,{'Cache-Control':'no-store'});return res.end();}
   const out=JSON.stringify(result);
   if(out.includes(token)||Buffer.byteLength(out)>131072)throw Error('RESULT_BLOCKED');
   return send(res,200,result);
  }catch(error){return send(res,error.message==='REQUEST_TOO_LARGE'?413:400,{jsonrpc:'2.0',id:msg?.id??null,error:{code:-32603,message:'Metadata request not confirmed'}});}
 };
 return tls?https.createServer({...tls,requestCert:true,rejectUnauthorized:true,minVersion:'TLSv1.3'},handler):http.createServer(handler);
}
export function openNativeTransport({dispatch,mode='qualification',tokenFile,credentialState='missing',report=()=>{},tls}){
 const tools=tls?[...TOOLS,...USE_TOOLS]:[...TOOLS];
 let server=null,configured=false,ready=false,connected=false,state='MCP_NATIVE_DISABLED';
 function publish(code){state=code;report({stage:tls?'credential_delivery_mcp':'metadata_mcp',code,credentialState});}
 async function start(){
  if(mode!=='universal'){publish('MCP_NATIVE_DISABLED');return;}
  if(credentialState!=='protected'){publish('MCP_NATIVE_CREDENTIAL_REQUIRED');return;}
  try{
   const token=readNativeToken(tokenFile);configured=true;
   server=createNativeMetadataServer({dispatch,token,tls,onRequest:()=>{connected=true;state='MCP_NATIVE_REQUEST_RECEIVED';}});
   server.requestTimeout=30000;server.headersTimeout=10000;server.keepAliveTimeout=1500;server.maxHeadersCount=32;
   await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(tls?18102:18101,'0.0.0.0',resolve);});
   ready=true;publish('MCP_NATIVE_READY');
   server.on('error',()=>{ready=false;connected=false;publish('MCP_NATIVE_UNAVAILABLE');});
  }catch{ready=false;connected=false;publish('MCP_NATIVE_UNAVAILABLE');}
 }
 async function stop(){if(server?.listening){await new Promise(resolve=>server.close(resolve));}ready=false;connected=false;}
 return {start,stop,status:()=>({mode,tunnelId:'',tunnelState:state,configured,ready,connected,credentialState,clientErrorCode:null,tools})};
}
