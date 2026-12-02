// Independently verify the pinned fixture inventory without executing its code.
import {lstat,open,readdir,realpath} from 'node:fs/promises';
import {constants} from 'node:fs';
import {createHash} from 'node:crypto';
import {join} from 'node:path';
const MANIFEST='qa-fixture-manifest.json';
const deny=()=>{throw Error('fixture_inventory_unverified');};
const safe=p=>typeof p==='string'&&p.length<=512&&p.split('/').every(x=>x&&x!=='.'&&x!=='..'&&!/[\x00-\x1f\\]/.test(x));
async function hashFile(path,size){
 const fd=await open(path,constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 try{const st=await fd.stat();if(!st.isFile()||st.size!==size)deny();
  const h=createHash('sha256');let n=0;
  for await(const part of fd.createReadStream({autoClose:false})){n+=part.length;if(n>size)deny();h.update(part);}
  const end=await fd.stat();if(n!==size||end.size!==st.size||end.ctimeMs!==st.ctimeMs||end.mtimeMs!==st.mtimeMs)deny();
  return h.digest('hex');
 }finally{await fd.close();}
}
export async function verifyFixtureFiles(root,pin){
 if(await realpath(root)!==root||!(await lstat(root)).isDirectory())deny();
 const fd=await open(join(root,MANIFEST),constants.O_RDONLY|constants.O_NOFOLLOW|constants.O_NONBLOCK);
 let raw;try{const st=await fd.stat();if(!st.isFile()||st.size<1||st.size>4*1024**2)deny();raw=await fd.readFile();if(raw.length!==st.size)deny();}finally{await fd.close();}
 if(createHash('sha256').update(raw).digest('hex')!==pin.manifestSha256)deny();
 const m=JSON.parse(raw);
 if(m.schemaVersion!==1||m.targetSha!==pin.targetSha||m.platform!==pin.platform||m.nodeMajor!==24||!Array.isArray(m.files)||m.files.length!==pin.files||m.files.length>20000)deny();
 const entries=new Map();let total=0;
 for(const f of m.files){
  if(!safe(f.path)||f.path===MANIFEST||entries.has(f.path)||!Number.isSafeInteger(f.size)||f.size<0||!/^[a-f0-9]{64}$/.test(f.sha256))deny();
  entries.set(f.path,f);total+=f.size;if(total>1024**3)deny();
 }
 if(total!==pin.bytes)deny();
 let visited=0,dirs=0;
 async function walk(relative=''){
  for(const name of await readdir(join(root,relative))){
   const p=relative?relative+'/'+name:name;
   if(!safe(p))deny();
   if(p===MANIFEST)continue;
   const st=await lstat(join(root,p));
   if(st.isDirectory()&&!st.isSymbolicLink()){if(++dirs>40000)deny();await walk(p);continue;}
   const expected=entries.get(p);
   if(!expected||!st.isFile()||st.isSymbolicLink()||st.size!==expected.size||await hashFile(join(root,p),st.size)!==expected.sha256)deny();
   visited++;entries.delete(p);
  }
 }
 await walk();
 if(entries.size||visited!==pin.files)deny();
 return {files:visited,bytes:total,manifestSha256:pin.manifestSha256};
}
