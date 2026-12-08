import {readFile} from "node:fs/promises";
import {describe,expect,it} from "vitest";
const source=await readFile(new URL("../src/main.ts",import.meta.url),"utf8");
describe("contrato visual do catálogo de repositórios",()=>{
 it("mantém as listas anteriores visíveis durante atualização",()=>{
  expect(source.match(/catalogLoading && !catalog/g)).toHaveLength(2);
  expect(source).toContain("Uma falha na atualização manual não apaga a última lista válida.");
 });
 it("atualiza somente a linha afetada depois de cadastro/descadastro",()=>{
  expect(source.match(/applyRepositoryActionToCatalog\(catalog, result\)/g)).toHaveLength(2);
  expect(source).not.toMatch(/catalog\s*=\s*null;\s*await refresh\(true\)/);
 });
 it("reserva a descoberta completa para a ação explícita de atualização",()=>{
  expect(source).toContain("void loadCatalog(true)");
 });
});
