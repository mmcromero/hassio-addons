import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,writeFileSync,chmodSync,symlinkSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import http from 'node:http';
import {createNativeMetadataServer,readNativeToken} from '../server/metadata-mcp-native.mjs';
import {createMetadataDispatch} from '../server/metadata-tools.mjs';
const token='x'.repeat(43);const id='01234567-89ab-4cde-8123-456789abcdef';
test('protected local credential file only',()=>{
 const d=mkdtempSync(path.join(tmpdir(),'metadata-fixture-'));
 try{
  const file=path.join(d,'key');writeFileSync(file,token+'\n',{mode:0o600});
  assert.equal(readNativeToken(file),token);
  chmodSync(file,0o644);assert.throws(()=>readNativeToken(file));
  chmodSync(file,0o600);symlinkSync(file,path.join(d,'link'));assert.throws(()=>readNativeToken(path.join(d,'link')));
 }finally{rmSync(d,{recursive:true,force:true});}
});
test('native actual local HTTP, exact tools, bearer/host/origin guard and metadata only',async()=>{
 let writes=0;
 const dispatch=createMetadataDispatch({prepare:async()=>{writes++;return {id,state:'awaiting_owner',secret:'never'};},status:async()=>({id,state:'awaiting_owner'}),edit:async()=>({id,state:'awaiting_owner'}),remove:async()=>({id,state:'deleted'})});
 const s=createNativeMetadataServer({dispatch,token});
 await new Promise((resolve,reject)=>{s.once('error',reject);s.listen(0,'127.0.0.1',resolve);});
 async function req(message,override={}){
  const body=JSON.stringify(message);
  return await new Promise((resolve,reject)=>{
   const r=http.request({hostname:'127.0.0.1',port:s.address().port,path:'/mcp',method:'POST',
    headers:{Host:'45c28620-central-de-credenciais:18101',Authorization:'Bearer '+token,'Content-Type':'application/json','Content-Length':Buffer.byteLength(body),...override}},res=>{
     let b='';res.on('data',x=>b+=x);res.on('end',()=>resolve({status:res.statusCode,json:b?JSON.parse(b):null}));});
   r.on('error',reject);r.end(body);
  });
 }
 try{
  const list={jsonrpc:'2.0',id:1,method:'tools/list'};
  assert.equal((await req(list,{Authorization:'Bearer '+('y'.repeat(43))})).status,404);
  assert.equal((await req(list,{Origin:'https://example.invalid'})).status,404);
  assert.equal((await req(list,{Host:'wrong'})).status,404);
  assert.equal((await req({jsonrpc:'2.0',method:'notifications/initialized'})).status,202);
  const tools=(await req(list)).json.result.tools.map(t=>t.name);
  assert.equal(tools.length,4);assert.ok(tools.includes('credential_prepare'));
  const call=await req({jsonrpc:'2.0',id:2,method:'tools/call',params:{name:'credential_prepare',arguments:{name:'Fixture',type:'api_key'}}});
  assert.equal(writes,1);assert.deepEqual(JSON.parse(call.json.result.content[0].text),{id,state:'awaiting_owner'});
  const denied=await req({jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'credential_prepare',arguments:{name:'Fixture',type:'api_key',password:'not-allowed'}}});
  assert.ok(denied.json.error);assert.equal(writes,1);
 }finally{await new Promise(resolve=>s.close(resolve));}
});
