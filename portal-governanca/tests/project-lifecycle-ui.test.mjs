import {describe,it,expect} from "vitest";
import {readFileSync} from "node:fs";
const file=name=>readFileSync(new URL(name,import.meta.url),"utf8");
const main=file("../src/main.ts");
const api=file("../src/api/client.ts");
const css=file("../src/styles.css");
const server=file("../server/index.mjs");
describe("UI e contrato de maturidade/entrega",()=>{
 it("usa duas dimensões claramente separadas tanto no card quanto nos detalhes",()=>{
   expect(main).toContain("projectLifecycleBadges(lifecycle)");
   expect(main).toContain("Produto</small>");
   expect(main).toContain("Entrega atual</small>");
   expect(main).toContain("projectLifecycleDetail(p) + projectTimelineMarkup(p)");
   expect(css).toContain(".project-status-row{flex-wrap:wrap");
 });
 it("grava a decisão no JSON canônico antes de espelhar o histórico e reconsulta",()=>{
   expect(main).toContain("data-lifecycle-form");
   expect(main).toContain("type:'project_lifecycle'");
   expect(main).toContain("await loadProjectCardSummaries(true)");
   expect(main).toContain("sourceUrl:String(d.get('sourceUrl')");
   expect(api).toContain("lifecycleRecords?:PortalRecord[]");
 });
 it("valida o projeto opt-in e mantém a autorização same-origin existente",()=>{
   const s=server.slice(server.indexOf('if(pathname==="/api/v1/records"&&req.method==="POST")'),server.indexOf('if(pathname==="/api/v1/internal-agent-comments"'));
   expect(s).toContain("sameOrigin(req)");
   expect(s).toContain("portfolio.projects?.find");
   expect(s).toContain('input.origin="OwnerLifecycleAction"');
   expect(s).toContain("github.writeProjectLifecycle(input.projectId,input)");
   expect(s.indexOf("github.writeProjectLifecycle")).toBeLessThan(s.indexOf("ledger.append({...input"));
   expect(main).toContain("await refresh(true)");
 });
});
