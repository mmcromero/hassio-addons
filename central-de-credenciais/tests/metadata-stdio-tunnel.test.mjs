import {describe,it,expect} from "vitest";
import {mkdtemp,writeFile,chmod,access,rm,symlink,mkdir,lstat} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {EventEmitter} from "node:events";
import {PassThrough} from "node:stream";
import {createMetadataStdioTunnel} from "../server/metadata-stdio-tunnel.mjs";
import {prepareTunnelCredential} from "../server/tunnel-credential.mjs";

describe("OpenAI Secure MCP Tunnel da Central",()=>{
 it("mantém qualification sem iniciar túnel",async()=>{
  let spawned=false;
  const tunnel=createMetadataStdioTunnel({mode:"qualification",spawnProcess:()=>{spawned=true;throw Error("unexpected");}});
  await tunnel.start();
  expect(spawned).toBe(false);
  expect(tunnel.status().tunnelState).toBe("MCP_STDIO_QUALIFICATION_READY");
  expect(tunnel.status().credentialState).toBe("missing");
  expect(tunnel.status().tools).toEqual(["credential_prepare","credential_request_status","credential_edit","credential_delete"]);
 });
 it("exige Tunnel ID e arquivo de credencial antes de ativar",async()=>{
  const noId=createMetadataStdioTunnel({mode:"active",keyState:"ready",keyFile:"/tmp/key"});
  await noId.start();
  expect(noId.status().tunnelState).toBe("MCP_TUNNEL_ID_REQUIRED");
  const noKey=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture",keyState:"missing"});
  await noKey.start();
  expect(noKey.status().tunnelState).toBe("MCP_TUNNEL_CREDENTIAL_MISSING");
 });
 it("preserva a causa específica detectada pelo launcher",async()=>{
  const tunnel=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture123",keyState:"source_permissions_invalid"});
  await tunnel.start();
  expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_CREDENTIAL_SOURCE_PERMISSIONS_INVALID");
  expect(tunnel.status().credentialState).toBe("source_permissions_invalid");
 });
 it("rejeita cópia de runtime que seja link simbólico",async()=>{
  const root=await mkdtemp(path.join(tmpdir(),"central-tunnel-"));
  try{
   const target=path.join(root,"target-key"),keyFile=path.join(root,"tunnel-api-key");
   await writeFile(target,"fixture-runtime-key",{mode:0o600});
   await symlink(target,keyFile);
   const tunnel=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture123",keyFile,keyState:"ready"});
   await tunnel.start();
   expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_CREDENTIAL_DESTINATION_SYMLINK");
  }finally{await rm(root,{recursive:true,force:true});}
 });
 it("inicia o cliente com STDIO, observa prontidão e remove token efêmero ao parar",async()=>{
  const root=await mkdtemp(path.join(tmpdir(),"central-tunnel-"));
  try{
   const tokenDirectory=path.join(root,"runtime"),keyFile=path.join(root,"tunnel-api-key");
   await writeFile(keyFile,"fixture-runtime-key",{mode:0o600});
   await chmod(keyFile,0o600);
   let captured=null,child;
   const fakeSpawn=(binary,args,options)=>{
    captured={binary,args,options};
    child=new EventEmitter();child.stdout=new PassThrough();child.stderr=new PassThrough();
    child.kill=signal=>{queueMicrotask(()=>child.emit("exit",null,signal));return true;};
    return child;
   };
   const tunnel=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture123",keyFile,keyState:"ready",internalToken:"a".repeat(43),tokenDirectory,spawnProcess:fakeSpawn});
   await tunnel.start();
   expect(captured.binary).toBe("/usr/local/bin/tunnel-client");
   expect(captured.args).toContain("--control-plane.tunnel-id=tunnel_fixture123");
   expect(captured.args).toContain("--mcp.command=/usr/local/bin/node /app/server/metadata-mcp-stdio.mjs");
   expect(captured.args).toContain("--control-plane.api-key=file:"+keyFile);
   expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_STARTING");
   expect(tunnel.status().credentialState).toBe("validated");
   child.stderr.write("INFO tunnel metadata fetched\n");
   await new Promise(resolve=>setImmediate(resolve));
   expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_CONTROL_PLANE_READY");
   child.stdout.write("INFO poller started\n");
   await new Promise(resolve=>setImmediate(resolve));
   expect(tunnel.status().ready).toBe(true);
   child.stdout.write("INFO dispatcher forwarded command to MCP server\n");
   await new Promise(resolve=>setImmediate(resolve));
   expect(tunnel.status().connected).toBe(true);
   await tunnel.stop();
   expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_STOPPED");
   await expect(access(path.join(tokenDirectory,"internal-token"))).rejects.toBeTruthy();
  }finally{await rm(root,{recursive:true,force:true});}
 });
 it("registra erro do control plane sem expor chave ou bearer",async()=>{
  const root=await mkdtemp(path.join(tmpdir(),"central-tunnel-"));
  try{
   const tokenDirectory=path.join(root,"runtime"),keyFile=path.join(root,"tunnel-api-key");
   await writeFile(keyFile,"fixture-runtime-key",{mode:0o600});
   const events=[];let child;
   const fakeSpawn=()=>{child=new EventEmitter();child.stdout=new PassThrough();child.stderr=new PassThrough();child.kill=signal=>{queueMicrotask(()=>child.emit("exit",null,signal));return true;};return child;};
   const tunnel=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture123",keyFile,keyState:"ready",internalToken:"b".repeat(43),tokenDirectory,spawnProcess:fakeSpawn,report:event=>events.push(event)});
   await tunnel.start();
   child.stderr.write("ERROR 401 Unauthorized api_key=sk-proj-abcdefghijklmnopqrstuvwxyz123456 Bearer bearer-secret-value-123456789\n");
   await new Promise(resolve=>setImmediate(resolve));
   expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_CONTROL_PLANE_AUTH_REJECTED");
   const event=events.find(item=>item.stage==="metadata_mcp_client");
   expect(event.code).toBe("MCP_TUNNEL_CONTROL_PLANE_AUTH_REJECTED");
   expect(event.message).not.toContain("sk-proj-abcdefghijklmnopqrstuvwxyz123456");
   expect(event.message).not.toContain("bearer-secret-value-123456789");
   await tunnel.stop();
  }finally{await rm(root,{recursive:true,force:true});}
 });
});

