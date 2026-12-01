import {afterEach,describe,expect,it} from "vitest";
import {mkdtemp,readFile,rm,stat,symlink,writeFile} from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {createPortfolioCache} from "../server/portfolio-cache.mjs";
import {createGitHubClient} from "../server/github.mjs";

const snapshot={source:"GitHub REST API",mode:"live-read-only-auto-discovery",checkedAt:"2026-11-30T00:00:00.000Z",cache:"MISS",refreshRecommended:false,discovery:{file:".portal-governanca.json",owner:"mmcromero",scannedRepositories:0,projectsFound:0,warnings:[]},projects:[]};
const response=(data,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data,headers:{get:()=>null}});

describe("cache persistente do portfólio",()=>{
 let directory;
 afterEach(async()=>{if(directory)await rm(directory,{recursive:true,force:true});});
 it("grava snapshot atomicamente com permissão restrita e recupera o conteúdo",async()=>{
  directory=await mkdtemp(path.join(os.tmpdir(),"portal-portfolio-cache-"));
  const file=path.join(directory,"portfolio.json"),cache=createPortfolioCache({filePath:file});
  expect(await cache.write(snapshot)).toBe(true);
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
});
