import {afterEach,describe,expect,it,vi} from "vitest";
import {mkdtemp,rm} from "node:fs/promises";import os from "node:os";import path from "node:path";
import {createPortfolioCache} from "../server/portfolio-cache.mjs";import {createGitHubClient} from "../server/github.mjs";
const response=(data,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data,headers:{get:()=>null}});
const a="mmcromero/app-a",b="mmcromero/app-b",manifestA={schema_version:1,project:{id:"app-a",name:"App A",domain:"Tecnologia",description:"Projeto A",enabled:true,repositories:[{full_name:a,role:"Código-fonte"}]}};
const repoA={full_name:a,owner:{login:"mmcromero"},node_id:"R_A",name:"app-a",description:"Projeto A",default_branch:"main",archived:false,html_url:"https://github.com/"+a},repoB={full_name:b,owner:{login:"mmcromero"},node_id:"R_B",name:"app-b",description:"Projeto B",default_branch:"main",archived:false,html_url:"https://github.com/"+b};
const snapshot={source:"GitHub REST API",mode:"live-read-only-auto-discovery",checkedAt:"2026-12-07T00:00:00.000Z",cache:"MISS",refreshRecommended:false,discovery:{file:".portal-governanca.json",owner:"mmcromero",scannedRepositories:2,projectsFound:1,warnings:[]},projects:[{id:"app-a",name:"App A",domain:"Tecnologia",summary:"Projeto A",repositories:[{fullName:a,nodeId:"R_A",role:"Código-fonte",snapshot:{fullName:a,status:"ok",errors:[]}}]}]};
describe("fluxo focal do catálogo",()=>{let directory;afterEach(async()=>{if(directory)await rm(directory,{recursive:true,force:true});});
 it("reutiliza catálogo entre descadastro e cadastro sem redescobrir o owner",async()=>{directory=await mkdtemp(path.join(os.tmpdir(),"portal-catalog-flow-"));const pf=path.join(directory,"portfolio.json"),cf=path.join(directory,"catalog.json");await createPortfolioCache({filePath:pf}).write(snapshot);let ma={...manifestA},mb=null;
 const fetchImpl=vi.fn(async(input,init)=>{const url=new URL(String(input)),method=init.method;if(url.pathname==="/user/repos")return response([repoA,repoB]);
 if(url.pathname==="/repos/"+a+"/contents/.portal-governanca.json"){if(method==="GET")return ma?response({type:"file",sha:"sha-a",content:Buffer.from(JSON.stringify(ma)).toString("base64")}):response({message:"Not Found"},404);if(method==="PUT"){ma=JSON.parse(Buffer.from(JSON.parse(init.body).content,"base64").toString("utf8"));return response({content:{path:".portal-governanca.json"}});}}
 if(url.pathname==="/repos/"+b+"/contents/.portal-governanca.json"){if(method==="GET")return mb?response({type:"file",sha:"sha-b",content:Buffer.from(JSON.stringify(mb)).toString("base64")}):response({message:"Not Found"},404);if(method==="PUT"){mb=JSON.parse(Buffer.from(JSON.parse(init.body).content,"base64").toString("utf8"));return response({content:{path:".portal-governanca.json"}});}}
 if(url.pathname==="/repos/"+a||url.pathname==="/repos/"+b)return response(url.pathname.endsWith("app-a")?repoA:repoB);if(url.pathname.startsWith("/repos/"+b+"/")){if(url.pathname.endsWith("/commits"))return response([{sha:"new-sha",commit:{message:"Inicial",committer:{date:"2026-12-24T00:00:00Z"}}}]);if(url.pathname.endsWith("/actions/runs"))return response({workflow_runs:[]});return response([]);}return response({message:"Not Found"},404);});
 const client=createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl,cacheFilePath:pf,repositoryCatalogCacheFilePath:cf,cacheMs:300000,logImpl:()=>{}});
 expect((await client.getRepositoryCatalog()).repositories).toHaveLength(2);const before=fetchImpl.mock.calls.filter(([u])=>new URL(String(u)).pathname==="/user/repos").length;expect(before).toBe(1);
 const [unregistered,registered]=await Promise.all([client.unregisterProject({repositoryFullName:a}),client.quickRegisterProject({repositoryFullName:b})]);expect(unregistered.action).toBe("disabled");expect(registered.action).toBe("created");
 const after=await client.getPortfolio();expect(after.projects).toHaveLength(1);expect(after.projects[0].id).toBe("app-b");expect(after.projects[0].repositories[0].snapshot).toMatchObject({status:"ok",latestCommit:{sha:"new-sha"}});
 const focalCalls=fetchImpl.mock.calls.length;expect(await client.getRepositorySnapshot(b)).toMatchObject({status:"ok",latestCommit:{sha:"new-sha"}});expect(fetchImpl.mock.calls).toHaveLength(focalCalls);
 await expect(client.getRepositorySnapshot(a)).rejects.toMatchObject({code:"GITHUB_REPOSITORY_NOT_IN_PORTFOLIO"});
 expect(fetchImpl.mock.calls.filter(([u])=>new URL(String(u)).pathname.startsWith("/repos/"+a+"/")&&!new URL(String(u)).pathname.endsWith("/contents/.portal-governanca.json"))).toHaveLength(0);
 expect(fetchImpl.mock.calls.filter(([u])=>new URL(String(u)).pathname==="/user/repos").length).toBe(before);
 expect(fetchImpl.mock.calls.filter(([u,i])=>new URL(String(u)).pathname.endsWith("/contents/.portal-governanca.json")&&i.method==="GET")).toHaveLength(4);
  const restarted=createGitHubClient({token:"read-token",writeToken:"write-token",fetchImpl,cacheFilePath:pf,repositoryCatalogCacheFilePath:cf,cacheMs:300000,logImpl:()=>{}});
  const persisted=await restarted.getRepositoryCatalog();expect(persisted.cache).toBe("HIT");expect(persisted.repositories.find(item=>item.fullName===a)).toMatchObject({markerStatus:"disabled",projectId:"app-a"});expect(persisted.repositories.find(item=>item.fullName===b)).toMatchObject({markerStatus:"registered",projectId:"app-b"});
  expect(fetchImpl.mock.calls.filter(([u])=>new URL(String(u)).pathname==="/user/repos").length).toBe(before);
  const forced=await restarted.getRepositoryCatalog({force:true});expect(forced.cache).toBe("MISS");
  expect(fetchImpl.mock.calls.filter(([u])=>new URL(String(u)).pathname==="/user/repos").length).toBe(before+1);
 });
});
