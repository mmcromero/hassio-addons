import {test} from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {createMetadataDispatch} from '../server/metadata-tools.mjs';
import {createMetadataInternalServer} from '../server/metadata-mcp-internal.mjs';
import {createNativeMetadataServer,openNativeTransport} from '../server/metadata-mcp-native.mjs';
test('legacy catalog is unchanged and native metadata listener is independently authenticated',async()=>{
 const olderToken='L'.repeat(43),newToken='N'.repeat(43);
 const ops={prepare:async()=>{throw Error('unexpected write')},status:async()=>({state:'awaiting_owner'}),edit:async()=>{throw Error('unexpected write')},remove:async()=>{throw Error('unexpected write')}};
 const legacyDispatch=createMetadataDispatch(ops),nativeDispatch=createMetadataDispatch({...ops,inventory:async()=>({items:[]}),capabilities:()=>({metadataWritesEnabled:false})});
 const legacy=createMetadataInternalServer({dispatch:legacyDispatch,token:olderToken});
 const native=createNativeMetadataServer({dispatch:nativeDispatch,token:newToken});
 const open=s=>new Promise(resolve=>s.listen(0,'127.0.0.1',resolve));
 const close=s=>new Promise(resolve=>s.close(resolve));
 const post=(s,path,headers)=>new Promise((resolve,reject)=>{const req=http.request({hostname:'127.0.0.1',port:s.address().port,path,method:'POST',headers:{...headers,'content-type':'application/json'},agent:false},res=>{let b='';res.on('data',x=>b+=x);res.on('end',()=>resolve({status:res.statusCode,json:b?JSON.parse(b):null}));});req.on('error',reject);req.end(JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/list'}));});
 await open(legacy);await open(native);
 try{
  const old=await post(legacy,'/dispatch',{'x-central-mcp-internal-token':olderToken});
  const newer=await post(native,'/mcp',{host:'45c28620-central-de-credenciais:18101',authorization:'Bearer '+newToken});
  assert.equal(old.status,200);assert.equal(newer.status,200);
  const oldNames=old.json.result.tools.map(t=>t.name).sort(),newNames=newer.json.result.tools.map(t=>t.name).sort();
  assert.deepEqual(oldNames,['credential_delete','credential_edit','credential_prepare','credential_request_status']);
  assert.deepEqual(newNames,[...oldNames,'credential_capabilities','credential_list'].sort());
  assert.equal((await post(legacy,'/dispatch',{'x-central-mcp-internal-token':newToken})).status,404);
  assert.equal((await post(native,'/mcp',{host:'45c28620-central-de-credenciais:18101',authorization:'Bearer '+olderToken})).status,404);
  const disabled=openNativeTransport({dispatch:nativeDispatch,mode:'qualification',tokenFile:'/unused'});await disabled.start();assert.equal(disabled.status().ready,false);
  assert.equal((await post(legacy,'/dispatch',{'x-central-mcp-internal-token':olderToken})).status,200);
 }finally{await close(native);await close(legacy);}
});
