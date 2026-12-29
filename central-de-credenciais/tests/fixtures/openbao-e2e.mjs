// Invoked by the disposable OpenBao integration test, which owns the TLS listener.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import path from "node:path";
import {createCredentialCatalog} from "../../server/credential-catalog.mjs";
import {storeOwnerCredential} from "../../server/credential-inventory.mjs";
import {configureExternalProfileAdmin} from "../../server/external-profile-admin.mjs";
import {readOwnerInventory} from "../../server/inventory-read.mjs";
import {configureOpenBaoConnection,ensureCentralClientIdentity} from "../../server/openbao-identity.mjs";

const [stage,root,serverCertificate]=process.argv.slice(2);
const directory=path.join(root,"central");
const principal="a".repeat(32);
const value="synthetic-openbao-e2e-value";

if(stage==="identity"){
 const identity=await ensureCentralClientIdentity(directory,{allowedRoot:root});
 console.log(JSON.stringify({certificate:identity.certificate,fingerprint:identity.fingerprint}));
}else{
 assert.equal(stage,"inventory");
 const certificate=await readFile(serverCertificate,"utf8");
 const configured=await configureOpenBaoConnection(directory,certificate,{allowedRoot:root});
 assert.equal(configured.origin,"https://45c28620-openbao:18447");
 const lookup=(hostname,options,callback)=>{
  assert.equal(hostname,"45c28620-openbao");
  if(options.all)callback(null,[{address:"127.0.0.1",family:4}]);
  else callback(null,"127.0.0.1",4);
 };
 const operations=[];
 const client=await configureExternalProfileAdmin(directory,{lookup});
 const externalProfileAdmin={async ownerInventory(input){
  operations.push(input.operation);
  return client.ownerInventory(input);
 }};
 const initial=await readOwnerInventory(externalProfileAdmin,principal);
 assert.equal(initial.status.state,"ready");
 assert.equal(initial.status.write_enabled,true);
 assert.equal(initial.status.risk_state,"MONITOR_UNAVAILABLE");
 assert.ok(initial.status.vault_state===undefined||initial.status.vault_state==="unlocked");
 assert.deepEqual(initial.items,[]);
 const catalogPath=path.join(root,"catalog.json");
 const catalog=createCredentialCatalog({filePath:catalogPath});
 const result=await storeOwnerCredential({catalog,externalProfileAdmin,principal,secret:value,
  input:{name:"Synthetic OpenBao record",type:"api_key",provider:"fixture"}});
 assert.deepEqual(result.vault,{state:"stored",version:1});
 const reloaded=await configureExternalProfileAdmin(directory,{lookup});
 const readback=await readOwnerInventory({ownerInventory(input){
  operations.push(input.operation);
  return reloaded.ownerInventory(input);
 }},principal);
 assert.deepEqual(readback.items,[{id:result.item.vaultItemId,credential:"cred-"+result.item.id.replaceAll("-",""),
  label:"Synthetic OpenBao record",state:"stored"}]);
 assert.deepEqual(operations,["inventory_list","inventory_list","inventory_register","inventory_list",
  "inventory_store","inventory_list","inventory_list"]);
 assert.equal((await reloaded.ownerInventory({operation:"inventory_list",principal:"b".repeat(32)})).status,409);
 assert.ok(!(await readFile(catalogPath,"utf8")).includes(value));
 assert.ok(!JSON.stringify(readback).includes(value));
 console.log("CENTRAL_OPENBAO_REAL_MTLS=PASS (empty, register, store once, lost response reconciled, KV v2 v1, reload/readback, owner denial)");
}
