import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import https from 'node:https';
import {execFileSync} from 'node:child_process';
import {X509Certificate} from 'node:crypto';
import {prepareCatalogMcp} from '../server/automatic-kanban-identity.mjs';
import {createSharedMcpServer} from '../server/shared-mcp.mjs';
const HOST='45c28620-central-kanban',rpc='/internal/kanban-mcp-shared';
async function cert(d,stem,san,{expired=false}={}){
 const key=path.join(d,stem+'.key'),pem=path.join(d,stem+'.pem');
 execFileSync('openssl',['req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN='+san,'-addext','subjectAltName=DNS:'+san,'-addext','basicConstraints=critical,CA:FALSE','-addext','keyUsage=critical,digitalSignature,keyEncipherment','-addext','extendedKeyUsage=clientAuth','-keyout',key,'-out',pem],{stdio:'ignore'});
 if(expired){
  const csr=path.join(d,stem+'.csr'),ext=path.join(d,stem+'.ext');
  await (await import('node:fs/promises')).writeFile(ext,'subjectAltName=DNS:'+san+'\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=clientAuth\n');
  execFileSync('openssl',['req','-new','-key',key,'-subj','/CN='+san,'-out',csr],{stdio:'ignore'});
  execFileSync('openssl',['x509','-req','-in',csr,'-signkey',key,'-days','0','-extfile',ext,'-out',pem],{stdio:'ignore'});
 }
 const c=await readFile(pem);return {cert:c,key:await readFile(key),der:new X509Certificate(c).raw.toString('base64')};
}
test('legacy and universal private mTLS peers share owner catalog, but never lease/session; wrong SAN denied',async()=>{
 const d=await mkdtemp(path.join(tmpdir(),'kanban-dual-fixture-'));
 let server;
 try{
  const legacy=await cert(d,'legacy','45c28620-kanban-chatgpt-gateway'),universal=await cert(d,'universal','mcp-universal'),bad=await cert(d,'wrong','wrong.invalid');
  const partial=await prepareCatalogMcp(d,legacy.der,['discover'],bad.der);
  assert.deepEqual(partial.peerStatus,{legacy:'active',universal:'rejected_invalid_or_expired'});
  assert.equal(partial.policies.length,1);
  await assert.rejects(prepareCatalogMcp(d,universal.der,['discover']));
  const initial=await prepareCatalogMcp(d,legacy.der,['discover']);assert.equal(typeof initial.tls.ca,'string');
  const transport=await prepareCatalogMcp(d,legacy.der,['discover'],universal.der);
  assert.equal(transport.policies.length,2);assert.equal(initial.publicProof.fingerprint,transport.publicProof.fingerprint);
  const readJson=async req=>{let s='';for await(const x of req)s+=x;return JSON.parse(s)};
  const sendJson=(res,status,body,headers={})=>{res.writeHead(status,{'content-type':'application/json',...headers});res.end(JSON.stringify(body))};
  server=await createSharedMcpServer({directory:d,targets:[],domain:{dispatch:async()=>{throw Error('No mutation allowed')}},transport,readJson,sendJson,catalog:{list:async()=>({targets:[]}),resolve:async()=>null}});
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)});
  const post=(identity,url,body,headers={})=>new Promise((resolve,reject)=>{
   const req=https.request({hostname:'127.0.0.1',port:server.address().port,servername:HOST,path:url,method:'POST',ca:transport.tls.cert,cert:identity.cert,key:identity.key,headers:{'content-type':'application/json',...headers},agent:false},res=>{
    let s='';res.on('data',x=>s+=x);res.on('end',()=>resolve({status:res.statusCode,json:s?JSON.parse(s):null,headers:res.headers}));
   });req.on('error',reject);req.end(JSON.stringify(body));
  });
  const l=await post(legacy,rpc+'/status',{});const u=await post(universal,rpc+'/status',{});
  assert.equal(l.status,200);assert.equal(u.status,200);assert.notEqual(l.json.lease_id,u.json.lease_id);
  await assert.rejects(post(bad,rpc+'/status',{}));
  const init={jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25'}};
  assert.equal((await post(universal,rpc,init,{'x-kanban-direct-grant':l.json.lease_id})).status,403);
  const ok=await post(legacy,rpc,init,{'x-kanban-direct-grant':l.json.lease_id});assert.equal(ok.status,200);
  const sid=ok.headers['mcp-session-id'];
  const headers={'x-kanban-direct-grant':l.json.lease_id,'mcp-session-id':sid,'mcp-protocol-version':'2025-11-25'};
  const ready=await post(legacy,rpc,{jsonrpc:'2.0',method:'notifications/initialized'},headers);assert.equal(ready.status,202);
  assert.equal((await post(universal,rpc,{jsonrpc:'2.0',id:2,method:'tools/list'}, {...headers,'x-kanban-direct-grant':u.json.lease_id})).status,403);
  const listed=await post(legacy,rpc,{jsonrpc:'2.0',id:3,method:'tools/list'},headers);assert.equal(listed.status,200);assert.equal(listed.json.result.tools[0].name,'kanban_discover');
 }finally{if(server?.listening)await new Promise(resolve=>server.close(resolve));await rm(d,{recursive:true,force:true});}
});

