import {describe,expect,it} from "vitest";
import {lookupTool,publicTool,resolveToolTarget,validateResolvedTool,validateIngressBase} from "../server/tool-registry.mjs";
import {parsePortalHash,buildPortalHash} from "../src/project-navigation";
import {isTarget,matchesHealth,validIngressBase} from "../src/tools-view";
describe("PORTAL-TOOLS-001",()=>{
 const tool=lookupTool("central-de-midias");
 const base="/api/hassio_ingress/test_token/";
 const raw={data:{slug:tool.slug,ingress:true,state:"started",version:"0.1.37-rc.1",ingress_url:base,options:{password:"NEVER_RETURN"}}};
 it("only resolves a registered running Ingress destination",()=>{
  expect(lookupTool("other")).toBeNull();
  expect(resolveToolTarget(tool,raw)).toEqual({id:tool.id,ingressBase:base,version:"0.1.37-rc.1"});
  for(const patch of [{slug:"other"},{ingress:false},{state:"stopped"},{ingress_url:"https://evil.test/"},{ingress_url:base+"../"},{ingress_url:base+"?key=bad"},{ingress_url:base+"/"}])
   expect(resolveToolTarget(tool,{data:{...raw.data,...patch}})).toBeNull();
  expect(publicTool(tool)).not.toHaveProperty("ingressBase");
  expect(JSON.stringify(resolveToolTarget(tool,raw))).not.toContain("NEVER_RETURN");
 });
 it("checks bridge identity and browser target",()=>{
  const t=validateResolvedTool(tool,resolveToolTarget(tool,raw));
  expect(isTarget(t,publicTool(tool))).toBe(true);
  expect(isTarget({...t,id:"other"},publicTool(tool))).toBe(false);
  expect(isTarget({...t,independentPath:"/other"},publicTool(tool))).toBe(false);
  for(const url of ["//evil.test","/api/hassio_ingress/../","/api/hassio_ingress/a//","/api/hassio_ingress/a%2fb/","/api/hassio_ingress/a/?x=1","/api/hassio_ingress/a/#x"]){
   expect(validateIngressBase(url)).toBeNull();expect(validIngressBase(url)).toBe(false);
  }
 });
 it("requires matching authenticated contract",()=>{
  const health={service:tool.id,contract:"1.0",mode:"embedded",ready:true};
  expect(matchesHealth(health,tool.id)).toBe(true);
  for(const patch of [{service:"other"},{contract:"2.0"},{mode:"standalone"},{ready:false}])
   expect(matchesHealth({...health,...patch},tool.id)).toBe(false);
 });
 it("keeps tool routing separate from project context",()=>{
  expect(parsePortalHash("#tools/central-de-midias")).toEqual({view:"tools",projectId:null,section:"overview",toolId:"central-de-midias"});
  expect(buildPortalHash({view:"tools",projectId:"avisaqui",section:"overview",toolId:"central-de-midias"})).toBe("#tools/central-de-midias");
  expect(parsePortalHash("#tools/../../evil").toolId).toBeNull();
 });
});
