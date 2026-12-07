import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import {createCentralSharedTransport} from '../../scripts/central-kanban-shared-transport.mjs';

const origin='https://home-assistant-central-kanban:8444';
const id={key:'fixture-key',cert:'fixture-cert'}, ca='fixture-ca', pin='f'.repeat(64);
const grantId='a'.repeat(32), sessionId='b'.repeat(64), otherGrant='c'.repeat(32);
let sent=[], grant=grantId;
function fakeRequest(url,options,handle){
 const req=new EventEmitter();
 req.destroy=e=>{req.emit('error',e);req.emit('close');};
 req.end=body=>queueMicrotask(()=>{
  const msg=JSON.parse(body);
  sent.push({url,options,msg});
  const response=new EventEmitter();
  response.destroy=()=>response.emit('close');
  const status=url.pathname.endsWith('/status');
  const note=msg.method==='notifications/initialized';
  response.headers=status||note?{}:{'mcp-session-id':sessionId};
  response.statusCode=note?202:200;
  handle(response);
  if(!note)response.emit('data',Buffer.from(JSON.stringify(status?{lease_id:grant,expires_at:Date.now()+60000}:{jsonrpc:'2.0',id:msg.id,result:{}})));
  response.emit('end');req.emit('close');
 });
 return req;
}
const create=(props={})=>createCentralSharedTransport({origin,id,ca,pin,request:fakeRequest,...props});
for(const candidate of ['http://ha-central:8444','https://example.com:8444','https://ha-central:443',
 'https://someone@ha-central:8444','https://ha-central:8444/other','https://ha-central:8444?x=1'])
 assert.throws(()=>create({origin:candidate}));
const client=create(), send=client.bind(grantId);
assert.equal((await send('/v1/direct-agent/current',{})).lease_id,grantId);
assert.equal(sent[0].url.pathname,'/internal/kanban-mcp-shared/status');
assert.equal(sent[0].options.rejectUnauthorized,true);
assert.equal(sent[0].options.ca,ca);
await assert.rejects(()=>send('/not-whitelisted',{}));
await assert.rejects(()=>send('/v1/direct-agent',{lease_id:otherGrant}));
const state=await send('/v1/direct-agent',{lease_id:grantId,session_id:null,message:{jsonrpc:'2.0',id:1,method:'initialize'}});
assert.equal(state.session_id,sessionId);
assert.equal(sent[1].options.headers['x-kanban-direct-grant'],grantId);
assert.equal(sent[1].options.headers.Authorization,undefined);
assert.equal(sent[1].url.pathname,'/internal/kanban-mcp-shared');
const note=await send('/v1/direct-agent',{lease_id:grantId,session_id:sessionId,message:{jsonrpc:'2.0',method:'notifications/initialized'}});
assert.equal(note.status,202);
assert.equal(sent[2].options.headers['Mcp-Session-Id'],sessionId);
assert.equal(sent[2].options.headers['MCP-Protocol-Version'],'2025-11-25');
grant=otherGrant;
await assert.rejects(()=>send('/v1/direct-agent/current',{}));
assert.equal((await client.bind(otherGrant)('/v1/direct-agent/current',{})).lease_id,otherGrant);
console.log('CENTRAL_READ_TRANSPORT=PASS');
