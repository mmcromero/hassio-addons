import {mkdir,lstat} from "node:fs/promises";
import path from "node:path";
import {spawn,execFile} from "node:child_process";
import {promisify} from "node:util";
const exec=promisify(execFile);
const NODE="central-credenciais-mcp";
const loginPattern=/^https:\/\/login\.tailscale\.com\/a\/[A-Za-z0-9_-]{6,128}$/;
export function qualifyTailnet(s){
 const state=["Running","NeedsLogin","NeedsMachineAuth","Stopped","Starting","NoState","InUseOtherUser"].includes(s?.BackendState)?s.BackendState:"Unknown";
 const dns=String(s?.Self?.DNSName||"").replace(/\.$/,"").toLowerCase();
 const correct=s?.Self?.HostName===NODE&&/^[a-z0-9-]+(?:\.[a-z0-9-]+)+\.ts\.net$/.test(dns);
 const caps=s?.Self?.CapMap??{},attrs=new Set([...Object.keys(caps),...(s?.Self?.Capabilities??[])]);
 const port=[...attrs].some(a=>{try{if(!a.startsWith("https://tailscale.com/cap/funnel-ports?"))return false;return new URL(a).searchParams.get("ports")?.split(",").some(r=>{if(!/^\d+(?:-\d+)?$/.test(r))return false;const [lo,hi=lo]=r.split("-").map(Number);return lo<=443&&hi>=443;});}catch{return false;}});
 return {state,dns:correct?dns:"",eligible:state==="Running"&&correct&&s?.CurrentTailnet?.MagicDNSEnabled===true&&attrs.has("https")&&attrs.has("funnel")&&port,loginURL:state==="NeedsLogin"&&loginPattern.test(s?.AuthURL||"")?s.AuthURL:""};
}
export function createMetadataTunnel({directory,mode,activate,deactivate,report=()=>{}}){
 let current={tunnelState:"disabled",loginURL:""},daemon,login,timer,closed=false,busy=false,nextLogin=0,nextFunnel=0,routed=false,normalized=false,activeOrigin="";
 const dir=path.join(directory,"metadata-tailnet"),socket=path.join(dir,"tailscaled.sock");
 const cli=async(args,timeout=12000)=>(await exec("tailscale",["--socket="+socket,...args],{encoding:"utf8",timeout,maxBuffer:262144})).stdout;
 const state=(key,loginURL="")=>{if(current.tunnelState!==key)report({stage:"metadata_tunnel",code:key});current={tunnelState:key,loginURL};};
 async function reset(){const cfg=JSON.parse(await cli(["funnel","status","--json"]));if(Object.values(cfg.AllowFunnel||{}).some(v=>v===true))await cli(["funnel","reset"]);routed=false;}
 async function disable(){activeOrigin="";await deactivate();if(routed||normalized)try{await reset();}catch{state("FUNNEL_RESET_UNCONFIRMED");}}
 function requestLogin(){
  login=spawn("tailscale",["--socket="+socket,"up","--hostname="+NODE,"--accept-routes=false","--accept-dns=false","--ssh=false","--netfilter-mode=off","--timeout=0s"],{stdio:"ignore"});
  const child=login;child.on("error",()=>{if(login===child)login=null;});child.on("exit",()=>{if(login===child)login=null;});
 }
 async function tick(){
  if(closed||busy)return;busy=true;
  try{
   let s;try{s=JSON.parse(await cli(["status","--json"]));}catch{state("TAILNET_STARTING");return;}
   const q=qualifyTailnet(s);
   if(q.state!=="Unknown"&&!normalized){await reset();normalized=true;}
   if(q.state!=="Running"){
    if(activeOrigin||routed)await disable();
    if(["NeedsLogin","Stopped","NoState"].includes(q.state)&&!login&&!q.loginURL&&Date.now()>=nextLogin){nextLogin=Date.now()+60000;requestLogin();}
    state(q.state==="NeedsLogin"?"TAILNET_LOGIN_REQUIRED":q.state==="NeedsMachineAuth"?"TAILNET_APPROVAL_REQUIRED":"TAILNET_"+q.state.toUpperCase(),q.loginURL);return;
   }
   if(mode==="prepare"){if(activeOrigin||routed)await disable();state("TAILNET_READY_PRIVATE");return;}
   if(!q.eligible){if(activeOrigin||routed)await disable();state("TAILNET_PREREQUISITES_MISSING");return;}
   const origin="https://"+q.dns;
   if(activeOrigin===origin&&routed){const cfg=JSON.parse(await cli(["funnel","status","--json"]));if(cfg.AllowFunnel?.[q.dns+":443"]===true){state("MCP_HTTPS_READY");return;}await disable();}
   if(activeOrigin||routed)await disable();
   if(Date.now()<nextFunnel)return;nextFunnel=Date.now()+60000;
   try{
    await activate(origin);activeOrigin=origin;
    await cli(["funnel","--bg","--https=443","8100"],30000);
    routed=true;
    const cfg=JSON.parse(await cli(["funnel","status","--json"]));
    if(cfg.AllowFunnel?.[q.dns+":443"]!==true)throw Error("FUNNEL_NOT_CONFIRMED");
    state("MCP_HTTPS_READY");
   }catch{await disable();state("FUNNEL_UNCONFIRMED");}
  }catch{if(activeOrigin||routed)await disable();state("TAILNET_CHECK_FAILED");}
  finally{busy=false;}
 }
 async function start(){
  if(!["prepare","funnel"].includes(mode))return;
  try{
   await mkdir(dir,{recursive:true,mode:0o700});const st=await lstat(dir);
   if(!st.isDirectory()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o077)!==0)throw Error("INVALID_TAILNET_DIRECTORY");
   daemon=spawn("tailscaled",["--tun=userspace-networking","--socket="+socket,"--state="+path.join(dir,"tailscaled.state"),"--statedir="+dir],{stdio:"ignore"});
   daemon.on("error",()=>{state("TAILNET_DAEMON_FAILED");void stop();});
   daemon.on("exit",()=>{if(!closed){state("TAILNET_DAEMON_EXIT");void stop();}});
   state("TAILNET_STARTING");timer=setInterval(()=>void tick(),5000);await tick();
  }catch{state("TAILNET_CONFIGURATION_INVALID");}
 }
 async function stop(){closed=true;if(timer)clearInterval(timer);await disable();login?.kill("SIGTERM");daemon?.kill("SIGTERM");}
 return {start,stop,status:()=>({...current})};
}
