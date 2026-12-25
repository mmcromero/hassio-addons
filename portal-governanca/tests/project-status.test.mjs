import { describe, expect, it } from "vitest";
import { getProjectStatus } from "../src/project-status.ts";
const stamp = "2026-12-01T00:00:00.000Z";
const now = "2026-12-25T00:00:00.000Z";
const repo = (overrides = {}) => ({ latestCommit: null, openPulls: [], latestRelease: null, latestWorkflowRun: null, ...overrides });
const approval = (createdAt = stamp) => ({ type: "homologation", projectId: "demo", status: "PASS", createdAt });
const lifecycle = (overrides = {}) => ({
  type: "project_lifecycle", projectId: "demo", status: null, productStatus: "operation", deliveryPhase: "maintenance",
  createdAt: stamp, observedAt: stamp, sourceUrl: "https://github.com/mmcromero/demo/issues/1",
  summary: "Operação comprovada", version: "1.0.0", ...overrides
});
const status = (records=[],repos=[repo()],timeline=[],project="demo") => getProjectStatus(project,repos,records,timeline,now);

describe("estado durável do produto e fase independente da entrega", () => {
  it("preserva encerramento terminal explicitamente registrado", () => {
    expect(status([lifecycle()],[],[{category:"project_cancelled",occurredAt:stamp,confidence:"confirmed"}])).toMatchObject({status:"cancelled",label:"CANCELADO",phase:"paused"});
    expect(status([],[],[{category:"project_end",occurredAt:stamp,confidence:"confirmed"}])).toMatchObject({status:"finished",label:"FINALIZADO",phase:"complete"});
  });
  it("não usa evento terminal desconhecido/futuro como decisão", () => {
    expect(status([lifecycle()],[],[{category:"project_cancelled",occurredAt:stamp,confidence:"unknown"}]).status).toBe("operation");
    expect(status([lifecycle()],[],[{category:"project_cancelled",occurredAt:"2027-01-01T00:00:00.000Z"}]).status).toBe("operation");
  });
  it("exibe operação e manutenção com fonte e versão", () => {
    expect(status([lifecycle()])).toMatchObject({status:"operation",label:"EM OPERAÇÃO",phase:"maintenance",phaseLabel:"MANUTENÇÃO",sourceUrl:"https://github.com/mmcromero/demo/issues/1",version:"1.0.0",evidenceAt:stamp});
  });
  it("uma atualização em desenvolvimento NÃO rebaixa produto operacional", () => {
    const record=lifecycle({deliveryPhase:"development",createdAt:"2026-12-05T00:00:00.000Z"});
    expect(status([record,lifecycle()],[repo({latestCommit:{date:"2026-12-09T00:00:00.000Z"}})])).toMatchObject({status:"operation",phase:"development",phaseLabel:"EM DESENVOLVIMENTO"});
  });
  it("fase em teste explicitamente registrada não muda operação", () => {
    expect(status([lifecycle({deliveryPhase:"testing"})])).toMatchObject({status:"operation",phase:"testing"});
  });
  it("commit, PR, release e workflow jamais provam estado ou fase", () => {
    const activity=repo({latestCommit:{date:stamp},openPulls:[{updatedAt:stamp}],latestRelease:{prerelease:true,publishedAt:stamp},latestWorkflowRun:{status:"in_progress",updatedAt:stamp}});
    expect(status([],[activity])).toMatchObject({status:"unknown",phase:"unknown"});
    expect(status([lifecycle()],[activity])).toMatchObject({status:"operation",phase:"maintenance"});
  });
  it("PASS histórico isolado não implica operação nem homologação integral", () => {
    expect(status([approval()]).status).toBe("unknown");
    expect(status([approval()]).reason).toContain("registro histórico");
  });
  it("FAIL de uma nova entrega isolada não revoga operação anterior", () => {
    expect(status([lifecycle(),{...approval("2026-12-02T00:00:00.000Z"),status:"FAIL"}]).status).toBe("operation");
  });
  it("maturidade só muda por decisão evidenciada (nova decisão mais recente)", () => {
    expect(status([lifecycle({productStatus:"paused",deliveryPhase:"paused",createdAt:"2026-12-02T00:00:00.000Z"}),lifecycle()])).toMatchObject({status:"paused",phase:"paused"});
    expect(status([lifecycle({productStatus:"homologation",deliveryPhase:"homologation"})])).toMatchObject({status:"homologation",phase:"homologation"});
  });
  it("não inventa estado quando fonte, data ou enum são inválidos", () => {
    for(const r of [lifecycle({sourceUrl:null}),lifecycle({sourceUrl:"javascript:alert(1)"}),lifecycle({sourceUrl:"https://user:pass@a.test"}),lifecycle({observedAt:"invalid"}),lifecycle({productStatus:"bogus"}),lifecycle({productStatus:"toString"})])
      expect(status([r]).status).toBe("unknown");
  });
  it("preserva fonte operacional quando apenas a fase muda", () => {
    const later=lifecycle({productStatus:null,deliveryPhase:"testing",createdAt:"2026-12-03T00:00:00.000Z",observedAt:"2026-12-03T00:00:00.000Z",sourceUrl:"https://github.com/mmcromero/demo/issues/2",summary:"Teste da melhoria"});
    expect(status([later,lifecycle()])).toMatchObject({status:"operation",phase:"testing",reason:"Operação comprovada",sourceUrl:"https://github.com/mmcromero/demo/issues/1",phaseSourceUrl:"https://github.com/mmcromero/demo/issues/2",phaseReason:"Teste da melhoria"});
    expect(status([later])).toMatchObject({status:"unknown",phase:"testing"});
  });
  it("não inventa fase quando seu enum é inválido", () => {
    expect(status([lifecycle({deliveryPhase:"bogus"})])).toMatchObject({status:"operation",phase:"unknown"});
  });
  it("reconhece legado Artesão e ignora decisões de outro projeto", () => {
    expect(status([lifecycle({projectId:"artesao_digital"})],[],[],"artesao-digital").status).toBe("operation");
    expect(status([lifecycle({projectId:"other"})]).status).toBe("unknown");
  });
  it("preserva ordem do ledger em timestamps iguais", () => {
    expect(status([lifecycle({productStatus:"discontinued",deliveryPhase:"complete"}),lifecycle()]).status).toBe("discontinued");
  });
});
