import {describe,it,expect,vi} from "vitest";
import {createHash} from "node:crypto";
import {createDirectConsumer} from "../server/direct-consumer.mjs";
const bearer="a".repeat(64),token_hash=createHash("sha256").update(bearer,"ascii").digest("hex");
const base={lease_id:"b".repeat(32),token_hash,expires_at:100000};
describe("direct consumer",()=>{
 it("binds the actual bearer and never returns it",async()=>{
  const probe=vi.fn(async()=>true),run=createDirectConsumer({probe,now:()=>1000});
  const result=await run({...base,operation:"deliver",bearer});
  expect(()=>run.current()).toThrow();
  expect(result.state).toBe("direct_consumer_verified");expect(JSON.stringify(result)).not.toContain(bearer);
  await expect(run({...base,operation:"inspect"})).resolves.toEqual(result);
  await expect(run({...base,operation:"used"})).resolves.toEqual({observation:"used"});
  expect(probe).toHaveBeenCalledWith(bearer,"used");
  expect(run.current()).toEqual({lease_id:base.lease_id,expires_at:base.expires_at});
  await expect(run({...base,operation:"deliver",bearer:"c".repeat(64)})).rejects.toThrow();
  await expect(run({...base,operation:"remove",token_hash:"c".repeat(64)})).rejects.toThrow();
  await expect(run({...base,operation:"remove"})).resolves.toEqual({state:"consumer_absent"});
  await expect(run({...base,operation:"inspect"})).rejects.toThrow();
  expect(()=>run.current()).toThrow();
 });
 it("fails closed on missing proof and expiry",async()=>{
  let now=1000;const run=createDirectConsumer({probe:async()=>false,now:()=>now});
  await run({...base,operation:"deliver",bearer});
  await expect(run({...base,operation:"used"})).rejects.toThrow();
  now=base.expires_at;
  await expect(run({...base,operation:"deliver",bearer})).rejects.toThrow();
  await expect(run({...base,operation:"used"})).rejects.toThrow();
 });
 it("keeps the prior consumer available during staged switch, restart and return",async()=>{
  const probe=async(token,mode)=>mode==="used"&&token===bearer;
  const prior=createDirectConsumer({probe,now:()=>1000});
  let candidate=createDirectConsumer({probe,now:()=>1000});
  const activate=async run=>{
   await run({...base,operation:"deliver",bearer});
   await run({...base,operation:"used"});
  };
  await activate(prior);
  expect(()=>candidate.current()).toThrow();
  await activate(candidate);
  expect(candidate.current()).toEqual(prior.current());
  candidate=createDirectConsumer({probe,now:()=>1000});
  expect(()=>candidate.current()).toThrow();
  expect(prior.current()).toEqual({lease_id:base.lease_id,expires_at:base.expires_at});
  await activate(candidate);
  expect(candidate.current()).toEqual(prior.current());
 });
});
