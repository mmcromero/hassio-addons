import {lstat} from "node:fs/promises";
import {X509Certificate} from "node:crypto";
import {isAbsolute,join} from "node:path";
import {readPrivate} from "./credential-admin.mjs";
import {createIsolatedKanban} from "./isolated-kanban.mjs";

async function privateDirectory(path){
 const info=await lstat(path);
 if(!info.isDirectory()||info.uid!==process.getuid()||(info.mode&0o077))throw Error("DIRECTORY");
}

async function load(root,name){
 const directory=join(root,name);
 await privateDirectory(directory);
 const loadFile=(file,limit)=>readPrivate(join(directory,file),limit);
 const [meta,ca,cert,key]=await Promise.all([
  loadFile("profile.json",4096),loadFile("ca.pem",65536),
  loadFile("client.pem",65536),loadFile("client-key.pem",65536)
 ]);
 return {...JSON.parse(meta),ca,cert,key};
}

async function main(){
 const root=process.argv[2];
 if(process.argv.length!==3||!isAbsolute(root)||process.getuid()===0)throw Error("INVALID_ROOT");
 await privateDirectory(root);
 const journalDirectory=join(root,"journal");
 await privateDirectory(journalDirectory);
 const [target,positive,negative]=await Promise.all([
  readPrivate(join(root,"target.json"),4096).then(JSON.parse),load(root,"positive"),load(root,"negative")
 ]);
 if(new X509Certificate(positive.cert).fingerprint256===new X509Certificate(negative.cert).fingerprint256)throw Error("IDENTITIES");
 const receiver=createIsolatedKanban({target,positive,negative,journalDirectory});
 console.log(JSON.stringify({status:"confirmed",...await receiver.preflight()}));
}

main().catch(()=>{
 console.error(JSON.stringify({status:"not_confirmed",error:"KANBAN_ISOLATED_NOT_CONFIRMED"}));
 process.exitCode=1;
});
