#!/usr/bin/env node
import {lstat,mkdir,readFile,writeFile} from "node:fs/promises";
import path from "node:path";
import {decodeLogo} from "../server/project-logo.mjs";
import {normalizeProjectLifecycle,isLifecycleValid} from "../server/project-lifecycle.mjs";

const usage="node scripts/portfolio-bootstrap.mjs --root <novo-repositorio> --repo mmcromero/<repo> [--init --id <id> --name <nome> --domain <dominio> --description <resumo>] [--source-url <HTTPS>] [--responsible <responsável>] [--logo <PNG>] [--require-logo]";
const values=new Map(),flags=new Set();
for(let i=2;i<process.argv.length;i++){
 const key=process.argv[i];
 if(["--init","--require-logo"].includes(key)){if(flags.has(key))throw Error("Opção repetida: "+key);flags.add(key);}
 else if(["--root","--repo","--id","--name","--domain","--description","--logo","--source-url","--responsible"].includes(key)&&!values.has(key)&&process.argv[i+1]&&!process.argv[i+1].startsWith("--"))values.set(key,process.argv[++i]);
 else throw Error(usage);
}
const root=path.resolve(values.get("--root")||"."),repo=values.get("--repo");
if(!/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(repo||""))throw Error("Informe o repositório próprio: "+usage);
const valid=(v,max=120)=>typeof v==="string"&&v.trim()===v&&v.length>0&&v.length<=max&&!/[\x00-\x1f\x7f]/.test(v);
function validate(value){
 const p=value?.project;
 if(value?.schema_version!==1||!valid(p?.id,64)||!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(p.id)||!valid(p?.name)||!valid(p?.domain)||!valid(p?.description)||typeof p.enabled!=="boolean"||!Array.isArray(p.repositories)||!p.repositories.some(r=>r?.full_name===repo&&valid(r?.role)))throw Error("Marcador inválido: informe ID estável, nome real, domínio, descrição e inclusão explícita.");
 if(p.description.startsWith("Projeto do repositório GitHub "))throw Error("Metadados genéricos: informe a identidade real do projeto.");
 return p;
}
async function fileOrNull(p){
 try{const st=await lstat(p);if(!st.isFile()||st.isSymbolicLink())throw Error("Não é arquivo regular: "+path.basename(p));return await readFile(p);}
 catch(error){if(error.code==="ENOENT")return null;throw error;}
}
function validLogo(bytes){
 if(!bytes||!decodeLogo({type:"file",encoding:"base64",size:bytes.length,content:bytes.toString("base64")}))throw Error("Logo inválido: PNG até 128 KiB / 1024 x 1024.");
 return bytes;
}
const marker=path.join(root,".portal-governanca.json"),logoDir=path.join(root,".github"),logoPath=path.join(logoDir,"portal-logo.png");
const existing=await fileOrNull(marker);
let p;
if(existing)p=validate(JSON.parse(existing.toString("utf8")));
else if(flags.has("--init")){
 const value={schema_version:1,project:{id:values.get("--id"),name:values.get("--name"),domain:values.get("--domain"),description:values.get("--description"),enabled:false,repositories:[{full_name:repo,role:"Repositório principal"}]}};
 p=validate(value);
 const evidence={summary:"Escopo inicial registrado no primeiro commit de trabalho: "+p.description,sourceUrl:values.get("--source-url")||"https://github.com/"+repo,observedAt:new Date().toISOString(),responsible:values.get("--responsible")||"Governança — primeiro commit"};
 p.lifecycle=normalizeProjectLifecycle({product:{state:"development",...evidence},delivery:{state:"development",...evidence}});
 if(!isLifecycleValid(p.lifecycle))throw Error("Evidência inicial inválida; reveja fonte HTTPS e responsável.");
 // Valide os insumos antes de gravar qualquer coisa; nunca reescreva marcador.
 if(values.has("--logo"))validLogo(await fileOrNull(path.resolve(values.get("--logo"))));
 await writeFile(marker,JSON.stringify(value,null,2)+"\n",{flag:"wx"});
}else throw Error("Marcador ausente: execute --init antes de promover o primeiro pacote.");
let folder=null;try{folder=await lstat(logoDir);}catch(error){if(error.code!=="ENOENT")throw error;}
if(folder&&(!folder.isDirectory()||folder.isSymbolicLink()))throw Error(".github precisa ser diretório real.");
let logo=await fileOrNull(logoPath);
if(logo)validLogo(logo);
if(!logo&&values.has("--logo")){
 logo=validLogo(await fileOrNull(path.resolve(values.get("--logo"))));
 if(!folder)await mkdir(logoDir);
 await writeFile(logoPath,logo,{flag:"wx"});
}
if(!logo&&flags.has("--require-logo"))throw Error("Logo próprio pendente; use --logo para copiar o arquivo aprovado.");
console.log(JSON.stringify({marker:"OK",project:p.name,enabled:p.enabled,logo:logo?"OK":"PENDENTE",lifecycle:isLifecycleValid(normalizeProjectLifecycle(p.lifecycle))?"OK":"PENDENTE",next:logo?"Commit e releitura na branch padrão":"Registrar a pendência de logo na Issue canônica; assim que existir, incluí-lo no próximo commit documental."}));
