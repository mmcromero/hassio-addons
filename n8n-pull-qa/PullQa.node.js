'use strict';
// Synthetic POC only. No background task, dynamic URL, shell, or import side effect.
const http=require('node:http'),https=require('node:https'),crypto=require('node:crypto');
const check=(ok)=>{if(!ok)throw Error('QA_REJECTED');};
const hash=s=>crypto.createHash('sha256').update(s,'ascii').digest('hex');
const same=(a,b)=>a&&b&&a.id===b.id&&a.name===b.name&&a.type===b.type&&a.isManaged===false&&a.isGlobal===false;
function request(tls,port,path,method,body,headers,identity){
  return new Promise((resolve,reject)=>{
    const raw=body===undefined?null:JSON.stringify(body);
    const req=(tls?https:http).request({hostname:'127.0.0.1',port,path,method,agent:false,
      headers:{Accept:'application/json',...(raw?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(raw)}:{}),...headers},
      ...(tls?{servername:'localhost',ca:identity.ca,cert:identity.cert,key:identity.key,rejectUnauthorized:true,minVersion:'TLSv1.2'}:{})},res=>{
      let size=0;const chunks=[];res.on('data',c=>{size+=c.length;if(size>262144){res.destroy();reject(Error('QA_LIMIT'));}else chunks.push(c);});
      res.on('error',()=>reject(Error('QA_TRANSPORT')));res.on('end',()=>{try{resolve({status:res.statusCode,body:JSON.parse(Buffer.concat(chunks).toString()||'{}')});}catch{reject(Error('QA_RESPONSE'));}});
    });
    const deadline=setTimeout(()=>req.destroy(Error('QA_TIMEOUT')),8000);req.on('close',()=>clearTimeout(deadline));req.on('error',()=>reject(Error('QA_TRANSPORT')));req.end(raw||undefined);
  });
}
async function run(identity){
  check(typeof identity.apiKey==='string'&&identity.apiKey.length>0&&identity.apiKey.length<=4096);
  const api=(path,method='GET',body,idempotency)=>request(false,45678,'/api/v1/'+path,method,body,{'X-N8N-API-KEY':identity.apiKey,...(idempotency?{'Idempotency-Key':idempotency}:{})});
  const peer=await request(true,18447,'/pull','POST',{}, {}, identity);check(peer.status===200);
  const job=peer.body;
  if(job.action==='idle'){check(Object.keys(job).length===1);return {state:'idle'};}
  check(/^[a-f0-9]{32}$/.test(job.lease_id)&&['issue','remove'].includes(job.action));
  const id=job.lease_id.slice(0,16),meta={id,name:'Disposable Pull QA '+job.lease_id,type:'httpHeaderAuth'};
  const current=await api('credentials/'+id);
  if(job.action==='issue'){
    check(Object.keys(job).sort().join(',')==='action,expires_at,lease_id,token,token_hash');
    check(/^[a-f0-9]{64}$/.test(job.token)&&hash(job.token)===job.token_hash&&Number.isSafeInteger(job.expires_at)&&job.expires_at>Date.now()&&job.expires_at<=Date.now()+900000);
    if(current.status===200){check(same(current.body,meta));return {state:'existing_unproven',credential_id:id};}
    check(current.status===404);
    const schema=await api('credentials/schema/httpHeaderAuth');check(schema.status===200&&schema.body.properties?.name&&schema.body.properties?.value);
    const created=await api('credentials','POST',{...meta,data:{name:'Authorization',value:'Bearer '+job.token}},job.lease_id);
    check([200,201].includes(created.status)&&same(created.body,meta));
    const after=await api('credentials/'+id);check(after.status===200&&same(after.body,meta));
    return {state:'created_unproven',credential_id:id};
  }
  check(Object.keys(job).sort().join(',')==='action,destination_denied,lease_id'&&job.destination_denied===true);
  if(current.status===404)return {state:'absent',credential_id:id};
  check(current.status===200&&same(current.body,meta));
  const deleted=await api('credentials/'+id,'DELETE');check(deleted.status===200&&same(deleted.body,meta));
  check((await api('credentials/'+id)).status===404);return {state:'removed',credential_id:id};
}
class PullQa {
  description={displayName:'Disposable Pull QA',name:'pullQa',group:['transform'],version:1,description:'Synthetic credential pull test only',defaults:{name:'Disposable Pull QA'},inputs:['main'],outputs:['main'],credentials:[{name:'pullQaApi',required:true}],properties:[]};
  async execute(){try{const identity=await this.getCredentials('pullQaApi');return [[{json:await run(identity)}]];}catch{return [[{json:{state:'rejected'}}]];}}
}
exports.PullQa=PullQa;
