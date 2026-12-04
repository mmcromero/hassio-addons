import {describe,expect,it} from "vitest";
import {externalProfileReceipt,externalProfileRequest,ownerPrincipal} from "../server/external-profile-admin.mjs";
import {isAllowedPostPath} from "../server/ingress.mjs";

const owner="a".repeat(32);
const headers={"x-remote-user-id":[owner],origin:["https://ha.example"],host:["ha.example"]};
const request=(headersDistinct=headers,remoteAddress="172.30.32.2")=>({headersDistinct,socket:{remoteAddress}});

describe("administração de perfis externos",()=>{
 it("exige HTTPS, peer do Supervisor e uma identidade inequívoca",()=>{
  expect(ownerPrincipal(request(),true)).toBe(owner);
  expect(ownerPrincipal(request(),false)).toBeNull();
  expect(ownerPrincipal(request(headers,"127.0.0.1"),true)).toBeNull();
  expect(ownerPrincipal(request({...headers,origin:["http://ha.example"]}),true)).toBeNull();
  expect(ownerPrincipal(request({...headers,"x-remote-user-id":[owner,owner]}),true)).toBeNull();
  expect(isAllowedPostPath("/api/v1/credentials/external-profiles")).toBe(true);
 });
 it("permite leitura autenticada sem Origin, mas mantém validação quando o cabeçalho existe",()=>{
  const readHeaders={"x-remote-user-id":[owner],host:["ha.example"]};
  expect(ownerPrincipal(request(readHeaders),true,{allowMissingOrigin:true})).toBe(owner);
  expect(ownerPrincipal(request(readHeaders),true)).toBeNull();
  expect(ownerPrincipal(request({...readHeaders,origin:["https://ha.example"]}),true,{allowMissingOrigin:true})).toBe(owner);
  expect(ownerPrincipal(request({...readHeaders,origin:["https://evil.example"]}),true,{allowMissingOrigin:true})).toBeNull();
  expect(ownerPrincipal(request({...readHeaders,origin:["https://ha.example","https://ha.example"]}),true,{allowMissingOrigin:true})).toBeNull();
 });
 it("recusa identidade inserida no corpo e operações de consumo ou recuperação",()=>{
  const ctl={operation:"list",reauth:"synthetic-proof"};
  expect(externalProfileRequest(ctl,owner)).toEqual({...ctl,principal:owner});
  expect(externalProfileRequest({...ctl,principal:owner},owner)).toBeNull();
  expect(externalProfileRequest({...ctl,operation:"consume"},owner)).toBeNull();
  expect(externalProfileRequest({...ctl,operation:"prepare-external-administration"},owner)).toBeNull();
 });
 it("limita recibos e listagens a metadados explícitos",()=>{
  expect(externalProfileReceipt("store",{state:"stored",version:1,service:"x",credential:"y",consumer:"z",value:"synthetic"}))
   .toEqual({state:"stored",version:1});
  expect(externalProfileReceipt("list",{profiles:[{id:owner,state:"authorized",label:"Perfil",token:"synthetic"}]}))
   .toEqual({profiles:[{id:owner,state:"authorized",label:"Perfil"}]});
  expect(()=>externalProfileReceipt("store",{version:1,state:"stored"})).toThrow("EXTERNAL_PROFILE_RESPONSE");
  expect(()=>externalProfileReceipt("authorize",{id:owner,state:"suspended"})).toThrow("EXTERNAL_PROFILE_RESPONSE");
 });
});
