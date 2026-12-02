// Read-only qualification of the exact app sandbox. No privilege changes,
// host sockets, host paths, or writes to cgroup. No fixture is started.
import {readFile,readlink,stat,access} from 'node:fs/promises';
import {constants} from 'node:fs';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {verifyFixtureFiles} from './verify-fixture-files.mjs';
const FIXTURE_PIN=Object.freeze(JSON.parse(await readFile(new URL('./fixture-pin.json',import.meta.url),'utf8')));
const exec=promisify(execFile);
const ns=['user','net','mnt','pid','ipc'];
const emptyCaps=s=>['CapEff','CapPrm','CapInh','CapBnd','CapAmb'].every(k=>new RegExp('^'+k+':\\s+0+$','m').test(s));
async function exists(path){try{await stat(path);return true;}catch{return false;}}
async function read(path){try{return await readFile(path,'utf8');}catch{return null;}}
export async function qualifyHost(){
 const status=await read('/proc/self/status')??'';
 const facts={arm64:process.platform==='linux'&&process.arch==='arm64',nonRoot:typeof process.getuid==='function'&&process.getuid()>0,
  noNewPrivileges:/^NoNewPrivs:\s+1$/m.test(status),seccomp:/^Seccomp:\s+2$/m.test(status),emptyCaps:emptyCaps(status),
  dockerSocketAbsent:!await exists('/var/run/docker.sock'),supervisorTokenAbsent:!process.env.SUPERVISOR_TOKEN,
  namespaceTool:await exists('/usr/bin/unshare'),privateNamespaces:false,cgroupDelegation:false,
  fixtureManifestPresent:await exists('/opt/qa/fixture/qa-fixture-manifest.json'),fixtureFilesVerified:false};
 let inventory=null;
 if(facts.fixtureManifestPresent){try{inventory=await verifyFixtureFiles('/opt/qa/fixture',FIXTURE_PIN);facts.fixtureFilesVerified=true;}catch{}}
 // Probe the kernel using only a fixed, harmless child, not arbitrary code.
 // The child is created as an unprivileged user; no setuid or privileged fallback.
 if(facts.nonRoot&&facts.noNewPrivileges&&facts.emptyCaps&&facts.namespaceTool){
  try{
   const outer=Object.fromEntries(await Promise.all(ns.map(async k=>[k,await readlink('/proc/self/ns/'+k)])));
   const {stdout}=await exec('/usr/bin/unshare',['--user','--map-root-user','--mount','--net','--pid','--ipc','--fork','--kill-child=SIGKILL','--mount-proc',process.execPath,'-e',
    "const fs=require('node:fs'),os=require('node:os');const n=['user','net','mnt','pid','ipc'];console.log(JSON.stringify({namespaces:Object.fromEntries(n.map(k=>[k,fs.readlinkSync('/proc/self/ns/'+k)])),interfaces:Object.keys(os.networkInterfaces())}))"
   ],{timeout:5000,maxBuffer:4096,env:{PATH:'/usr/bin:/bin',LANG:'C',HOME:'/tmp'},cwd:'/tmp'});
   const p=JSON.parse(stdout);
   facts.privateNamespaces=ns.every(k=>typeof p.namespaces?.[k]==='string'&&p.namespaces[k]!==outer[k])&&p.interfaces.every(k=>k==='lo');
  }catch(e){facts.namespaceProbeError=e.killed?'timeout':'unshare_denied_or_unavailable';}
 }
 try{await access('/sys/fs/cgroup/cgroup.subtree_control',constants.W_OK);await access('/sys/fs/cgroup/cgroup.procs',constants.W_OK);facts.cgroupDelegation=true;}catch{}
 // Merely writable is not proof of delegation or bounded cleanup.
 const required=['arm64','nonRoot','noNewPrivileges','seccomp','emptyCaps','dockerSocketAbsent','supervisorTokenAbsent','privateNamespaces','cgroupDelegation','fixtureManifestPresent','fixtureFilesVerified'];
 return {schemaVersion:1,kind:'qualification-only',facts,inventory,missing:required.filter(k=>facts[k]!==true),launcherReady:false,processStarted:false};
}
