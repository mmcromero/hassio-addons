import {afterEach,describe,expect,it} from "vitest";
import {mkdtemp,readFile,rm,stat,symlink,writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {createPortfolioCache} from "../server/portfolio-cache.mjs";
import {createGitHubClient} from "../server/github.mjs";

const snapshot={source:"GitHub REST API",mode:"live-read-only-auto-discovery",checkedAt:"2026-11-30T00:00:00.000Z",cache:"MISS",refreshRecommended:false,discovery:{file:".portal-governanca.json",owner:"mmcromero",scannedRepositories:0,projectsFound:0,warnings:[]},projects:[]};
const response=(data,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data,headers:{get:()=>null}});
const partialSnapshot={
 ...snapshot,
 discovery:{...snapshot.discovery,scannedRepositories:2,projectsFound:1,warnings:[{repository:"mmcromero/projeto-a",code:"GITHUB_HTTP_403",message:"Consulta parcial"}]},
 projects:[{id:"projeto-a",name:"Projeto A",domain:"Tecnologia",summary:"Projeto de teste",repositories:[{fullName:"mmcromero/projeto-a",nodeId:"R_1",role:"Principal",snapshot:{fullName:"mmcromero/projeto-a",status:"partial",errors:[{code:"GITHUB_HTTP_403",message:"Consulta parcial"}]}}]}]
};