test('expired or explicitly removed legacy peer never interrupts valid Universal peer',async()=>{
 const d=await mkdtemp(path.join(tmpdir(),'kanban-independent-fixture-'));
 let server;
 try{
  const legacy=await cert(d,'legacy','45c28620-kanban-chatgpt-gateway'),expired=await cert(d,'expired','45c28620-kanban-chatgpt-gateway',{expired:true}),universal=await cert(d,'universal','mcp-universal');
  assert.ok(Date.parse(new X509Certificate(expired.cert).validTo)<=Date.now());
  const initial=await prepareCatalogMcp(d,legacy.der,['discover'],universal.der);
  const duplicate=await cert(d,'duplicate','45c28620-kanban-chatgpt-gateway,DNS:mcp-universal');
  await assert.rejects(prepareCatalogMcp(d,duplicate.der,['discover'],duplicate.der),e=>e.peerStatus.legacy==='rejected_duplicate_identity'&&e.peerStatus.universal==='rejected_duplicate_identity');
  for(const [candidate,expected] of [[expired.der,'rejected_invalid_or_expired'],['','not_configured']]){
   const transport=await prepareCatalogMcp(d,candidate,['discover'],universal.der);
   assert.deepEqual(transport.peerStatus,{legacy:expected,universal:'active'});
   assert.equal(transport.policies.length,1);
   assert.equal(initial.publicProof.fingerprint,transport.publicProof.fingerprint);
   const readJson=async req=>{let s='';for await(const x of req)s+=x;return JSON.parse(s)};
   const sendJson=(res,status,body,headers={})=>{res.writeHead(status,{'content-type':'application/json',...headers});res.end(JSON.stringify(body))};
   server=await createSharedMcpServer({directory:d,targets:[],domain:{dispatch:async()=>{throw Error('No mutation allowed')}},transport,readJson,sendJson,catalog:{list:async()=>({targets:[]}),resolve:async()=>null}});
   await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)});
   const post=identity=>new Promise((resolve,reject)=>{
    const req=https.request({hostname:'127.0.0.1',port:server.address().port,servername:HOST,path:rpc+'/status',method:'POST',ca:transport.tls.cert,cert:identity.cert,key:identity.key,headers:{'content-type':'application/json'},agent:false},res=>{res.resume();res.on('end',()=>resolve(res.statusCode))});req.on('error',reject);req.end('{}');
   });
   assert.equal(await post(universal),200);
   await assert.rejects(post(legacy));await assert.rejects(post(expired));
   await new Promise(resolve=>server.close(resolve));server=null;
  }
  await assert.rejects(prepareCatalogMcp(d,expired.der,['discover'],''),e=>e.peerStatus.legacy==='rejected_invalid_or_expired'&&e.peerStatus.universal==='not_configured');
 }finally{if(server?.listening)await new Promise(resolve=>server.close(resolve));await rm(d,{recursive:true,force:true});}
});
