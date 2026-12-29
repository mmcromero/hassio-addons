import {X509Certificate, randomUUID} from "node:crypto";
import {request} from "node:https";
import {join} from "node:path";
import {sharedReceipt} from "./shared-credentials.mjs";
import {
 actorId, checkPinnedServer, commandTtl, deliveryPath, exact, matches, openDeliveryDatabase,
 operationId, pinOf, readCommand, readPrivateFile, slug, validScope
} from "../clients/delivery-protocol.mjs";

const states = new Set(["confirmed", "refused", "unconfirmed"]);
const scopeOf = ({consumer, credential, purpose}) => ({consumer, credential, purpose});
const receipt = (id, state) => ({id, state});

function sendToConsumer(target, identity, command) {
 const payload = JSON.stringify(command);
 return new Promise(resolve => {
  const req = request(new URL(deliveryPath, target.origin), {
   ...identity, ca:target.ca, rejectUnauthorized:true, agent:false, minVersion:"TLSv1.3",
   checkServerIdentity:checkPinnedServer(target.pin), method:"POST",
   headers:{"Content-Type":"application/json", "Content-Length":Buffer.byteLength(payload)}
  }, async res => {
   if (res.statusCode !== 200 || res.headers["content-type"] !== "application/json") {
    res.destroy();
    return resolve("unconfirmed");
   }
   try {
    const result = await readCommand(res);
    return resolve(exact(result, "state") && states.has(result.state) ? result.state : "unconfirmed");
   } catch {
    return resolve("unconfirmed");
   }
  });
  const timer = setTimeout(() => req.destroy(), 12_000);
  req.once("close", () => clearTimeout(timer));
  req.once("error", () => resolve("unconfirmed"));
  req.end(payload);
 });
}

export async function loadDeliveryTransport(directory) {
 const load = (name, max = 16_384) => readPrivateFile(join(directory, name), max);
 const [config, cert, key, gatewayCa] = await Promise.all([
  load("consumers.json", 32_768), load("central.pem"), load("central-key.pem"), load("gateway.pem")
 ]);
 const gatewayFingerprint = pinOf(new X509Certificate(gatewayCa).raw);
 const entries = JSON.parse(config.toString("utf8"));
 const targets = new Map();
 if (!Array.isArray(entries) || !entries.length || entries.length > 32) throw Error("DELIVERY_CONFIGURATION_INVALID");
 for (const entry of entries) {
  if (!exact(entry, "consumer,origin") || !matches(slug, entry.consumer) || targets.has(entry.consumer) ||
      typeof entry.origin !== "string") throw Error("DELIVERY_CONFIGURATION_INVALID");
  const origin = new URL(entry.origin);
  if (origin.protocol !== "https:" || origin.origin !== entry.origin)
   throw Error("DELIVERY_CONFIGURATION_INVALID");
  const ca = await load(entry.consumer + ".pem");
  const pin = pinOf(new X509Certificate(ca).raw);
  if ([...targets.values()].some(target => target.pin === pin)) throw Error("DELIVERY_CONFIGURATION_INVALID");
  targets.set(entry.consumer, {origin, ca, pin, binding:pinOf(JSON.stringify([origin.origin, pin]))});
 }
 return {targets, identity:{cert,key}, gateway:{ca:gatewayCa, fingerprint:gatewayFingerprint}};
}

