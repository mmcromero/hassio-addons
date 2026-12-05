import {describe,it,expect} from "vitest";
import {readFile} from "node:fs/promises";
import path from "node:path";
import {fileURLToPath} from "node:url";

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),"..");
describe("pareamento mTLS Central/OpenBao — wiring",()=>{
 it("mantém a rota, a allowlist Ingress, o cliente API e o formulário UI conectados",async()=>{
  const [server,ingress,api,ui]=await Promise.all([
   readFile(path.join(root,"server/index.mjs"),"utf8"),
   readFile(path.join(root,"server/ingress.mjs"),"utf8"),
   readFile(path.join(root,"src/api/client.ts"),"utf8"),
   readFile(path.join(root,"src/main.ts"),"utf8")
  ]);
  expect(server).toContain("configureOpenBaoConnection");
  expect(server).toContain("/api/v1/openbao/configure");
  expect(ingress).toContain("/api/v1/openbao/configure");
  expect(api).toContain("configureOpenBaoConnection(serverCertificate");
  expect(ui).toContain("Configurar conexão mTLS");
  expect(ui).toContain("configureOpenBaoConnection(serverField.value)");
  expect(server).toContain("openBaoVerification:verification");
  expect(api).toContain("openBaoVerification?:OpenBaoVerification");
  expect(ui).toContain("Verificar conexão mTLS");
  expect(ui).toContain('if(state!=="identity_missing"&&state!=="configuration_missing")return panel');
 });
});
