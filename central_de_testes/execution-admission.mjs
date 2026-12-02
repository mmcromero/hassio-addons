// Universal policy, independent of application or executor.
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const raw=readFileSync(new URL('./execution-profiles.json',import.meta.url));
const contract=JSON.parse(raw);
export const PROFILE_SHA=createHash('sha256').update(raw).digest('hex');
const id=/^[a-z0-9][a-z0-9._-]{0,79}$/;
const sha=/^[a-f0-9]{64}$/;
export function assessExecution({profile,projectId,artifactDigest,environmentId,runId,observations}){
 const required=contract.profiles[profile]?.required;
 if(!Object.hasOwn(contract.profiles,profile)||!required||![projectId,environmentId,runId].every(x=>typeof x==='string'&&id.test(x))||typeof artifactDigest!=='string'||!/^sha256:[a-f0-9]{64}$/.test(artifactDigest)||!observations||typeof observations!=='object'||Array.isArray(observations))throw Error('execution_contract_invalid');
 const gates=required.map(gate=>{
  const item=Object.hasOwn(observations,gate)?observations[gate]:null;
  const state=item&&contract.states.includes(item.state)?item.state:'UNKNOWN';
  const valid=item&&typeof item.evidenceSha256==='string'&&sha.test(item.evidenceSha256)&&item.projectId===projectId&&item.environmentId===environmentId&&item.runId===runId&&item.artifactDigest===artifactDigest&&item.profileSha256===PROFILE_SHA;
  // A receipt is not authenticated merely because a hash is syntactically valid.
  // Only trusted local evidence collection may invoke this function in production.
  return {gate,state:valid&&state!=='NOT_APPLICABLE'?state:'UNKNOWN',evidenceSha256:valid?item.evidenceSha256:null};
 });
 return {schema:'universal-execution-assessment-v1',profile,profileSha256:PROFILE_SHA,projectId,environmentId,runId,artifactDigest,gates,
  qualified:gates.every(x=>x.state==='PASS'),missing:gates.filter(x=>x.state!=='PASS').map(x=>x.gate)};
}
