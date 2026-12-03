import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {createDirectConsumer} from "./direct-consumer.mjs";
let now=1000,valid=true;
const run=createDirectConsumer({probe:async()=>valid,now:()=>now});
function make(id,ch,expires_at){const bearer=ch.repeat(64);return {lease_id:id.repeat(32),token_hash:createHash("sha256").update(bearer).digest("hex"),expires_at,bearer}}
const a=make("a","b",100000),b=make("c","d",200000);
async function op(v,operation){const {bearer,...meta}=v;return run({operation,...meta,...(operation==="deliver"?{bearer}:{})})}
await op(a,"deliver");assert.throws(()=>run.current());await op(a,"used");assert.equal(run.current().lease_id,a.lease_id);
await op(b,"deliver");assert.equal(run.current().lease_id,a.lease_id);
valid=false;await assert.rejects(op(b,"used"));assert.equal(run.current().lease_id,a.lease_id);
valid=true;await op(b,"used");assert.equal(run.current().lease_id,b.lease_id);
await op(a,"remove");assert.equal(run.current().lease_id,b.lease_id);
assert(!JSON.stringify(run.current()).includes(b.bearer));
now=b.expires_at;assert.throws(()=>run.current());
console.log("CURRENT_LEASE_TEST=PASS");

import {validateDirectPilotGrants,restrictDirectPilotDomain,fixtureBoard} from "./direct-pilot.mjs";
const scope={actor:"homologacao-17",projectId:"poc-kanban-mcp-001",repository:"mmcromero/poc-kanban-mcp-001",repositoryId:"R_kgDOWD-y9Q",operations:["discover","move"]};
assert.deepEqual(validateDirectPilotGrants([],[scope]),[scope]);
assert.throws(()=>validateDirectPilotGrants([scope],[]));
assert.throws(()=>validateDirectPilotGrants([],[{...scope,repositoryId:"R_wrong"}]));
assert.throws(()=>validateDirectPilotGrants([],[{...scope,operations:["create_draft"]}]));
let observed;
const restricted=restrictDirectPilotDomain({dispatch:async s=>{observed=s;return {status:"confirmed"}}});
await restricted.dispatch(scope,"move",{});assert.equal(observed.expectedBoardId,fixtureBoard);
await assert.rejects(restricted.dispatch(scope,"create_draft",{}));
console.log("DIRECT_PILOT_SCOPE_TEST=PASS");
