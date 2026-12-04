import {it,expect} from "vitest";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
it("passes standalone Node monitor qualification",()=>{
 const root=fileURLToPath(new URL("../",import.meta.url));
 let out;
 try{out=execFileSync(process.execPath,["--test","scripts/qa-forja-monitor.mjs","scripts/qa-forja-workflows.mjs","scripts/qa-forja-monitor-live.mjs"],{cwd:root,encoding:"utf8",timeout:30000});}
 catch(error){throw new Error("Falha da qualificação nativa do monitor:\n"+String(error.stdout||"").slice(-10000)+"\n"+String(error.stderr||"").slice(-2000));}
 expect(out).toContain("# fail 0");
},{timeout:35000});
