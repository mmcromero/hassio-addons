import {request as httpsRequest} from 'node:https';
import {checkServerIdentity} from 'node:tls';

const prefix='/internal/kanban-mcp-shared';
const hex64=/^[a-f0-9]{64}$/;
const leaseRE=/^[a-f0-9]{32}$/;
const fail=()=>Error('CENTRAL_KANBAN_UNAVAILABLE');
const MAX=131072;

export function createCentralSharedTransport({origin,id,ca,pin,request=httpsRequest}){
 const remote=new URL(origin);
 if(remote.protocol!=='https:'||remote.port!=='8444'||remote.pathname!=='/'||remote.username||remote.password||
    remote.search||remote.hash||!(/^[a-z0-9]+(?:-[a-z0-9]+)+$/).test(remote.hostname)||!hex64.test(pin??'')||
    !(ca&&id?.cert&&id?.key))throw fail();

 function post(path,body,extra={}){
  const payload=JSON.stringify(body);
  if(Buffer.byteLength(payload)>32768)throw fail();
  return new Promise((resolve,reject)=>{
   const req=request(new URL(path,remote),{ca,cert:id.cert,key:id.key,agent:false,rejectUnauthorized:true,
    minVersion:'TLSv1.2',method:'POST',checkServerIdentity(host,peer){
     return checkServerIdentity(host,peer)||(peer.fingerprint256?.replaceAll(':','').toLowerCase()!==pin?fail():undefined);
    },headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(payload),...extra}},res=>{
    if(![200,202].includes(res.statusCode)){res.destroy();reject(fail());return;}
    let size=0;const pieces=[];
    res.on('data',v=>{size+=v.length;if(size>MAX)res.destroy(fail());else pieces.push(v);});
    res.on('aborted',()=>reject(fail()));
    res.on('error',()=>reject(fail()));
    res.on('end',()=>{try{
     const text=Buffer.concat(pieces).toString('utf8');
     const session=res.headers['mcp-session-id'];
     if(session!==undefined&&!hex64.test(session))throw fail();
     if(res.statusCode===202&&text)throw fail();
     resolve({status:res.statusCode,body:text?JSON.parse(text):null,session_id:session??null});
    }catch{reject(fail());}});
   });
   const timeout=setTimeout(()=>req.destroy(fail()),20000);
   req.on('close',()=>clearTimeout(timeout));
   req.on('error',()=>reject(fail()));
   req.end(payload);
  });
 }
 async function current(){
  const v=await post(prefix+'/status',{});
  if(v.status!==200||!leaseRE.test(v.body?.lease_id??'')||
     !Number.isSafeInteger(v.body?.expires_at)||v.body.expires_at<=Date.now())throw fail();
  return {lease_id:v.body.lease_id,expires_at:v.body.expires_at};
 }
 return {
  current,
  bind(grantId){
   if(!leaseRE.test(grantId))throw fail();
   return async(route,value)=>{
    if(route==='/v1/direct-agent/current'){
     const v=await current();
     if(v.lease_id!==grantId)throw fail();
     return v;
    }
    if(route!=='/v1/direct-agent'||value?.lease_id!==grantId||!(value.session_id===null||hex64.test(value.session_id??''))||
       !value.message||value.message.jsonrpc!=='2.0')throw fail();
    const extra={'x-kanban-direct-grant':grantId,
     ...(value.session_id&&{'Mcp-Session-Id':value.session_id,'MCP-Protocol-Version':'2025-11-25'})};
    return post(prefix,value.message,extra);
   };
  }
 };
}