describe("preparação privada da credencial OpenAI",()=>{
 const fixture=async()=>{const root=await mkdtemp(path.join(tmpdir(),"central-key-"));return {root,source:path.join(root,"source-key"),destination:path.join(root,"runtime","tunnel-api-key"),cleanup:()=>rm(root,{recursive:true,force:true})};};
 const ids=(sourceUid=process.getuid())=>({sourceUid,serviceUid:process.getuid(),serviceGid:process.getgid()});
 it("copia arquivo protegido para cópia central 0600",async()=>{
  const f=await fixture();
  try{
   await mkdir(path.dirname(f.destination),{recursive:true});
   await writeFile(f.source,"fixture-runtime-key",{mode:0o600});
   const r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});
   expect(r.state).toBe("ready");
   expect(r.diagnostics.source.owner).toBe(process.getuid()===0?"root":"other");
   expect(r.diagnostics.source.permissions).toBe("valid");
   expect(r.diagnostics.copy).toBe("complete");
   expect(r.diagnostics.destination.owner).toBe("central");
   expect(r.diagnostics.destination.mode).toBe("0600");
   expect(r.diagnostics).not.toHaveProperty("content");
   const st=await lstat(f.destination);expect(st.mode&0o7777).toBe(0o600);
  }finally{await f.cleanup();}
 });
 it("aceita origem 0400",async()=>{
  const f=await fixture();try{await mkdir(path.dirname(f.destination),{recursive:true});await writeFile(f.source,"fixture-runtime-key",{mode:0o400});const r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});expect(r.state).toBe("ready");expect(r.diagnostics.source.mode).toBe("0400");}finally{await f.cleanup();}
 });
 it("remove cópia anterior quando a origem não existe",async()=>{
  const f=await fixture();try{await mkdir(path.dirname(f.destination),{recursive:true});await writeFile(f.destination,"stale-key",{mode:0o600});const r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});expect(r.state).toBe("missing");await expect(access(f.destination)).rejects.toBeTruthy();}finally{await f.cleanup();}
 });
 it("rejeita link simbólico na origem",async()=>{
  const f=await fixture();try{await mkdir(path.dirname(f.destination),{recursive:true});const target=path.join(f.root,"target");await writeFile(target,"fixture-runtime-key",{mode:0o600});await symlink(target,f.source);const r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});expect(r.state).toBe("source_symlink");}finally{await f.cleanup();}
 });
 it("rejeita proprietário diferente do esperado",async()=>{
  const f=await fixture();try{await mkdir(path.dirname(f.destination),{recursive:true});await writeFile(f.source,"fixture-runtime-key",{mode:0o600});const r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids(process.getuid()+1)});expect(r.state).toBe("source_owner_invalid");}finally{await f.cleanup();}
 });
 it("rejeita permissões abertas e arquivos acima do limite",async()=>{
  const f=await fixture();try{await mkdir(path.dirname(f.destination),{recursive:true});await writeFile(f.source,"fixture-runtime-key",{mode:0o644});await chmod(f.source,0o644);let r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});expect(r.state).toBe("source_permissions_invalid");await writeFile(f.source,"x".repeat(4097));await chmod(f.source,0o600);r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});expect(r.state).toBe("source_size_invalid");}finally{await f.cleanup();}
 });
 it("não substitui diretório no destino",async()=>{
  const f=await fixture();try{await mkdir(path.dirname(f.destination),{recursive:true});await mkdir(f.destination);await writeFile(f.source,"fixture-runtime-key",{mode:0o600});const r=await prepareTunnelCredential({sourceFile:f.source,destinationFile:f.destination,...ids()});expect(r.state).toBe("destination_not_regular");}finally{await f.cleanup();}
 });
});
