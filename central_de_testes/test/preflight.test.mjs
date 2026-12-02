import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,rm,symlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {verifyFixtureFiles} from '../verify-fixture-files.mjs';
const hash=b=>createHash('sha256').update(b).digest('hex');
test('physical inventory verifies files and rejects missing, unexpected, changed and linked files',async()=>{
 const root=await mkdtemp(join(tmpdir(),'qa-preflight-'));
 try{
  const targetSha='d2b13d1dd8c0a0772966ad65ce02eb61aa143d26',platform='linux/arm64';
  const data=Buffer.from('synthetic');
  const raw=JSON.stringify({schemaVersion:1,targetSha,platform,nodeMajor:24,files:[{path:'hello.txt',size:data.length,sha256:hash(data)}]});
  const pin={targetSha,platform,files:1,bytes:data.length,manifestSha256:hash(raw)};
  const f=join(root,'hello.txt');await writeFile(join(root,'qa-fixture-manifest.json'),raw);await writeFile(f,data);
  assert.equal((await verifyFixtureFiles(root,pin)).files,1);
  await writeFile(join(root,'extra'),'x');await assert.rejects(verifyFixtureFiles(root,pin));await rm(join(root,'extra'));
  await writeFile(f,'modified!');await assert.rejects(verifyFixtureFiles(root,pin));await rm(f);
  await assert.rejects(verifyFixtureFiles(root,pin));await symlink('qa-fixture-manifest.json',f);await assert.rejects(verifyFixtureFiles(root,pin));
 }finally{await rm(root,{recursive:true,force:true});}
});
