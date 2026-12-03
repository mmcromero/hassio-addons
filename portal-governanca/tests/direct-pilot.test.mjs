import {describe,it,expect,vi} from "vitest";
import {validateDirectPilotGrants,restrictDirectPilotDomain,fixtureBoard} from "../server/direct-pilot.mjs";
const scope={actor:"homologacao-17",projectId:"poc-kanban-mcp-001",repository:"mmcromero/poc-kanban-mcp-001",repositoryId:"R_kgDOWD-y9Q",operations:["discover","move"]};
describe("permanent direct pilot guard",()=>{
 it("rejects static, foreign and unapproved grants",()=>{
  expect(validateDirectPilotGrants([],[])).toEqual([]);
  expect(validateDirectPilotGrants([],[scope])).toEqual([scope]);
  expect(()=>validateDirectPilotGrants([scope],[])).toThrow();
  expect(()=>validateDirectPilotGrants([],[{...scope,repositoryId:"R_other"}])).toThrow();
  expect(()=>validateDirectPilotGrants([],[{...scope,operations:["create_draft"]}])).toThrow();
 });
 it("requires stable board ID before dispatch",async()=>{
  const dispatch=vi.fn(async()=>({status:"confirmed"}));
  const guarded=restrictDirectPilotDomain({dispatch});
  await guarded.dispatch(scope,"move",{});
  expect(dispatch).toHaveBeenCalledWith({...scope,expectedBoardId:fixtureBoard},"move",{});
  await expect(guarded.dispatch(scope,"create_draft",{})).rejects.toThrow();
 });
});