describe("cache persistente do portfólio",()=>{
 let directory;
 afterEach(async()=>{if(directory)await rm(directory,{recursive:true,force:true});});
 it("grava snapshot atomicamente com permissão restrita e recupera o conteúdo",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const file=path.join(directory,"portfolio.json"),cache=createPortfolioCache({filePath:file});
  expect(await cache.write(snapshot)).toMatchObject({written:true,reason:"written",quality:"complete"});
  const persisted=JSON.parse(await readFile(file,"utf8"));
  expect(persisted).toMatchObject({schemaVersion:1,payload:snapshot});
  expect((await stat(file)).mode&0o777).toBe(0o600);
  expect((await cache.read()).payload).toEqual(snapshot);
 });
 it("ignora cache inválido e links simbólicos",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const target=path.join(directory,"target.json"),link=path.join(directory,"cache.json");
  await writeFile(target,JSON.stringify({schemaVersion:1,savedAt:Date.now(),payload:snapshot}));
  await symlink(target,link);
  expect(await createPortfolioCache({filePath:link}).read()).toBeNull();
  await writeFile(link+".bad","not-json");
  expect(await createPortfolioCache({filePath:link+".bad"}).read()).toBeNull();
 });
 it("serve snapshot persistido imediatamente e atualiza quando solicitado",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const file=path.join(directory,"portfolio.json");
  await writeFile(file,JSON.stringify({schemaVersion:1,savedAt:Date.now()-120_000,payload:snapshot}));
  const fetchImpl=async input=>{const url=new URL(String(input));if(url.pathname==="/user/repos")return response([]);throw new Error("Unexpected GitHub request: "+url.pathname);};
  const client=createGitHubClient({token:"read-token",fetchImpl,cacheFilePath:file,cacheMs:60_000});
  const stale=await client.getPortfolio();
  expect(stale).toMatchObject({cache:"STALE",refreshRecommended:true,projects:[]});
  const fresh=await client.getPortfolio([],{force:true});
  expect(fresh).toMatchObject({cache:"MISS",refreshRecommended:false,projects:[]});
  const hit=await client.getPortfolio();
  expect(hit).toMatchObject({cache:"HIT",refreshRecommended:false,projects:[]});
 });
 it("persiste snapshot parcial quando ainda não existe snapshot completo e depois o protege",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const file=path.join(directory,"portfolio.json"),cache=createPortfolioCache({filePath:file});
  expect(await cache.write(partialSnapshot)).toMatchObject({written:true,quality:"partial"});
  expect((await cache.read()).payload).toEqual(partialSnapshot);
  expect(await cache.write(snapshot)).toMatchObject({written:true,quality:"complete"});
  expect(await cache.write(partialSnapshot)).toMatchObject({written:false,reason:"preserved_complete"});
  expect((await cache.read()).payload).toEqual(snapshot);
 });
 it("registra leitura MISS, gravação e HIT após reinicializar o cliente",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const file=path.join(directory,"portfolio.json"),logs=[];
  const fetchImpl=async input=>{const url=new URL(String(input));if(url.pathname==="/user/repos")return response([]);throw new Error("Unexpected GitHub request: "+url.pathname);};
  const first=createGitHubClient({token:"read-token",fetchImpl,cacheFilePath:file,cacheMs:60_000,logImpl:record=>logs.push(record)});
  expect(await first.getPortfolio()).toMatchObject({cache:"MISS",projects:[]});
  expect(logs.some(record=>record.event==="disk_read"&&record.outcome==="MISS")).toBe(true);
  expect(logs.some(record=>record.event==="refresh_complete"&&record.persisted===true&&record.repositories===0)).toBe(true);
  const restartedLogs=[];
  const restarted=createGitHubClient({token:"read-token",fetchImpl:async()=>{throw new Error("Cache HIT must not call GitHub");},cacheFilePath:file,cacheMs:60_000,logImpl:record=>restartedLogs.push(record)});
  expect(await restarted.getPortfolio()).toMatchObject({cache:"HIT",projects:[]});
  expect(restartedLogs.some(record=>record.event==="disk_read"&&record.outcome==="HIT")).toBe(true);
  expect(restartedLogs.some(record=>record.event==="serve"&&record.outcome==="HIT"&&record.repositories===0)).toBe(true);
 });

 it("mantém o snapshot completo quando uma atualização GitHub retorna apenas dados parciais",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const file=path.join(directory,"portfolio.json"),cache=createPortfolioCache({filePath:file}),logs=[];
  await cache.write(snapshot);
  const fullName="mmcromero/projeto-a";
  const manifest={schema_version:1,project:{id:"projeto-a",name:"Projeto A",domain:"Tecnologia",description:"Projeto de teste",enabled:true,repositories:[{full_name:fullName,role:"Principal"}]}};
  const repository={full_name:fullName,owner:{login:"mmcromero"},default_branch:"main",node_id:"R_1",html_url:"https://github.com/"+fullName,private:true,description:"Projeto de teste"};
  const fetchImpl=async input=>{
   const url=new URL(String(input));
   if(url.pathname==="/user/repos")return response([repository]);
   if(url.pathname==="/repos/"+fullName+"/contents/.portal-governanca.json")return response({type:"file",content:Buffer.from(JSON.stringify(manifest)).toString("base64")});
   if(url.pathname==="/repos/"+fullName)return response({default_branch:"main",html_url:repository.html_url,private:true,description:repository.description});
   if(url.pathname.startsWith("/repos/"+fullName+"/"))return response({message:"Forbidden"},403);
   throw new Error("Unexpected GitHub request: "+url.pathname);
  };
  const client=createGitHubClient({token:"read-token",fetchImpl,cacheFilePath:file,cacheMs:60_000,logImpl:record=>logs.push(record)});
  const result=await client.getPortfolio([],{force:true});
  expect(result).toMatchObject({cache:"STALE",refreshRecommended:true,projects:[]});
  expect((await cache.read()).payload).toEqual(snapshot);
  expect(logs.some(record=>record.event==="refresh_complete"&&record.retainedPrevious===true&&record.persistenceReason==="preserved_complete")).toBe(true);
 });
 it("registra erro de persistência em vez de ocultar falha de escrita",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const blocker=path.join(directory,"cache-parent"),logs=[];
  await writeFile(blocker,"not-a-directory");
  const client=createGitHubClient({
   token:"read-token",
   fetchImpl:async input=>{const url=new URL(String(input));if(url.pathname==="/user/repos")return response([]);throw new Error("Unexpected GitHub request: "+url.pathname);},
   cacheFilePath:path.join(blocker,"portfolio.json"),
   logImpl:record=>logs.push(record)
  });
  expect(await client.getPortfolio()).toMatchObject({cache:"MISS",projects:[]});
  expect(logs.some(record=>record.event==="refresh_complete"&&record.persisted===false&&record.persistenceReason==="write_error"&&record.persistenceErrorCode)).toBe(true);
 });

});
