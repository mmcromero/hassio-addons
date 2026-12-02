'use strict';
// Only the already validated static output is persisted. No checkout, token or logs.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const ID=/^[a-f0-9]{40}-[a-f0-9]{16}$/;
const SHA=/^[a-f0-9]{40}$/;
function syncFile(file){const fd=fs.openSync(file,'r');try{fs.fsyncSync(fd);}finally{fs.closeSync(fd);}}
function syncDir(dir){syncFile(dir);}
function copyStatic(src,dest){const stat=fs.lstatSync(src);if(stat.isSymbolicLink()||(!stat.isDirectory()&&!stat.isFile()))throw Error('Arquivo não permitido no catálogo');if(stat.isDirectory()){fs.mkdirSync(dest,{mode:0o700});for(const name of fs.readdirSync(src))copyStatic(path.join(src,name),path.join(dest,name));syncDir(dest);}else{fs.copyFileSync(src,dest,fs.constants.COPYFILE_EXCL);syncFile(dest);}}
function validate(root,sha){if(!SHA.test(sha))throw Error('SHA inválido');for(const name of ['index.html','demo-original/index.html','t4-results.json']){const stat=fs.lstatSync(path.join(root,name));if(!stat.isFile()||stat.size===0)throw Error('Artefato inválido: '+name);}
 const r=JSON.parse(fs.readFileSync(path.join(root,'t4-results.json'),'utf8'));
 if(r.source!==sha||!Array.isArray(r.viewports)||r.viewports.length!==21||!Array.isArray(r.scenarios)||r.scenarios.length<10||[...r.viewports,...r.scenarios].some(x=>x.state!=='PASS'))throw Error('Recibo T4 não confirma o catálogo');
 if(new Set(r.viewports.map(x=>x.theme+':'+x.width)).size!==21||new Set(r.scenarios.map(x=>x.name)).size!==r.scenarios.length)throw Error('Recibo com casos duplicados');
 for(const name of ['record-list','kanban','form-modal-detail','kds','monitor','dashboard','gallery-image-decoder','settings','catalog-nav-desktop','catalog-nav-mobile'])if(!r.scenarios.some(x=>x.name===name))throw Error('Cenário ausente: '+name);
 return r;}
function createStore(base){
 const versions=path.join(base,'versions'),pointer=path.join(base,'current.json');
 fs.mkdirSync(versions,{recursive:true,mode:0o700});
 function resolve(id){if(!ID.test(id))return null;try{const dir=path.join(versions,id);const m=JSON.parse(fs.readFileSync(path.join(dir,'manifest.json'),'utf8'));if(m.id!==id||m.sha!==id.slice(0,40)||!m.approvedAt)return null;const root=path.join(dir,'site');validate(root,m.sha);return {...m,root};}catch{return null;}}
 function current(){try{return resolve(JSON.parse(fs.readFileSync(pointer,'utf8')).id);}catch{return null;}}
 function publish(source,sha){validate(source,sha);const id=sha+'-'+crypto.randomBytes(8).toString('hex'),staging=path.join(versions,'.stage-'+id),dest=path.join(versions,id);fs.mkdirSync(staging,{mode:0o700});let pending=null;
  try{const site=path.join(staging,'site');copyStatic(source,site);validate(site,sha);const m={id,sha,approvedAt:new Date().toISOString()};const mf=path.join(staging,'manifest.json');fs.writeFileSync(mf,JSON.stringify(m),{mode:0o600,flag:'wx'});syncFile(mf);syncDir(staging);fs.renameSync(staging,dest);syncDir(versions);
   pending=path.join(base,'.current-'+id);fs.writeFileSync(pending,JSON.stringify({id}),{mode:0o600,flag:'wx'});syncFile(pending);fs.renameSync(pending,pointer);pending=null;syncDir(base);return {...m,root:path.join(dest,'site')};
  }catch(e){fs.rmSync(staging,{recursive:true,force:true});if(pending)fs.rmSync(pending,{force:true});throw e;}
 }
 return {current,resolve,publish};
}
module.exports={createStore,validate};
