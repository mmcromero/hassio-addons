import {createHash,timingSafeEqual} from 'node:crypto';
import {open} from 'node:fs/promises';
import {constants} from 'node:fs';
import {request} from 'node:https';
const hex=/^[a-f0-9]{64}$/;
const name=/^[a-z0-9][a-z0-9_-]{0,79}$/;
const hash=value=>createHash('sha256').update(value).digest('hex');
const check=(ok)=>{if(!ok)throw Error('CREDENTIAL_CONTRACT_REJECTED')};
// Compatible with Python Contract.binding() and prepare_issue(), ASCII scope only.
export function binding(c){
 check([c.id,c.service,c.consumer,c.audience].every(v=>typeof v==='string'&&name.test(v)));
 check(Number.isInteger(c.ttl)&&c.ttl>=60&&c.ttl<=900);
 check(Array.isArray(c.scope)&&c.scope.length>0&&c.scope.every(v=>typeof v==='string'&&/^[a-z0-9:_-]+$/.test(v))&&new Set(c.scope).size===c.scope.length);
 return hash(JSON.stringify([c.id,c.service,c.consumer,c.audience,c.ttl,c.scope]));
}
export function validateLease(c,value,now=Date.now()){
 const {meta:m,token}=value??{};
 check(m&&typeof token==='string'&&hex.test(token)&&hex.test(m.token_hash??''));
 check(m.contract_hash===binding(c)&&m.service===c.service&&m.consumer===c.consumer&&m.audience===c.audience);
 check(/^[a-f0-9]{32}$/.test(m.lease_id??'')&&m.state==='issued');
 check(Number.isSafeInteger(m.issued_at)&&Number.isSafeInteger(m.expires_at)&&m.issued_at<=now&&now<m.expires_at&&m.expires_at-m.issued_at===c.ttl*1000);
 check(timingSafeEqual(Buffer.from(hash(token),'hex'),Buffer.from(m.token_hash,'hex')));
 return token;
}
// Optional external provider: file delivered by trusted provisioner, never env/URL/browser.
// Caller owns the private directory; issuer must atomically replace its file on rotation.
export function privateLeaseProvider(file){
 return async()=>{
  let fd;
  try{
   fd=await open(file,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
   const s=await fd.stat();check(s.isFile()&&s.uid===process.getuid()&&(s.mode&0o077)===0&&s.size>0&&s.size<=8192);
   const buf=Buffer.alloc(8193);const {bytesRead}=await fd.read(buf,0,buf.length,0);check(bytesRead===s.size);
   return JSON.parse(buf.subarray(0,bytesRead).toString('utf8'));
  }catch{throw Error('CREDENTIAL_PROVIDER_UNAVAILABLE')}finally{await fd?.close()}
 };
}
// Trusted policy defines the origin, route allowlist and permitted query names.
// The provider interface is independent of OpenBao. No fallback on rejected credentials.
export function createCredentialHttpClient({contract,origin,ca,routes,getLease,timeout=4000,maxBytes=262144,tlsIdentity}){
 const c=structuredClone(contract);binding(c);
 const base=new URL(origin);check(base.protocol==='https:'&&base.origin===origin&&!base.username&&!base.password&&ca&&Array.isArray(routes)&&routes.length&&typeof getLease==='function');
 check(Number.isInteger(timeout)&&timeout>0&&timeout<=30000&&Number.isInteger(maxBytes)&&maxBytes>0&&maxBytes<=1048576);
 const policies=routes.map(r=>({path:new RegExp(r.path.source,r.path.flags),query:new Set(r.query??[]),limit:r.limit??maxBytes}));
 check(policies.every(r=>r.path.source.startsWith('^')&&r.path.source.endsWith('$')&&!r.path.global&&!r.path.sticky&&Number.isInteger(r.limit)&&r.limit>0&&r.limit<=maxBytes));
 return async(route,query=new URLSearchParams())=>{
  check(typeof route==='string'&&route.startsWith('/')&&!/[?#%\\]/.test(route)&&!route.includes('//')&&!route.split('/').some(x=>x==='.'||x==='..'));
  const policy=policies.find(r=>r.path.test(route));check(policy&&query instanceof URLSearchParams);
  const keys=[...query.keys()];check(keys.length===new Set(keys).size&&keys.every(k=>policy.query.has(k))&&query.toString().length<=4096);
  const url=new URL(route,base);check(url.origin===origin&&url.pathname===route);url.search=query.toString();
  let token;try{token=validateLease(c,await getLease())}catch{throw Error('CREDENTIAL_PROVIDER_UNAVAILABLE')}
  return await new Promise((resolve,reject)=>{
   const fail=()=>reject(Error('CREDENTIAL_HTTPS_FAILED'));
   const req=request(url,{method:'GET',agent:false,ca,rejectUnauthorized:true,cert:tlsIdentity?.cert,key:tlsIdentity?.key,signal:AbortSignal.timeout(timeout),headers:{Authorization:'Bearer '+token,Accept:'application/json'}},res=>{
    if(res.statusCode>=300&&res.statusCode<400){res.destroy();fail();return}
    const chunks=[];let n=0;
    res.on('data',chunk=>{n+=chunk.length;if(n>policy.limit){res.destroy();fail()}else chunks.push(chunk)});
    res.on('error',fail);res.on('aborted',fail);
    res.on('end',()=>{try{check(res.headers['content-type']?.split(';')[0]==='application/json');resolve({status:res.statusCode,body:JSON.parse(Buffer.concat(chunks).toString('utf8'))})}catch{fail()}});
   });req.on('error',fail);req.end();
  });
 };
}
