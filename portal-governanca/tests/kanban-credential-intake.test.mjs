import {describe,expect,it} from "vitest";
import {createHash} from "node:crypto";
import {kanbanCredentialContract,kanbanCredentialDefinition,kanbanCredentialMetadata,kanbanCredentialProfileId,validateKanbanCredentialRequest} from "../server/kanban-credential-intake.mjs";

describe("entrada manual de credenciais Kanban G6",()=>{
 it("define PAT positivo com repo+project e PAT negativo somente project",()=>{
  expect(kanbanCredentialContract("github-pat-positive").scope).toEqual(["project","repo"]);
  expect(kanbanCredentialContract("github-pat-negative").scope).toEqual(["project"]);
  expect(kanbanCredentialDefinition("github-pat-negative").scopeLabel).toContain("sem repo");
 });
 it("gera referência estável correspondente ao caminho KV v2",()=>{
  const path="external-credentials/data/github/kanban-g6/github-pat-positive";
  expect(kanbanCredentialProfileId("github-pat-positive")).toBe(createHash("sha256").update(path).digest("hex").slice(0,32));
 });
 it("aceita somente os dois tipos autorizados, valor não vazio e expiração opcional válida",()=>{
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"ghp_synthetic_test_value",expiresAt:""})).toMatchObject({credentialId:"github-pat-positive"});
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-negative",value:"synthetic",expiresAt:"2027-01-31"}).expiresAt).toBe("2027-01-31");
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-production",value:"synthetic"})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"synthetic",extra:"x"})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:""})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"synthetic\n"})).toBeNull();
  expect(validateKanbanCredentialRequest({credentialId:"github-pat-positive",value:"synthetic",expiresAt:"2027-02-31"})).toBeNull();
 });
 it("prepara metadados sem conter valor secreto",()=>{
  const metadata=kanbanCredentialMetadata("github-pat-positive","a".repeat(32),"");
  expect(metadata.vaultItemId).toBe("a".repeat(32));
  expect(metadata.notes).not.toContain("ghp_");
  expect(metadata).not.toHaveProperty("value");
 });
});
