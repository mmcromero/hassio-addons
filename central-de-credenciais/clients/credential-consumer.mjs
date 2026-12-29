// Embed this listener in the destination application, alongside its shared OpenBao reader.
import {createServer} from "node:https";
import {
 commandTtl, deliveryPath, exact, fingerprint, matches, openDeliveryDatabase,
 operationId, pinOf, readCommand, validScope
} from "./delivery-protocol.mjs";

export async function createCredentialConsumer({identity, centralFingerprint, consumer, journal, reader, purposes}) {
 if (!matches(fingerprint, centralFingerprint) || typeof reader?.read !== "function")
  throw Error("DELIVERY_CONSUMER_CONFIG");
 const handlers = new Map();
 for (const {credential, purpose, use} of purposes) {
  if (!validScope({consumer, credential, purpose}) || typeof use !== "function" || handlers.has(purpose))
   throw Error("DELIVERY_CONSUMER_CONFIG");
  handlers.set(purpose, {credential, use});
 }
 const db = await openDeliveryDatabase(journal);
 db.exec("CREATE TABLE IF NOT EXISTS claims (id TEXT PRIMARY KEY, deadline INTEGER NOT NULL) STRICT");
 const claim = db.prepare("INSERT OR IGNORE INTO claims VALUES (?, ?)");
 // Retain the receipt beyond the maximum command age and ordinary clock corrections.
 const prune = db.prepare("DELETE FROM claims WHERE deadline < ?");
 const server = createServer({...identity, minVersion:"TLSv1.3", requestCert:true, rejectUnauthorized:true}, async (req, res) => {
  const respond = (status, value) => {
   res.writeHead(status, {"Content-Type":"application/json", "Cache-Control":"no-store"});
   res.end(JSON.stringify(value));
  };
  const peer = req.socket.getPeerCertificate().raw;
  if (!req.socket.authorized || !peer || pinOf(peer) !== centralFingerprint ||
      req.method !== "POST" || req.url !== deliveryPath || req.headers.origin !== undefined ||
      req.headers["content-type"] !== "application/json")
   return respond(404, {error:"denied"});
  let command;
  try {
   command = await readCommand(req);
  } catch {
   return respond(400, {error:"invalid"});
  }
  const now = Date.now();
  if (!exact(command, "consumer,credential,deadline,id,purpose") || !validScope(command) ||
      command.consumer !== consumer || !matches(operationId, command.id) ||
      !Number.isSafeInteger(command.deadline) || command.deadline <= now || command.deadline > now + commandTtl)
   return respond(400, {error:"invalid"});
  const handler = handlers.get(command.purpose);
  if (!handler || handler.credential !== command.credential) return respond(200, {state:"refused"});
  try {
   prune.run(now - 86_400_000);
   if (!claim.run(command.id, command.deadline).changes) return respond(200, {state:"unconfirmed"});
  } catch {
   return respond(200, {state:"unconfirmed"});
  }
  try {
   const {value, version} = await reader.read(command.credential);
   if (Date.now() >= command.deadline) return respond(200, {state:"refused"});
   // Only the destination handler sees the value. Never relay its result or error.
   const used = await handler.use({value, version, id:command.id, deadline:command.deadline});
   return respond(200, {state:used === true ? "confirmed" : "refused"});
  } catch {
   return respond(200, {state:"unconfirmed"});
  }
 });
 server.requestTimeout = 5000;
 server.headersTimeout = 3000;
 server.setTimeout(15_000, socket => socket.destroy());
 server.once("close", () => db.close());
 return server;
}
