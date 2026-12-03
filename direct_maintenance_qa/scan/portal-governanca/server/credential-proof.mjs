import {createHash} from "node:crypto";

const leasePattern=/^[a-f0-9]{32}$/;
const hashPattern=/^[a-f0-9]{64}$/;
const modes=new Set(["used","delivered","denied","grant_absent"]);
const observationLifetime=60_000;
const maxObservations=512;

// Keep only short-lived digests, observed on TLS from the configured MCP peer.
export function createCredentialProof(now=Date.now){
 const seen=new Map();
 function observe(req,status){
  const authorization=req.headers.authorization;
  if(typeof authorization!=="string"||!/^Bearer [a-f0-9]{64}$/.test(authorization))return;
  if(status!==200&&status!==401)return;
  const digest=createHash("sha256").update(authorization.slice(7),"ascii").digest("hex");
  const time=now();
  const current=seen.get(digest);
  seen.delete(digest);
  seen.set(digest,{...current,[status===200?"accepted":"denied"]:time});
  if(seen.size>maxObservations)seen.delete(seen.keys().next().value);
 }
 async function verify(request,loadGrants){
  if(!request||Array.isArray(request)||typeof request!=="object"||Object.keys(request).length!==5)return null;
  const {nonce,lease_id,credential_id,token_hash,mode}=request;
  if(typeof nonce!=="string"||typeof lease_id!=="string"||typeof token_hash!=="string"||
     !leasePattern.test(nonce)||!leasePattern.test(lease_id)||credential_id!==lease_id.slice(0,16)||
     !hashPattern.test(token_hash)||!modes.has(mode))return null;
  const time=now();
  const active=(await loadGrants()).some(grant=>grant.tokenHash===token_hash&&grant.expiresAt>time);
  // Independent destination readback; distinct from an observed HTTP 401.
  if(mode==="grant_absent")return !active?{nonce,lease_id,credential_id,observation:mode}:null;
  const observation=seen.get(token_hash);
  if(!observation)return null;
  const fresh=stamp=>Number.isInteger(stamp)&&stamp<=time&&time-stamp<=observationLifetime;
  const accepted=fresh(observation.accepted);
  const denied=fresh(observation.denied)&&observation.denied>=(observation.accepted??0);
  if(!(mode==="used"?active&&accepted:mode==="delivered"?accepted||denied:!active&&denied))return null;
  return {nonce,lease_id,credential_id,observation:mode};
 }
 return {observe,verify};
}
