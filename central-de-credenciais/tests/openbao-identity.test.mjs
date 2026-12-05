import {afterEach,describe,expect,it} from "vitest";
import {mkdtemp,mkdir,readFile,stat,writeFile,chmod,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {ensureCentralClientIdentity,configureOpenBaoConnection,inspectCentralClientIdentity} from "../server/openbao-identity.mjs";
import {execFile as execFileCallback} from "node:child_process";
import {promisify} from "node:util";
const execFile=promisify(execFileCallback);

const roots=[];
async function workspace(){const root=await mkdtemp(path.join(tmpdir(),"central-openbao-identity-"));roots.push(root);return root;}
afterEach(async()=>{await Promise.all(roots.splice(0).map(root=>rm(root,{recursive:true,force:true})));});

describe("identidade mTLS exclusiva da Central",()=>{
 it("verifica sem criar ou substituir identidade persistida",async()=>{
  const root=await workspace();const directory=path.join(root,"openbao-admin");
  expect(await inspectCentralClientIdentity(directory)).toBeNull();
  await expect(stat(directory)).rejects.toMatchObject({code:"ENOENT"});
  const original=await ensureCentralClientIdentity(directory,{allowedRoot:root});
  expect(await inspectCentralClientIdentity(directory)).toEqual(original);
  expect(await inspectCentralClientIdentity(directory)).toEqual(original);
 },30000);
 it("gera certificado clientAuth próprio e mantém a chave privada no volume",async()=>{
  const root=await workspace();const directory=path.join(root,"openbao-admin");
  const identity=await ensureCentralClientIdentity(directory,{allowedRoot:root});
  expect(identity.subject).toBe("CN=central-de-credenciais");
  expect(identity.fingerprint).toMatch(/^[a-f0-9]{64}$/);
  expect(identity.certificate).toContain("-----BEGIN CERTIFICATE-----");
  expect(identity.certificate).not.toContain("PRIVATE KEY");
  const key=await stat(path.join(directory,"identity","client-key.pem"));
  expect(key.mode&0o777).toBe(0o600);
  const cert=await stat(path.join(directory,"identity","client.pem"));
  expect(cert.mode&0o777).toBe(0o600);
  expect((await stat(path.join(directory,"identity"))).mode&0o777).toBe(0o700);
 },30000);
 it("é idempotente e não substitui uma identidade já criada",async()=>{
  const root=await workspace();const directory=path.join(root,"openbao-admin");
  const first=await ensureCentralClientIdentity(directory,{allowedRoot:root});
  const second=await ensureCentralClientIdentity(directory,{allowedRoot:root});
  expect(second).toEqual(first);
 });
 it("falha fechado se encontrar identidade parcial",async()=>{
  const root=await workspace();const directory=path.join(root,"openbao-admin");
  const identityDir=path.join(directory,"identity");
  await mkdir(identityDir,{recursive:true,mode:0o700});
  await writeFile(path.join(identityDir,"client.pem"),"partial",{mode:0o600});
  await expect(ensureCentralClientIdentity(directory,{allowedRoot:root})).rejects.toThrow("OPENBAO_IDENTITY_INCOMPLETE");
 });
 it("rejeita certificado e chave que não formam o mesmo par",async()=>{
  const root=await workspace();
  const a=await ensureCentralClientIdentity(path.join(root,"a"),{allowedRoot:root});
  const b=await ensureCentralClientIdentity(path.join(root,"b"),{allowedRoot:root});
  const directory=path.join(root,"broken");
  const identityDir=path.join(directory,"identity");
  await mkdir(identityDir,{recursive:true,mode:0o700});
  await writeFile(path.join(identityDir,"client.pem"),a.certificate,{mode:0o600});
  const key=await readFile(path.join(root,"b","identity","client-key.pem"));
  await writeFile(path.join(identityDir,"client-key.pem"),key,{mode:0o600});
  await expect(ensureCentralClientIdentity(directory,{allowedRoot:root})).rejects.toThrow("OPENBAO_IDENTITY_VALIDATION_FAILED");
 },30000);
 it("configura conexão somente com o certificado público esperado do OpenBao",async()=>{
  const root=await workspace();const directory=path.join(root,"openbao-admin");
  const serverKey=path.join(root,"server-key.pem"),serverCert=path.join(root,"server.pem");
  await execFile("openssl",["req","-x509","-newkey","rsa:2048","-nodes","-sha256","-days","90","-subj","/CN=45c28620-openbao-server","-addext","subjectAltName=DNS:45c28620-openbao","-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage=serverAuth","-keyout",serverKey,"-out",serverCert],{timeout:20000});
  const certificate=await readFile(serverCert,"utf8");
  const configured=await configureOpenBaoConnection(directory,certificate,{allowedRoot:root});
  expect(configured.origin).toBe("https://45c28620-openbao:18447");
  expect(configured.fingerprint).toMatch(/^[a-f0-9]{64}$/);
  expect((await readFile(path.join(directory,"origin"),"utf8")).trim()).toBe(configured.origin);
  expect(await readFile(path.join(directory,"ca.pem"),"utf8")).toBe(certificate);
  expect((await stat(path.join(directory,"ca.pem"))).mode&0o777).toBe(0o600);
  await expect(configureOpenBaoConnection(directory,certificate,{allowedRoot:root})).resolves.toEqual(configured);
 },30000);
 it("recusa diretório fora do volume persistente da Central",async()=>{
  await expect(ensureCentralClientIdentity("/tmp/not-central")).rejects.toThrow("OPENBAO_IDENTITY_PATH_INVALID");
 });
});
