import {createHash} from "node:crypto";
import {constants} from "node:fs";
import {lstat, open} from "node:fs/promises";
import {createRequire} from "node:module";
import {dirname} from "node:path";
import {checkServerIdentity} from "node:tls";

export const slug = /^[a-z0-9][a-z0-9_-]{0,79}$/;
export const purposeId = /^[a-z0-9][a-z0-9:_-]{0,79}$/;
export const actorId = /^[A-Za-z0-9_-]{1,64}$/;
export const operationId = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
export const fingerprint = /^[a-f0-9]{64}$/;
export const deliveryPath = "/internal/v1/credential-use";
export const commandTtl = 15_000;
export const matches = (pattern, value) => typeof value === "string" && pattern.test(value);
export const exact = (value, keys) => value && typeof value === "object" && !Array.isArray(value) &&
 Object.keys(value).sort().join(",") === keys;
export const validScope = ({consumer, credential, purpose}) =>
 matches(slug, consumer) && matches(slug, credential) && matches(purposeId, purpose);
export const pinOf = raw => createHash("sha256").update(raw).digest("hex");
const requireNative = createRequire(import.meta.url);

export function checkPinnedServer(pin) {
 return (host, certificate) => checkServerIdentity(host, certificate) ||
  (certificate.raw && pinOf(certificate.raw) === pin ? undefined : Error("DELIVERY_PEER_DENIED"));
}

export async function readPrivateFile(file, limit) {
 const handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
 try {
  const info = await handle.stat();
  if (!info.isFile() || info.uid !== process.getuid() || info.nlink !== 1 ||
      info.mode & 0o077 || info.size < 1 || info.size > limit) throw Error("DELIVERY_FILE_INVALID");
  const buffer = Buffer.alloc(limit + 1);
  const {bytesRead} = await handle.read(buffer, 0, buffer.length, 0);
  if (bytesRead !== info.size) throw Error("DELIVERY_FILE_INVALID");
  return buffer.subarray(0, bytesRead);
 } finally {
  await handle.close();
 }
}

export async function openDeliveryDatabase(file) {
 const dir = await lstat(dirname(file));
 if (!dir.isDirectory() || dir.uid !== process.getuid() || dir.mode & 0o077) throw Error("DELIVERY_DIRECTORY_INVALID");
 const handle = await open(file, constants.O_WRONLY | constants.O_CREAT | constants.O_NOFOLLOW | constants.O_NONBLOCK, 0o600);
 try {
  const info = await handle.stat();
  if (!info.isFile() || info.uid !== process.getuid() || info.nlink !== 1 || info.mode & 0o077)
   throw Error("DELIVERY_DATABASE_INVALID");
 } finally {
  await handle.close();
 }
 const {DatabaseSync} = requireNative("node:sqlite");
 const db = new DatabaseSync(file);
 db.exec("PRAGMA busy_timeout=5000; PRAGMA journal_mode=DELETE; PRAGMA synchronous=FULL;");
 return db;
}

export async function readCommand(stream, max = 4096) {
 const chunks = [];
 let size = 0;
 for await (const chunk of stream) {
  size += chunk.length;
  if (size > max) throw Error("DELIVERY_MESSAGE_TOO_LARGE");
  chunks.push(chunk);
 }
 return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}
