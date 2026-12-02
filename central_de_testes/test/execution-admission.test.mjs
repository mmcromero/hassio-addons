import {test} from 'node:test';
import assert from 'node:assert/strict';
import {assessExecution,PROFILE_SHA} from '../execution-admission.mjs';
import {readFileSync} from 'node:fs';
const c=JSON.parse(readFileSync(new URL('../execution-profiles.json',import.meta.url)));
function make(projectId,profile){
 const x={profile,projectId,environmentId:'lab-arm64',runId:'run-1',artifactDigest:'sha256:'+'1'.repeat(64),observations:{}};
 for(const k of c.profiles[profile].required)x.observations[k]={state:'PASS',evidenceSha256:'2'.repeat(64),projectId,environmentId:x.environmentId,runId:x.runId,artifactDigest:x.artifactDigest,profileSha256:PROFILE_SHA};
 return x;
}
test('same profile contract evaluates different project identities without code changes',()=>{for(const p of ['artesao-digital','avisaqui'])assert.equal(assessExecution(make(p,'browser-qa')).qualified,true);});
test('offline build is not a browser qualification',()=>{const x=make('avisaqui','offline-build');assert.equal(assessExecution(x).qualified,true);x.profile='browser-qa';assert.equal(assessExecution(x).qualified,false);});
test('mandatory gate cannot be omitted, not applicable, copied across runs or spoofed by an unbound hash',()=>{for(const patch of [{state:'FAIL'},{state:'NOT_APPLICABLE'},{runId:'old'},{projectId:'other'},{artifactDigest:'sha256:'+'3'.repeat(64)},{profileSha256:'0'.repeat(64)},{evidenceSha256:'invalid'}]){const x=make('artesao-digital','browser-qa');Object.assign(x.observations.privateNetwork,patch);assert.equal(assessExecution(x).qualified,false);}const x=make('artesao-digital','browser-qa');delete x.observations.hostMetrics;assert(assessExecution(x).missing.includes('hostMetrics'));});
test('reject unknown profile and tag instead of digest',()=>{assert.throws(()=>assessExecution({...make('avisaqui','offline-build'),profile:'toString'}));assert.throws(()=>assessExecution({...make('avisaqui','offline-build'),artifactDigest:'latest'}));});
