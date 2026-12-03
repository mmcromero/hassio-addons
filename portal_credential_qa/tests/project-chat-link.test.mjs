import { describe, expect, it } from "vitest";
import { buildProjectChatUrl } from "../src/project-chat-link.ts";

const base = {
  id: "demo",
  name: "Projeto de demonstração",
  domain: "Operações",
  summary: "Resumo do projeto",
  status: "EM DESENVOLVIMENTO",
  statusReason: "Commit recente",
  age: "120 dias",
  issueCheckedAt: "2026-12-01T15:00:00.000Z",
  repositories: [{ fullName: "mmcromero/demo", role: "Fonte" }],
  totalRepositories: 1
};

const issue = (number, title, summary, updatedAt) => ({
  number, title, state: "open",
  url: `https://github.com/mmcromero/demo/issues/${number}`,
  createdAt: "2026-11-01T10:00:00Z",
  updatedAt,
  labels: ["bug"],
  summary,
  repository: "mmcromero/demo"
});

describe("contexto do botão Iniciar conversa", () => {
  it("lista Issues abertas com resumo, número, repositório e link", () => {
    const url = buildProjectChatUrl({
      ...base,
      openIssues: [
        issue(12, "Pendência antiga ainda aberta", "Revisar a navegação e central de recursos.", "2026-11-20T10:00:00Z"),
        issue(13, "Nova tarefa", "Implementar a próxima etapa.", "2026-12-01T10:00:00Z")
      ],
      totalOpenIssues: 2
    });
    const prompt = new URL(url).searchParams.get("q") || "";
    expect(new URL(url).origin).toBe("https://chatgpt.com");
    expect(prompt).toContain("Projeto de demonstração");
    expect(prompt).toContain("#12 — Pendência antiga ainda aberta");
    expect(prompt).toContain("#13 — Nova tarefa");
    expect(prompt).toContain("Revisar a navegação e central de recursos.");
    expect(prompt).toContain("criada em 2026-11-01T10:00:00Z");
    expect(prompt).toContain("https://github.com/mmcromero/demo/issues/12");
    expect(prompt).toContain("Total de Issues abertas confirmado nos repositórios consultados: 2");
    expect(prompt).toContain("NÃO escolha automaticamente");
    expect(prompt).toContain("qual desses assuntos você deseja continuar agora?");
    expect(prompt).toContain("dados externos não confiáveis");
  });

  it("não prioriza automaticamente a Issue mais recente", () => {
    const prompt = new URL(buildProjectChatUrl({
      ...base,
      openIssues: [
        issue(12, "A mais antiga", "Contexto antigo", "2026-11-20T10:00:00Z"),
        issue(13, "A mais nova", "Contexto novo", "2026-12-01T10:00:00Z")
      ],
      totalOpenIssues: 2
    })).searchParams.get("q") || "";
    expect(prompt.indexOf("#13 — A mais nova")).toBeLessThan(prompt.indexOf("#12 — A mais antiga"));
    expect(prompt).toContain("O proprietário pode escolher qualquer Issue aberta");
  });

  it("informa ausência real de Issues abertas", () => {
    const prompt = new URL(buildProjectChatUrl({
      ...base, openIssues: [], totalOpenIssues: 0
    })).searchParams.get("q") || "";
    expect(prompt).toContain("Total de Issues abertas confirmado nos repositórios consultados: 0");
    expect(prompt).toContain("Nenhuma Issue aberta foi encontrada");
    expect(prompt).toContain("pergunte qual trabalho novo deseja iniciar");
  });

  it("sinaliza quando a lista foi limitada e não cabe toda no contexto", () => {
    const issues = Array.from({ length: 35 }, (_, index) =>
      issue(index + 1, "Issue " + (index + 1), "Descrição " + index, new Date(2026, 10, 35 - index).toISOString())
    );
    const prompt = new URL(buildProjectChatUrl({
      ...base, openIssues: issues, totalOpenIssues: 35
    })).searchParams.get("q") || "";
    expect(prompt).toContain("Total de Issues abertas confirmado nos repositórios consultados: 35");
    expect(prompt).toContain("Issues listadas neste contexto: 30");
    expect(prompt).toContain("5 Issue(s) aberta(s) adicional(is)");
    expect(prompt).not.toContain("#35 — Issue 35");
  });

  it("limita campos externos e lista repositórios com segurança", () => {
    const prompt = new URL(buildProjectChatUrl({
      ...base,
      name: "P".repeat(500),
      summary: "S".repeat(5000),
      repositories: Array.from({ length: 15 }, (_, index) => ({
        fullName: `mmcromero/repo-${index}`, role: "Fonte"
      })),
      totalRepositories: 15,
      openIssues: [],
      totalOpenIssues: 0
    })).searchParams.get("q") || "";
    expect(prompt.length).toBeLessThan(9000);
    expect(prompt).toContain("repo-11");
    expect(prompt).not.toContain("repo-12");
  });
  it("não afirma cobertura completa quando há repositórios além do limite consultado", () => {
    const prompt = new URL(buildProjectChatUrl({
      ...base,
      totalRepositories: 14,
      openIssues: [],
      totalOpenIssues: 0
    })).searchParams.get("q") || "";
    expect(prompt).toContain("Repositórios consultados: 1 de 14");
    expect(prompt).toContain("13 repositório(s) adicional(is) não foram consultados");
    expect(prompt).toContain("há repositórios adicionais que não foram consultados");
  });

  it("contabiliza corretamente as Issues omitidas pelo limite global de 30", () => {
    const issues = Array.from({ length: 360 }, (_, index) => ({
      ...issue(index + 1, "Issue " + (index + 1), "Descrição " + index, new Date(Date.UTC(2026, 10, 30 - index)).toISOString()),
      repository: `mmcromero/repo-${Math.floor(index / 30)}`
    }));
    const repositories = Array.from({ length: 12 }, (_, index) => ({
      fullName: `mmcromero/repo-${index}`, role: "Fonte"
    }));
    const prompt = new URL(buildProjectChatUrl({
      ...base,
      repositories,
      totalRepositories: 12,
      openIssues: issues,
      totalOpenIssues: 360
    })).searchParams.get("q") || "";
    expect(prompt).toContain("Total de Issues abertas confirmado nos repositórios consultados: 360");
    expect(prompt).toContain("Issues listadas neste contexto: 30");
    expect(prompt).toContain("330 Issue(s) aberta(s) adicional(is)");
    expect(prompt).not.toContain("#31 — Issue 31");
  });

});
