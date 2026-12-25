import { describe, expect, it } from "vitest";
import { buildMuseProjectChatUrl } from "../src/project-chat-link.ts";

describe("Iniciar conversa com o Muse", () => {
  const url = new URL(buildMuseProjectChatUrl({
    id: "demo", name: "Projeto de demonstração",
    repositories: [{ fullName: "mmcromero/demo", role: "Fonte" }]
  }));
  const prompt = url.searchParams.get("prompt") || "";

  it("abre uma conversa nova no Muse com o projeto preenchido", () => {
    expect(url.origin + url.pathname).toBe("https://muse.ai/chat");
    expect(prompt).toContain("Projeto de demonstração");
    expect(prompt).toContain("mmcromero/demo");
  });

  it("pede a continuidade ao Obsidian, sem Issues do GitHub", () => {
    expect(prompt).toContain("Obsidian");
    expect(prompt).toContain("40-Agentes/Dot/AGENTS.md");
    expect(prompt).not.toContain("Issue");
    expect(prompt.length).toBeLessThanOrEqual(512);
  });
});
