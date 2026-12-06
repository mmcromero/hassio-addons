import {describe,it,expect} from "vitest";
import {mkdtemp,writeFile,chmod,access,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {EventEmitter} from "node:events";
import {PassThrough} from "node:stream";
import {createMetadataStdioTunnel} from "../server/metadata-stdio-tunnel.mjs";
describe("OpenAI Secure MCP Tunnel da Central",()=>{
 it("mantém qualification sem iniciar túnel",async()=>{let spawned=false;const tunnel=createMetadataStdioTunnel({mode:"qualification",spawnProcess:()=>{spawned=true;throw Error("unexpected");}});await tunnel.start();expect(spawned).toBe(false);expect(tunnel.status().tunnelState).toBe("MCP_STDIO_QUALIFICATION_READY");expect(tunnel.status().tools).toEqual(["credential_prepare","credential_request_status"]);});
 it("exige Tunnel ID e arquivo de credencial antes de ativar",async()=>{const noId=createMetadataStdioTunnel({mode:"active",keyState:"ready",keyFile:"/tmp/key"});await noId.start();expect(noId.status().tunnelState).toBe("MCP_TUNNEL_ID_REQUIRED");const noKey=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture",keyState:"missing"});await noKey.start();expect(noKey.status().tunnelState).toBe("MCP_TUNNEL_CREDENTIAL_MISSING");});
 it("inicia o cliente com STDIO, observa prontidão e remove token efêmero ao parar",async()=>{
  const root=await mkdtemp(path.join(tmpdir(),"central-tunnel-")),tokenDirectory=path.join(root,"runtime"),keyFile=path.join(root,"tunnel-api-key");await writeFile(keyFile,"fixture-runtime-key",{mode:0o600});await chmod(keyFile,0o600);
  let captured=null,child;const fakeSpawn=(binary,args,options)=>{captured={binary,args,options};child=new EventEmitter();child.stdout=new PassThrough();child.stderr=new PassThrough();child.kill=signal=>{queueMicrotask(()=>child.emit("exit",null,signal));return true;};return child;};
  const tunnel=createMetadataStdioTunnel({mode:"active",tunnelId:"tunnel_fixture123",keyFile,keyState:"ready",internalToken:"a".repeat(43),tokenDirectory,spawnProcess:fakeSpawn});
  await tunnel.start();expect(captured.binary).toBe("/usr/local/bin/tunnel-client");expect(captured.args).toContain("--control-plane.tunnel-id=tunnel_fixture123");expect(captured.args).toContain("--mcp.command=/usr/local/bin/node /app/server/metadata-mcp-stdio.mjs");expect(captured.args).toContain("--control-plane.api-key=file:"+keyFile);expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_STARTING");
  child.stderr.write("INFO tunnel metadata fetched\n");await new Promise(resolve=>setImmediate(resolve));expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_CONTROL_PLANE_READY");
  child.stdout.write("INFO poller started\n");await new Promise(resolve=>setImmediate(resolve));expect(tunnel.status().ready).toBe(true);
  child.stdout.write("INFO dispatcher forwarded command to MCP server\n");await new Promise(resolve=>setImmediate(resolve));expect(tunnel.status().connected).toBe(true);
  await tunnel.stop();expect(tunnel.status().tunnelState).toBe("MCP_TUNNEL_STOPPED");await expect(access(path.join(tokenDirectory,"internal-token"))).rejects.toBeTruthy();await rm(root,{recursive:true,force:true});
 });
});
