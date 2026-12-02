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
const independent=[['net','--net'],['mnt','--mount'],['pid','--pid'],['ipc','--ipc']];
const emptyCaps=s=>['CapEff','CapPrm','CapInh','CapBnd','CapAmb'].every(k=>new RegExp('^'+k+':\\s+0+$','m').test(s));
async function exists(path){try{await stat(path);return true;}catch{return false;}}
async function read(path){try{return await readFile(path,'utf8');}catch{return null;}}
export async function qualifyHost(){
 const status=await read('/proc/self/status')??'';
 const facts={arm64:process.platform==='linux'&&process.arch==='arm64',nonRoot:typeof process.getuid==='function'&&process.getuid()>0,
  noNewPrivileges:/^NoNewPrivs:\s+1$/m.test(status),seccomp:/^Seccomp:\s+2$/m.test(status),emptyCaps:emptyCaps(status),
  dockerSocketAbsent:!await exists('/var/run/docker.sock'),supervisorTokenAbsent:!process.env.SUPERVISOR_TOKEN,
  namespaceTool:await exists('/usr/bin/unshare'),setprivTool:await exists('/usr/bin/setpriv'),childNoNewPrivileges:false,childEnvironmentClean:false,userNamespace:false,privateNamespaces:false,cgroupDelegation:false,
  fixtureManifestPresent:await exists('/opt/qa/fixture/qa-fixture-manifest.json'),fixtureFilesVerified:false};
 let inventory=null;
 if(facts.fixtureManifestPresent){try{inventory=await verifyFixtureFiles('/opt/qa/fixture',FIXTURE_PIN);facts.fixtureFilesVerified=true;}catch{}}
 // Probe fixed children only. The parent defaults are not the child defaults:
 // setpriv may add NNP and the minimal environment strips the Supervisor token.
 // No host namespace is entered; no project code is launched.
 const env={PATH:'/usr/bin:/bin',LANG:'C',HOME:'/tmp',TMPDIR:'/tmp'};
 const childScript="const fs=require('node:fs'),os=require('node:os');const n=['user','net','mnt','pid','ipc'];const s=fs.readFileSync('/proc/self/status','utf8');console.log(JSON.stringify({namespaces:Object.fromEntries(n.map(k=>[k,fs.readlinkSync('/proc/self/ns/'+k)])),interfaces:Object.keys(os.networkInterfaces()),nnp:/^NoNewPrivs:\\s+1$/m.test(s),token:!!process.env.SUPERVISOR_TOKEN,uid:process.getuid()}))";
 const fixed=['--no-new-privs','--inh-caps=-all','--ambient-caps=-all'];
 const clean=async(args)=>JSON.parse((await exec('/usr/bin/setpriv',[...fixed,...args],{timeout:5000,maxBuffer:4096,env,cwd:'/tmp'})).stdout);
 const classify=e=>e.killed?'timeout':/Operation not permitted|Permission denied/i.test(e.stderr??'')?'permission_denied':/invalid option|unrecognized option/i.test(e.stderr??'')?'option_unavailable':'probe_failed';
 if(facts.nonRoot&&facts.setprivTool){
  try{
   const child=await clean([process.execPath,'-e',childScript]);
   facts.childNoNewPrivileges=child.nnp===true;facts.childEnvironmentClean=child.token===false;
   if(facts.childNoNewPrivileges&&facts.childEnvironmentClean&&facts.namespaceTool){
    const outer=Object.fromEntries(await Promise.all(ns.map(async k=>[k,await readlink('/proc/self/ns/'+k)])));
    try{
     const user=await clean(['/usr/bin/unshare','--user','--map-root-user','--fork','--kill-child=SIGKILL',process.execPath,'-e',childScript]);
     facts.userNamespace=user.namespaces?.user!==outer.user&&user.nnp===true&&user.token===false;
    }catch(e){facts.userNamespaceError=classify(e);}
    if(facts.userNamespace){
     facts.individualNamespaces={};
     for(const [name,flag] of independent){
      try{
       const p=await clean(['/usr/bin/unshare','--user','--map-root-user',flag,'--fork','--kill-child=SIGKILL',process.execPath,'-e',childScript]);
       // PID without remounting /proc needs a separate probe and cannot be
       // marked passed from the inherited proc mount alone.
       facts.individualNamespaces[name]=name==='pid'?'requires_private_proc':p.namespaces?.[name]!==outer[name]&&p.nnp===true&&p.token===false?'created':'not_proven';
      }catch(e){facts.individualNamespaces[name]=classify(e);}
     }
     try{
      const p=await clean(['/usr/bin/unshare','--user','--map-root-user','--mount','--net','--pid','--ipc','--fork','--kill-child=SIGKILL','--mount-proc',process.execPath,'-e',childScript]);
      facts.privateNamespaces=ns.every(k=>typeof p.namespaces?.[k]==='string'&&p.namespaces[k]!==outer[k])&&p.interfaces.every(k=>k==='lo')&&p.nnp===true&&p.token===false;
     }catch(e){facts.namespaceProbeError=classify(e);}
    }
   }
  }catch(e){facts.childProbeError=classify(e);}
 }
 const mounts=await read('/proc/self/mountinfo')??'';
 const info=await read('/proc/meminfo')??'';
 const available=info.match(/^MemAvailable:\s+(\d+)\s+kB$/m);
 facts.memAvailableReported=available?Number(available[1])*1024:null;
 // procfs MemAvailable is not qualified as the host value without an independent source.
 facts.hostMetricsVerified=false;
 facts.nodeMajor=Number(process.versions.node.split('.')[0]);
 facts.browserExecutablePresent=false;
 for(const p of ['/usr/bin/chromium','/usr/bin/chromium-browser','/usr/bin/google-chrome'])if(await exists(p))facts.browserExecutablePresent=true;
 facts.displayPresent=typeof process.env.DISPLAY==='string'&&process.env.DISPLAY.length>0;
 facts.rootMountReadOnly=mounts.split('\n').find(line=>line.split(' ')[4]==='/')?.split(' ')[5]?.split(',').includes('ro')??null;
 const cgroupMount=mounts.split('\n').find(line=>line.split(' - ')[1]?.startsWith('cgroup2 '));
 facts.cgroupV2=!!cgroupMount;
 facts.cgroupMountReadOnly=cgroupMount?cgroupMount.split(' - ')[0].split(' ')[5].split(',').includes('ro'):null;
 try{await access('/sys/fs/cgroup/cgroup.subtree_control',constants.W_OK);await access('/sys/fs/cgroup/cgroup.procs',constants.W_OK);facts.cgroupDelegation=true;}catch{}
 // Merely writable is not proof of delegation or bounded cleanup.
 const required=['arm64','nonRoot','noNewPrivileges','seccomp','emptyCaps','dockerSocketAbsent','supervisorTokenAbsent','privateNamespaces','cgroupDelegation','fixtureManifestPresent','fixtureFilesVerified'];
 return {schemaVersion:1,kind:'qualification-only',facts,inventory,missing:required.filter(k=>facts[k]!==true),launcherReady:false,processStarted:false};
}
