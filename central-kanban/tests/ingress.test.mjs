import {describe,expect,it} from "vitest";
import {getIngressBasePath,isAllowedPostPath,isIngressPeer,isLoopbackPeer,isN8nPeer,isKanbanMcpPeer,normalizePeerAddress,stripIngressPath} from "../server/ingress.mjs";
describe("fronteira de confiança do Home Assistant Ingress",()=>{
 it("normaliza IPv4 mapeado em IPv6 e valida o peer real",()=>{
  expect(normalizePeerAddress("::ffff:172.30.32.2")).toBe("172.30.32.2");
  expect(isIngressPeer("172.30.32.2")).toBe(true);
  expect(isIngressPeer("172.30.32.3")).toBe(false);
  expect(isIngressPeer("127.0.0.1")).toBe(false);
  expect(isLoopbackPeer("::ffff:127.0.0.1")).toBe(true);
 });
 it("aceita somente o prefixo de Ingress com um segmento de token",()=>{
  expect(getIngressBasePath("/api/hassio_ingress/opaque-token_123")).toBe("/api/hassio_ingress/opaque-token_123");
  expect(getIngressBasePath("/api/hassio_ingress/opaque-token_123/")).toBe("/api/hassio_ingress/opaque-token_123");
  expect(getIngressBasePath("/api/other/opaque-token")).toBeNull();
  expect(getIngressBasePath("/api/hassio_ingress/token/extra")).toBeNull();
  expect(getIngressBasePath("/api/hassio_ingress/../admin")).toBeNull();
  expect(getIngressBasePath("/api/hassio_ingress/.")).toBeNull();
  expect(getIngressBasePath(undefined)).toBeNull();
 });
 it("remove somente o prefixo exato quando o proxy o preserva",()=>{
  const base="/api/hassio_ingress/token-123";
  expect(stripIngressPath(base,base)).toBe("/");
  expect(stripIngressPath(base+"/",base)).toBe("/");
  expect(stripIngressPath(base+"/assets/app.js",base)).toBe("/assets/app.js");
  expect(stripIngressPath(base+"/api/health",base)).toBe("/api/health");
  expect(stripIngressPath("/api/hassio_ingress/token-123x/api/health",base)).toBeNull();
  expect(stripIngressPath("/api/hassio_ingress/other/api/health",base)).toBeNull();
 });
 it("preserva caminhos relativos à aplicação quando o proxy já removeu o prefixo",()=>{
  const base="/api/hassio_ingress/token-123";
  expect(stripIngressPath("/",base)).toBe("/");
  expect(stripIngressPath("//",base)).toBe("/");
  expect(stripIngressPath("/assets/app.js",base)).toBe("/assets/app.js");
  expect(stripIngressPath("/api/health",base)).toBe("/api/health");
  expect(stripIngressPath("/projects/avisaqui",base)).toBe("/projects/avisaqui");
  expect(stripIngressPath("api/health",base)).toBeNull();
 });
 it("aceita somente o peer n8n explicitamente configurado",()=>{
  expect(isN8nPeer("172.30.33.18","172.30.33.18")).toBe(true);
  expect(isN8nPeer("::ffff:172.30.33.18","172.30.33.18")).toBe(true);
  expect(isN8nPeer("172.30.33.19","172.30.33.18")).toBe(false);
  expect(isN8nPeer("172.30.33.18","")).toBe(false);
  expect(isN8nPeer("172.30.32.2","172.30.33.18")).toBe(false);
 });

 it("permite somente o endpoint same-origin do diagnóstico Kanban",()=>{
  expect(isAllowedPostPath("/api/v1/kanban/diagnostic")).toBe(true);
  expect(isAllowedPostPath("/api/v1/kanban/diagnostic/extra")).toBe(false);
 });

 it("permite somente as duas rotas exatas de gravação de credenciais",()=>{
  expect(isAllowedPostPath("/api/v1/credentials/store")).toBe(true);
  expect(isAllowedPostPath("/api/v1/credentials/kanban-manual")).toBe(true);
  expect(isAllowedPostPath("/api/v1/credentials/store/extra")).toBe(false);
  expect(isAllowedPostPath("/api/v1/credentials/kanban-manual/extra")).toBe(false);
 });
});
 it("mantém MCP restrito ao loopback ou peer n8n autorizado, nunca Ingress",()=>{
  expect(isKanbanMcpPeer("127.0.0.1")).toBe(true);
  expect(isKanbanMcpPeer("172.30.33.13",{n8nPeer:"172.30.33.13"})).toBe(false);
  expect(isKanbanMcpPeer("::ffff:172.30.33.13",{allowN8n:true,n8nPeer:"172.30.33.13"})).toBe(true);
  expect(isKanbanMcpPeer("172.30.33.14",{allowN8n:true,n8nPeer:"172.30.33.13"})).toBe(false);
  expect(isKanbanMcpPeer("172.30.32.2",{allowN8n:true,n8nPeer:"172.30.32.2"})).toBe(false);
  expect(isKanbanMcpPeer("192.168.1.2",{allowN8n:true,n8nPeer:"192.168.1.2"})).toBe(false);
  expect(isAllowedPostPath("/internal/kanban-mcp")).toBe(false);
 });
