import {spawn as nodeSpawn} from "node:child_process";
import {createInterface} from "node:readline";
import {chmod,lstat,mkdir,rm,writeFile} from "node:fs/promises";
import path from "node:path";
const tunnelIdPattern=/^tunnel_[A-Za-z0-9]+$/;
const tokenPattern=/^[A-Za-z0-9_-]{43}$/;
const configuredStates=new Set(["MCP_TUNNEL_STARTING","MCP_TUNNEL_CONTROL_PLANE_READY","MCP_TUNNEL_READY","MCP_TUNNEL_REQUEST_RECEIVED"]);
export function createMetadataStdioTunnel({mode="qualification",tunnelId="",keyFile="",keyState="missing",internalToken="",report=()=>{},spawnProcess=nodeSpawn,binary="/usr/local/bin/tunnel-client",tokenDirectory="/tmp/central-mcp"}={}){
 const tokenFile=path.join(tokenDirectory,"internal-token");let child=null,closing=false;
 let current={mode,tunnelId:"",tunnelState:"MCP_TUNNEL_DISABLED",configured:false,ready:false,connected:false,tools:["credential_prepare","credential_request_status"]};
 const state=name=>{current={mode,tunnelId:mode==="active"&&tunnelIdPattern.test(tunnelId)?tunnelId:"",tunnelState:name,configured:configuredStates.has(name),ready:name==="MCP_TUNNEL_READY"||name==="MCP_TUNNEL_REQUEST_RECEIVED",connected:name==="MCP_TUNNEL_REQUEST_RECEIVED",tools:["credential_prepare","credential_request_status"]};report({stage:"metadata_mcp",code:name});};
 async function writeInternalToken(){
  await mkdir(tokenDirectory,{recursive:true,mode:0o700});const dir=await lstat(tokenDirectory);
  if(!dir.isDirectory()||dir.isSymbolicLink()||dir.uid!==process.getuid()||(dir.mode&0o077)!==0)throw new Error("TOKEN_DIRECTORY_INVALID");
  try{const old=await lstat(tokenFile);if(!old.isFile()||old.isSymbolicLink()||old.uid!==process.getuid()||(old.mode&0o077)!==0)throw new Error("TOKEN_FILE_INVALID");await rm(tokenFile);}catch(error){if(error?.code!=="ENOENT")throw error;}
  await writeFile(tokenFile,internalToken,{flag:"wx",mode:0o600});await chmod(tokenFile,0o600);
 }
 async function cleanupToken(){try{const info=await lstat(tokenFile);if(info.isFile()&&!info.isSymbolicLink()&&info.uid===process.getuid()&&(info.mode&0o077)===0)await rm(tokenFile);}catch{}try{await rm(tokenDirectory,{recursive:false});}catch{}}
 async function validateKey(){
  if(keyState==="missing")return "MCP_TUNNEL_CREDENTIAL_MISSING";
  if(keyState!=="ready")return "MCP_TUNNEL_CREDENTIAL_INVALID";
  try{const info=await lstat(keyFile);if(!info.isFile()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)!==0||info.size<1||info.size>4096)return "MCP_TUNNEL_CREDENTIAL_INVALID";return "";}catch{return "MCP_TUNNEL_CREDENTIAL_MISSING";}
 }
 function inspect(stream){if(!stream)return;const lines=createInterface({input:stream,crlfDelay:Infinity});lines.on("line",line=>{if(line.includes("tunnel metadata fetched"))state("MCP_TUNNEL_CONTROL_PLANE_READY");else if(line.includes("poller started"))state("MCP_TUNNEL_READY");else if(line.includes("dispatcher forwarded command to MCP server"))state("MCP_TUNNEL_REQUEST_RECEIVED");});}
 async function start(){
  if(mode==="qualification"){state("MCP_STDIO_QUALIFICATION_READY");return;}
  if(mode!=="active"){state("MCP_TUNNEL_MODE_INVALID");return;}
  if(!tunnelIdPattern.test(tunnelId)){state("MCP_TUNNEL_ID_REQUIRED");return;}
  const keyError=await validateKey();if(keyError){state(keyError);return;}
  if(!tokenPattern.test(internalToken)){state("MCP_TUNNEL_INTERNAL_TOKEN_INVALID");return;}
  try{await writeInternalToken();}catch{state("MCP_TUNNEL_INTERNAL_TOKEN_INVALID");return;}
  const args=["run","--control-plane.api-key=file:"+keyFile,"--control-plane.tunnel-id="+tunnelId,"--mcp.command=/usr/local/bin/node /app/server/metadata-mcp-stdio.mjs","--health.listen-addr=127.0.0.1:0"];
  try{
   child=spawnProcess(binary,args,{cwd:"/app",env:{PATH:"/usr/local/bin:/usr/bin:/bin",HOME:"/data"},stdio:["ignore","pipe","pipe"]});
   const running=child;inspect(running.stdout);inspect(running.stderr);
   running.once("error",error=>{if(child===running)child=null;void cleanupToken();state(error?.code==="ENOENT"?"MCP_TUNNEL_BINARY_UNAVAILABLE":"MCP_TUNNEL_PROCESS_ERROR");});
   running.once("exit",()=>{if(child===running)child=null;void cleanupToken();if(!closing)state("MCP_TUNNEL_PROCESS_EXITED");});
   state("MCP_TUNNEL_STARTING");
  }catch{child=null;await cleanupToken();state("MCP_TUNNEL_PROCESS_ERROR");}
 }
 async function stop(){
  closing=true;const running=child;
  if(running)await new Promise(resolve=>{let done=false;const finish=()=>{if(done)return;done=true;clearTimeout(timer);resolve();};running.once("exit",finish);const timer=setTimeout(()=>{try{running.kill("SIGKILL");}catch{}finish();},5000);try{running.kill("SIGTERM");}catch{finish();}});
  if(child===running)child=null;await cleanupToken();state("MCP_TUNNEL_STOPPED");
 }
 return {start,stop,status:()=>({...current})};
}
