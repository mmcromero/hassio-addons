import {describe,it,expect,afterEach} from "vitest";
import {mkdtemp,readFile,rm,writeFile} from "node:fs/promises";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import os from "node:os";
import path from "node:path";
const script=fileURLToPath(new URL("../scripts/portfolio-bootstrap.mjs",import.meta.url));
let dir;
const run=(...args)=>JSON.parse(execFileSync(process.execPath,[script,"--root",dir,"--repo","mmcromero/demo",...args],{encoding:"utf8"}));
const init=["--init","--id","demo","--name","Nome real","--domain","Produto","--description","Finalidade real"];
describe("bootstrap independente da IA para primeiro commit",()=>{
 afterEach(async()=>{if(dir)await rm(dir,{recursive:true,force:true});});
 it("produz marcador desativado, mantém logo ausente pendente e nunca altera arquivo existente",async()=>{
  dir=await mkdtemp(path.join(os.tmpdir(),"portfolio-bootstrap-"));
  expect(run(...init)).toMatchObject({marker:"OK",enabled:false,logo:"PENDENTE",lifecycle:"OK"});
  const file=path.join(dir,".portal-governanca.json"),before=await readFile(file,"utf8");
  expect(JSON.parse(before).project).toMatchObject({name:"Nome real",enabled:false,repositories:[{full_name:"mmcromero/demo",role:"Repositório principal"}],lifecycle:{product:{state:"development"},delivery:{state:"development"}}});
  expect(run()).toMatchObject({marker:"OK",logo:"PENDENTE"});
  run(...init);expect(await readFile(file,"utf8")).toBe(before);
  expect(()=>run("--require-logo")).toThrow();
 });
 it("copia somente PNG válido e não sobrescreve logo",async()=>{
  dir=await mkdtemp(path.join(os.tmpdir(),"portfolio-bootstrap-"));
  const good=path.join(dir,"logo.png"),png=Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2n9sAAAAASUVORK5CYII=","base64");
  await writeFile(good,png);expect(run(...init,"--logo",good)).toMatchObject({logo:"OK",enabled:false});
  await writeFile(good,"invalid");expect(run("--require-logo")).toMatchObject({logo:"OK"});expect(await readFile(path.join(dir,".github","portal-logo.png"))).toEqual(png);
 });
 it("rejeita logo inválido antes de criar marcador",async()=>{
  dir=await mkdtemp(path.join(os.tmpdir(),"portfolio-bootstrap-"));
  const bad=path.join(dir,"bad.png");await writeFile(bad,"invalid");expect(()=>run(...init,"--logo",bad)).toThrow();await expect(readFile(path.join(dir,".portal-governanca.json"))).rejects.toMatchObject({code:"ENOENT"});
 });
});
