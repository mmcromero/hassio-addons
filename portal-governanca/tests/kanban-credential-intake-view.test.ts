import {describe,expect,it} from "vitest";
import {kanbanCredentialIntakePanel} from "../src/kanban-credential-intake";

const base={items:[],total:0,audit:[],integrity:"valid" as const};

describe("painel manual de credenciais Kanban",()=>{
 it("identifica OAuth existente sem solicitar token e nomeia os dois PATs",()=>{
  const html=kanbanCredentialIntakePanel(base);
  expect(html).toContain("OAuth ChatGPT → MCP Kanban");
  expect(html).toContain("Já configurada");
  expect(html).toContain("GitHub PAT positivo — Kanban G6");
  expect(html).toContain("GitHub PAT negativo — Kanban G6");
  expect(html).toContain("repo + project");
  expect(html).toContain("project (sem repo)");
  expect(html.match(/data-kanban-secret/g)).toHaveLength(2);
  expect(html.match(/data-kanban-secret[^>]*disabled/g)).toHaveLength(2);
 });
 it("só mostra campos de senha quando a escrita segura do OpenBao está disponível",()=>{
  const disabled=kanbanCredentialIntakePanel(base);
  expect(disabled).toContain("não cole o token enquanto estiverem desabilitados");
  expect(disabled.match(/data-kanban-secret/g)).toHaveLength(2);
  expect(disabled.match(/data-kanban-secret[^>]*disabled/g)).toHaveLength(2);
  const enabled=kanbanCredentialIntakePanel({...base,kanbanManualVaultEnabled:true,kanbanVaultItems:[]});
  expect(enabled.match(/data-kanban-secret/g)).toHaveLength(2);
  expect(enabled).not.toMatch(/name="(?:token|secret|value)"/i);
  expect(enabled).toContain("Guardar no OpenBao");
 });
 it("não permite reenviar um PAT que já consta como armazenado",()=>{
  const html=kanbanCredentialIntakePanel({...base,kanbanManualVaultEnabled:true,kanbanVaultItems:[
   {id:"a".repeat(32),credentialId:"github-pat-positive",label:"PAT positivo",state:"stored"}
  ]});
  expect(html).toContain("Armazenada no OpenBao");
  expect(html).not.toContain('data-credential-id="github-pat-positive"');
  expect(html).toContain('data-credential-id="github-pat-negative"');
 });
});
