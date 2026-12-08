import {describe,expect,it} from "vitest";
import type {RepositoryActionResult,RepositoryCatalog} from "../src/api/client";
import {applyRepositoryActionToCatalog,applyRepositoryCatalogToPortfolioSnapshot} from "../src/repository-catalog-state.ts";
const catalog:RepositoryCatalog={owner:"mmcromero",canRegister:true,marker:".portal-governanca.json",cache:"HIT",repositories:[{fullName:"mmcromero/app-a",defaultBranch:"main",description:"A",htmlUrl:"https://github.com/mmcromero/app-a",archived:false,markerStatus:"registered",projectId:"app-a",projectName:"App A",projectDomain:"Tecnologia",projectSummary:"Projeto A"},{fullName:"mmcromero/app-b",defaultBranch:"main",description:"B",htmlUrl:"https://github.com/mmcromero/app-b",archived:false,markerStatus:"available",projectId:null,projectName:null}]};
const result=(action:RepositoryActionResult["action"],repository:string):RepositoryActionResult=>({success:true,action,repository,branch:"main",marker:".portal-governanca.json",projectId:"app-b",projectName:"App B",projectDomain:"Tecnologia",projectSummary:"Projeto B",role:"Repositório do projeto"});
describe("atualização focal do catálogo",()=>{
 it("altera apenas o repositório descadastrado",()=>{const next=applyRepositoryActionToCatalog(catalog,result("disabled","mmcromero/app-a"));expect(next?.repositories).toHaveLength(2);expect(next?.repositories[0]).toMatchObject({markerStatus:"disabled"});expect(next?.repositories[1]).toEqual(catalog.repositories[1]);});
 it("altera apenas o repositório cadastrado",()=>{const next=applyRepositoryActionToCatalog(catalog,result("created","mmcromero/app-b"));expect(next?.repositories[0]).toEqual(catalog.repositories[0]);expect(next?.repositories[1]).toMatchObject({markerStatus:"registered",projectName:"App B"});});
 it("ignora resposta para repositório fora da lista",()=>{expect(applyRepositoryActionToCatalog(catalog,result("created","mmcromero/new"))).toBe(catalog);});
 it("aceita catálogo ainda não carregado",()=>{expect(applyRepositoryActionToCatalog(null,result("created","mmcromero/app-b"))).toBeNull();});
});

const portfolio:import("../src/api/client").PortfolioSnapshot={source:"GitHub REST API",mode:"live-read-only-auto-discovery",checkedAt:"2026-12-07T00:00:00.000Z",cache:"HIT",discovery:{file:".portal-governanca.json",owner:"mmcromero",scannedRepositories:2,projectsFound:1,warnings:[]},projects:[{id:"app-a",name:"App A",domain:"Tecnologia",summary:"Projeto A",repositories:[{fullName:"mmcromero/app-a",role:"Código-fonte",snapshot:{fullName:"mmcromero/app-a",status:"ok",errors:[]}}]}]};
const registeredCatalog:RepositoryCatalog={...catalog,repositories:[catalog.repositories[0],{...catalog.repositories[1],markerStatus:"registered",projectId:"app-b",projectName:"App B",projectDomain:"Tecnologia",projectSummary:"Projeto B",role:"Repositório do projeto"}]};
describe("projeção local do Portfólio",()=>{
 it("reconcilia projetos localmente e preserva snapshots existentes",()=>{
  const next=applyRepositoryCatalogToPortfolioSnapshot(portfolio,registeredCatalog);
  expect(next?.projects.map(project=>project.id)).toEqual(["app-a","app-b"]);
  expect(next?.projects[0].repositories[0].snapshot?.status).toBe("ok");
  expect(next?.projects[1].repositories[0].snapshot?.status).toBe("not_queried");
  expect(next?.checkedAt).toBe(portfolio.checkedAt);
 });
 it("remove somente o projeto que ficou sem repositórios cadastrados",()=>{
  const disabled=applyRepositoryActionToCatalog(registeredCatalog,result("disabled","mmcromero/app-a"))!;
  const next=applyRepositoryCatalogToPortfolioSnapshot(portfolio,disabled);
  expect(next?.projects.map(project=>project.id)).toEqual(["app-b"]);
  expect(next?.projects[0].repositories[0].snapshot?.status).toBe("not_queried");
 });
 it("mantém o snapshot anterior se o catálogo não estiver disponível",()=>{
  expect(applyRepositoryCatalogToPortfolioSnapshot(portfolio,null)).toBe(portfolio);
 });
});
