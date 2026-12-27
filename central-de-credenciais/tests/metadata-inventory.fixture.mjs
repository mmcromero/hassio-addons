import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {createMetadataDispatch} from '../server/metadata-tools.mjs';
import {createNativeMetadataServer} from '../server/metadata-mcp-native.mjs';
const tid='11111111-1111-4111-8111-111111111111',tid2='22222222-2222-4222-8222-222222222222';
const fixture={integrity:'valid',items:[{id:tid,name:'Provider A',type:'api_key',provider:'Example',service:'Fixture',environment:'local',expiresAt:'2027-01-01',status:'active',vaultState:'stored',vaultItemId:'private-ref',vaultItemName:'private/path',vaultVersion:9,secret:'hidden-value',notes:'private-notes',account:'private-account'},
{id:tid2,name:'Provider B',type:'password',provider:'Example',service:'Fixture',environment:'local',expiresAt:'',status:'unknown',vaultState:'not_stored'}],audit:[{private:'not-exposed'}]};
test('private HTTP inventory projects only metadata and reports actual write gate',async()=>{
 let allowed=false,writes=0;
 const dispatch=createMetadataDispatch({inventory:async()=>fixture,capabilities:async()=>({metadataWritesEnabled:allowed}),status:async()=>({id:tid,state:'stored',secret:'hidden'}),
 prepare:async()=>{writes++;throw Object.assign(Error(),{code:'METADATA_WRITES_DISABLED'})},edit:async()=>{throw Error('not in test')},remove:async()=>{throw Error('not in test')}});
 const token='x'.repeat(43);
 const server=createNativeMetadataServer({dispatch,token});
 try{
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve)});
  const req=(body,extra={})=>new Promise((resolve,reject)=>{
   const r=http.request({host:'127.0.0.1',port:server.address().port,path:'/mcp',method:'POST',headers:{Host:'45c28620-central-de-credenciais:18101','content-type':'application/json',Authorization:'Bearer '+token,...extra}},res=>{
    let s='';res.on('data',x=>s+=x);res.on('end',()=>resolve({status:res.statusCode,json:s?JSON.parse(s):null}));
   });r.on('error',reject);r.end(JSON.stringify(body));
  });
  const call=(name,args={})=>req({jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:args}});
  const list=await req({jsonrpc:'2.0',id:1,method:'tools/list'});assert.equal(list.json.result.tools.length,6);
  const first=await call('credential_list',{limit:1});assert.equal(first.status,200);
  const data=JSON.parse(first.json.result.content[0].text);
  assert.deepEqual(Object.keys(data.items[0]).sort(),['id','name','type','provider','service','environment','expiresAt','status','storageState'].sort());
  assert.equal(data.total,2);assert.equal(data.nextOffset,1);assert.equal(data.metadataWritesEnabled,false);assert.equal(data.source,'registered_metadata');
  const raw=JSON.stringify(first);for(const key of ['private-ref','private/path','hidden-value','private-notes','private-account','vaultItem','vaultVersion'])assert.ok(!raw.includes(key));
  const second=JSON.parse((await call('credential_list',{query:'Provider B'})).json.result.content[0].text);assert.equal(second.total,1);assert.equal(second.items[0].id,tid2);
  assert.ok((await call('credential_list',{query:'private-ref'})).json.result.content[0].text.includes('"total":0'));
  assert.ok((await call('credential_list',{limit:51})).json.error);assert.ok((await call('credential_list',{secret:'x'})).json.error);
  let cap=JSON.parse((await call('credential_capabilities')).json.result.content[0].text);assert.deepEqual(cap,{metadataWritesEnabled:false,management:'empty_requests_only',secretValuesAvailable:false,storageProof:'registered_metadata_only'});
  allowed=true;cap=JSON.parse((await call('credential_capabilities')).json.result.content[0].text);assert.equal(cap.metadataWritesEnabled,true);
  assert.equal((await req({jsonrpc:'2.0',id:1,method:'tools/list'},{Authorization:'Bearer '+'z'.repeat(43)})).status,404);
  assert.equal(writes,0);
 }finally{if(server.listening)await new Promise(resolve=>server.close(resolve));}
});
