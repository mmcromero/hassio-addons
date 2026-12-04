import {describe,it,expect} from "vitest";
import {operationFields,publicMetadata,requestKey} from "../src/credential-operations";
describe("credential operations",()=>{
 it("lists leases without requiring a lease ID",()=>{
  expect(operationFields("leases")).toEqual({contract:true,project:false,lease_id:false,operation_id:false});
 });
 it("filters secret fields and nested unknown properties",()=>{
  expect(publicMetadata({token:"secret",contracts:[{id:"sample",token_hash:"secret",scope:["monitor:read"]}]})).toEqual({contracts:[{id:"sample",scope:["monitor:read"]}]});
 });
 it("separates renewal attempts by contract and lease",()=>{
  expect(requestKey("renew","a","1")).not.toBe(requestKey("renew","b","1"));
  expect(requestKey("renew","a","1")).not.toBe(requestKey("renew","a","2"));
  expect(requestKey("issue","a","1")).toBe(requestKey("issue","a","2"));
 });
});