export async function createCredentialDelivery({journal, targets, identity, admin, report = () => {}}) {
 const db = await openDeliveryDatabase(journal);
 db.exec(`
  CREATE TABLE IF NOT EXISTS permissions (
   actor TEXT NOT NULL, consumer TEXT NOT NULL, credential TEXT NOT NULL, purpose TEXT NOT NULL,
   principal TEXT NOT NULL, binding TEXT NOT NULL, active INTEGER NOT NULL,
   PRIMARY KEY (actor, consumer, credential, purpose)
  ) STRICT;
  CREATE TABLE IF NOT EXISTS operations (
   actor TEXT NOT NULL, operation TEXT NOT NULL, consumer TEXT NOT NULL, credential TEXT NOT NULL,
   purpose TEXT NOT NULL, id TEXT NOT NULL UNIQUE, state TEXT NOT NULL, created INTEGER NOT NULL,
   PRIMARY KEY (actor, operation)
  ) STRICT;
 `);
 const getPermission = db.prepare("SELECT * FROM permissions WHERE actor=? AND consumer=? AND credential=? AND purpose=?");
 const getOperation = db.prepare("SELECT * FROM operations WHERE actor=? AND operation=?");
 const inProgress = db.prepare("SELECT 1 FROM operations WHERE consumer=? AND state='unconfirmed' AND created>?");
 const record = db.prepare("INSERT OR IGNORE INTO operations VALUES (?, ?, ?, ?, ?, ?, 'unconfirmed', ?)");
 const update = db.prepare("UPDATE operations SET state=? WHERE id=?");
 const updatePermission = db.prepare("INSERT INTO permissions VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET binding=excluded.binding, principal=excluded.principal, active=excluded.active");
 const listPermissions = db.prepare("SELECT actor,consumer,credential,purpose,binding,active FROM permissions ORDER BY consumer, credential, purpose, actor");
 const revokePermission = db.prepare("UPDATE permissions SET active=0 WHERE actor=? AND consumer=? AND credential=? AND purpose=?");
 const history = db.prepare("SELECT id,state,actor,consumer,credential,purpose,created FROM operations ORDER BY created DESC LIMIT 30");

 async function shared(principal) {
  const command = {operation:"shared_list", principal};
  const response = await admin()?.sharedCredentials(command);
  if (response?.status !== 200) throw Error("DELIVERY_OWNER_OR_VAULT_UNAVAILABLE");
  return sharedReceipt(command, response.data).credentials;
 }

 function eligible(records, {consumer, credential, purpose}) {
  return records.some(row => row.name === credential && row.version > 0 &&
   row.scope.includes(purpose) && row.apps.some(grant => grant.app === consumer && grant.active));
 }

 async function manage(principal, input, writesEnabled) {
  const listing = exact(input, "operation") && input.operation === "list";
  if (!listing && (!exact(input, "actor,consumer,credential,operation,purpose") ||
      !matches(actorId, input.actor) || !validScope(input) || !["authorize", "revoke"].includes(input.operation)))
   throw Object.assign(Error(), {status:400, code:"DELIVERY_REQUEST_INVALID"});
  const keys = [input.actor, input.consumer, input.credential, input.purpose];
  if (input.operation === "revoke" && getPermission.get(...keys)?.principal === principal) {
   // The already verified owner may cancel a local grant during a vault outage.
   revokePermission.run(...keys);
   report({stage:"credential_delivery", event:"revoke", actor:input.actor, ...scopeOf(input)});
   return {changed:true};
  }
  // Enforce the same owner identity as shared-grant management at the vault.
  const records = await shared(principal);
  if (listing) return {
   destinations:[...targets.keys()],
   options:records.filter(row=>row.version>0).flatMap(row=>row.apps
    .filter(grant=>grant.active&&targets.has(grant.app))
    .flatMap(grant=>row.scope.map(purpose=>({consumer:grant.app,credential:row.name,purpose})))),
   permissions:listPermissions.all().map(({binding,active,...row}) =>
    ({...row, active:active === 1 && targets.get(row.consumer)?.binding === binding, available:eligible(records,row)})),
   history:history.all(), writable:writesEnabled
  };
  const {actor, consumer, credential, purpose} = input;
  if (input.operation === "revoke") {
   revokePermission.run(...keys);
  } else {
   const target = targets.get(consumer);
   if (!writesEnabled || !target || !eligible(records,input) || listPermissions.all().length >= 256 && !getPermission.get(...keys))
    throw Object.assign(Error(), {status:409, code:"DELIVERY_PERMISSION_UNAVAILABLE"});
   updatePermission.run(...keys, principal, target.binding, 1);
  }
  report({stage:"credential_delivery", event:input.operation, actor, consumer, credential, purpose});
  return {changed:true};
 }

 function status(actor, id) {
  if (!matches(actorId, actor) || !matches(operationId, id)) return {state:"denied"};
  const row = getOperation.get(actor, id);
  return row ? receipt(row.id, row.state) : {state:"unknown"};
 }

 async function use(actor, input) {
  if (!matches(actorId, actor) || !exact(input, "consumer,credential,operationId,purpose") ||
      !validScope(input) || !matches(operationId, input.operationId)) return {state:"denied"};
  const {consumer, credential, purpose, operationId:id} = input;
  const prior = getOperation.get(actor, id);
  if (prior) return prior.consumer === consumer && prior.credential === credential && prior.purpose === purpose ?
   receipt(prior.id, prior.state) : {state:"conflict"};
  const deny = state => {
   report({stage:"credential_delivery", event:state, actor});
   return {state};
  };
  const permission = getPermission.get(actor, consumer, credential, purpose);
  const target = targets.get(consumer);
  if (permission?.active !== 1 || target?.binding !== permission.binding) return deny("denied");
  try {
   if (!eligible(await shared(permission.principal),input)) return deny("denied");
  } catch {
   return deny("unavailable");
  }
  const now = Date.now();
  if (inProgress.get(consumer, now - commandTtl)) return {state:"busy"};
  const requestId = randomUUID();
  if (!record.run(actor,id,consumer,credential,purpose,requestId,now).changes) return {state:"conflict"};
  const command = {...scopeOf(input), id:requestId, deadline:now + commandTtl};
  const state = await sendToConsumer(target, identity, command);
  update.run(state,requestId);
  report({stage:"credential_delivery", event:state, id:requestId, actor, consumer, credential, purpose});
  return receipt(requestId,state);
 }
 return {manage,use,status,close:()=>db.close()};
}
