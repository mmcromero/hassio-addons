import assert from "node:assert/strict";
import {tailnetQualification} from "./launcher.mjs";

const login="https://login.tailscale.com/a/syntheticFixture";
assert.deepEqual(tailnetQualification({BackendState:"NeedsLogin",AuthURL:login}),
 {state:"NeedsLogin",dns:"",eligible:false,authURL:login});
assert.equal(tailnetQualification({BackendState:"NeedsLogin",AuthURL:"https://example.invalid/a/fake"}).authURL,"");
assert.equal(tailnetQualification({BackendState:"NeedsMachineAuth"}).eligible,false);

const fixture={
 BackendState:"Running",
 CurrentTailnet:{MagicDNSEnabled:true},
 Self:{HostName:"kanban-chatgpt-mcp",DNSName:"kanban-chatgpt-mcp.fixture.ts.net.",
       CapMap:{https:[],funnel:[],"https://tailscale.com/cap/funnel-ports?ports=443%2C8443-8445":[]}},
};
assert.equal(tailnetQualification(fixture).eligible,true);
assert.equal(tailnetQualification(fixture).dns,"kanban-chatgpt-mcp.fixture.ts.net");
assert.equal(tailnetQualification({...fixture,CurrentTailnet:{MagicDNSEnabled:false}}).eligible,false);
assert.equal(tailnetQualification({...fixture,Self:{...fixture.Self,HostName:"another-node"}}).eligible,false);
assert.equal(tailnetQualification({...fixture,Self:{...fixture.Self,CapMap:{https:[],funnel:[]}}}).eligible,false);
assert.equal(tailnetQualification({...fixture,Self:{...fixture.Self,
 CapMap:{https:[],funnel:[],"https://tailscale.com/cap/funnel-ports?ports=8443":[]}}}).eligible,false);
console.log("KANBAN_TAILNET_STATUS_QUALIFICATION=PASS");
