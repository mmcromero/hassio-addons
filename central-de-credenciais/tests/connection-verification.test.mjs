import {describe,it,expect,vi} from "vitest";
import {verifyOwnerConnection} from "../server/connection-verification.mjs";
const principal="a".repeat(32);
const identity={expiresAt:"2030-01-01T00:00:00.000Z",certificate:"public",key:"never-return"};
const admin={ownerInventory:vi.fn()};
const call=async(overrides={},state="ready")=>verifyOwnerConnection("/fixture",principal,()=>{},{inspect:async()=>identity,configure:async()=>admin,read:async(a,p)=>{expect(a).toBe(admin);expect(p).toBe(principal);return {status:{state,write_enabled:state==="ready"},items:[]};},...overrides});
describe("verificação mTLS",()=>{
 it.each(["ready","blocked"])("confirma conexão somente após inventário autenticado: %s",async state=>{const result=await call({},state);expect(result.verification.state).toBe("verified");expect(result.verification.checkedAt).toBeTruthy();expect(result.verification.expiresAt).toBe(identity.expiresAt);expect(JSON.stringify(result.verification)).not.toMatch(/never-return|public/);});
 it("não confirma em caso de falha remota",async()=>expect((await call({},"unavailable")).verification.state).toBe("connection_failed"));
 it("distingue identidade ausente e inválida",async()=>{const configure=vi.fn();expect((await call({inspect:async()=>null,configure})).verification.state).toBe("identity_missing");expect((await call({inspect:async()=>{throw Error("invalid")},configure})).verification.state).toBe("identity_invalid");expect(configure).not.toHaveBeenCalled();});
 it("distingue confiança ausente e inválida",async()=>{const read=vi.fn();expect((await call({configure:async()=>null,read})).verification.state).toBe("configuration_missing");expect((await call({configure:async()=>{throw Error("invalid")},read})).verification.state).toBe("configuration_invalid");expect(read).not.toHaveBeenCalled();});
});
