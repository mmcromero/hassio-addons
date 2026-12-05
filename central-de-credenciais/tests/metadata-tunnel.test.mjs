import {describe,it,expect} from "vitest";
import {qualifyTailnet} from "../server/metadata-tunnel.mjs";
const state={BackendState:"Running",Self:{HostName:"central-credenciais-mcp",DNSName:"central-credenciais-mcp.fixture.ts.net.",Capabilities:["https","funnel","https://tailscale.com/cap/funnel-ports?ports=443,8443"]},CurrentTailnet:{MagicDNSEnabled:true}};
describe("entrada dedicada MCP",()=>{
 it("exige identidade própria, MagicDNS, HTTPS e Funnel 443",()=>{expect(qualifyTailnet(state)).toMatchObject({eligible:true,dns:"central-credenciais-mcp.fixture.ts.net"});for(const s of [{...state,Self:{...state.Self,HostName:"kanban-chatgpt-mcp"}},{...state,CurrentTailnet:{MagicDNSEnabled:false}},{...state,Self:{...state.Self,Capabilities:["https","funnel"]}},{...state,BackendState:"NeedsLogin"}])expect(qualifyTailnet(s).eligible).toBe(false);});
 it("só aceita URL de login oficial na fase de autorização",()=>{expect(qualifyTailnet({BackendState:"NeedsLogin",AuthURL:"https://login.tailscale.com/a/fixture123"}).loginURL).toBe("https://login.tailscale.com/a/fixture123");expect(qualifyTailnet({BackendState:"NeedsLogin",AuthURL:"https://evil.example/a/fixture123"}).loginURL).toBe("");expect(qualifyTailnet({...state,AuthURL:"https://login.tailscale.com/a/fixture123"}).loginURL).toBe("");});
});
