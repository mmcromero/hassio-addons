import { describe, expect, it } from "vitest";
import { buildClaudeProjectChatUrl } from "../src/project-chat-link.ts";

describe("Iniciar conversa com o Claude", () => {
  const url = new URL(buildClaudeProjectChatUrl({
    id: "demo", name: "Projeto de demonstração",
    repositories: [{ fullName: "mmcromero/demo", role: "Fonte" }]
  }));
  const prompt = url.searchParams.get("q") || "";

  it("abre uma conversa nova no Claude com o projeto preenchido", () => {
    expect(url.origin + url.pathname).toBe("https://claude.ai/new");
    expect(prompt).toContain("Projeto de demonstração");
    expect(prompt).toContain("mmcromero/demo");
  });

  it("pede a continuidade ao Obsidian, sem Issues do GitHub", () => {
    expect(prompt).toContain("Obsidian");
    expect(prompt).toContain("40-Agentes/Dot/AGENTS.md");
    expect(prompt).not.toContain("Issue");
    expect(prompt.length).toBeLessThan(1000);
  });
});
