import {afterEach,describe,expect,it,vi} from "vitest";
import {mkdtemp,rm,writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createProjectLogoLookup} from "../server/project-logo.mjs";
import {createGitHubClient} from "../server/github.mjs";

const content="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR1sAAAAASUVORK5CYII=";
const png=Buffer.from(content,"base64");
const valid={type:"file",encoding:"base64",size:png.length,content};
const target=(name,role="",defaultBranch="trunk")=>({fullName:"mmcromero/"+name,role,defaultBranch});
const project=(...repositories)=>({id:"projeto",repositories});
const missing=Object.assign(new Error("missing"),{status:404});
let directory;
afterEach(async()=>{if(directory){await rm(directory,{recursive:true,force:true});directory=undefined;}});
describe("logo do card",()=>{
 it("deduplica consultas simultâneas e usa a branch padrão do repositório",async()=>{
  const read=vi.fn(async()=>valid),lookup=createProjectLogoLookup({read});
  const p=project(target("a","","dev/brand"));
  expect(await Promise.all([lookup(p),lookup(p),lookup(p)])).toEqual([png,png,png]);
  expect(read).toHaveBeenCalledTimes(1);
  expect(read).toHaveBeenCalledWith("/repos/mmcromero/a/contents/.github/portal-logo.png?ref=dev%2Fbrand");
 });
 it("conserva o logo em erro transitório e remove quando o arquivo some",async()=>{
  let now=1;
  const read=vi.fn().mockResolvedValueOnce(valid).mockRejectedValueOnce({status:503}).mockRejectedValueOnce(missing);
  const lookup=createProjectLogoLookup({read,clock:()=>now});
  const p=project(target("a"));
  expect(await lookup(p)).toEqual(png);
  now+=300_001;
  expect(await lookup(p)).toEqual(png);
  now+=30_001;
  expect(await lookup(p)).toBeNull();
  expect(await lookup(p)).toBeNull();
  expect(read).toHaveBeenCalledTimes(3);
 });
 it("prefere a fonte principal ou a única alternativa, e não adivinha em conflito",async()=>{
  const read=vi.fn(async path=>{if(path.includes("/missing/"))throw missing;return valid;});
  const log=vi.fn(),lookup=createProjectLogoLookup({read,log});
  expect(await lookup(project(target("a"),target("b","Repositório principal")))).toEqual(png);
  expect(read).toHaveBeenCalledTimes(1);
  expect(await lookup(project(target("a"),target("missing","Principal")))).toEqual(png);
  expect(await lookup(project(target("a"),target("b")))).toBeNull();
  expect(log).toHaveBeenCalledWith("project_logo_ambiguous",{projectId:"projeto"});
 });
 it("ignora dados inválidos e não consulta repositórios fora do owner",async()=>{
  const read=vi.fn(async()=>({...valid,content:"not-a-png"}));
  const lookup=createProjectLogoLookup({read});
  expect(await lookup(project(target("a")))).toBeNull();
  expect(await lookup(project({fullName:"another-owner/repo",defaultBranch:"main"}))).toBeNull();
  expect(read).toHaveBeenCalledTimes(1);
 });
 it("usa a associação do catálogo persistido sem redescobrir o GitHub",async()=>{
  directory=await mkdtemp(join(tmpdir(),"portal-logo-"));
  const repositoryCatalogCacheFilePath=join(directory,"catalog.json");
  const {createRepositoryCatalogCache}=await import("../server/repository-catalog-cache.mjs");
  const repo={...target("official"),nodeId:null,description:"",htmlUrl:"https://github.com/mmcromero/official",archived:false,projectId:"projeto",projectName:"Projeto",projectDomain:"Apps",projectSummary:"Resumo",markerStatus:"registered"};
  await createRepositoryCatalogCache({filePath:repositoryCatalogCacheFilePath}).write({owner:"mmcromero",marker:".portal-governanca.json",checkedAt:new Date().toISOString(),repositories:[repo,{...repo,fullName:"mmcromero/disabled",htmlUrl:"https://github.com/mmcromero/disabled",projectId:"disabled",markerStatus:"disabled"}],warnings:[]});
  const fetchImpl=vi.fn(async()=>Response.json(valid));
  const client=createGitHubClient({token:"synthetic",fetchImpl,repositoryCatalogCacheFilePath,logImpl:()=>{}});
  expect(await client.getProjectLogo("disabled")).toBeNull();
  expect(await client.getProjectLogo("projeto")).toEqual(png);
  expect(fetchImpl).toHaveBeenCalledTimes(1);
  expect(fetchImpl.mock.calls[0][0].pathname.endsWith("/official/contents/.github/portal-logo.png")).toBe(true);
 });
});
