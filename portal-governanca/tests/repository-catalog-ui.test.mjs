import {readFile} from "node:fs/promises";
import {describe,expect,it} from "vitest";
const source=await readFile(new URL("../src/main.ts",import.meta.url),"utf8");
function section(start,end){const a=source.indexOf(start),b=source.indexOf(end,a+start.length);expect(a).toBeGreaterThanOrEqual(0);expect(b).toBeGreaterThan(a);return source.slice(a,b);}
describe("UX do catálogo do Portfólio",()=>{
 it("não consulta o snapshot completo nem recarrega a página após uma ação",()=>{
  const action=section("async function runRepositoryAction(","async function submitRegistration(");
  expect(action).not.toMatch(/getPortfolio|loadCatalog\(|refresh\(/);
  expect(action).not.toContain("render();");
  expect(action).toContain("renderPortfolioRepositoryCatalogOnly()");
 });
 it("não apaga o catálogo ao atualizar a lista",()=>{
  const load=section("async function loadCatalog(","function portfolioRepositoryCatalog(");
  expect(load).not.toMatch(/getPortfolio|catalog\s*=\s*null/);
  expect(load).toContain("renderCatalogView()");
  expect(source).toContain("catalogLoading && !catalog");
 });
 it("mantém ações de outros repositórios habilitadas durante uma mutação",()=>{
  expect(source).toContain("const repositoryActionsInFlight = new Set<string>()");
  expect(source).toContain("repositoryActionsInFlight.has(r.fullName)");
  expect(source).not.toContain("let repositoryActionBusy");
 });
 it("atualiza apenas a seção de repositórios no DOM",()=>{
  const update=section("function renderPortfolioRepositoryCatalogOnly()","async function runRepositoryAction(");
  expect(update).toContain("current.replaceWith(next)");
  expect(update).not.toContain("render()");
 });
});
