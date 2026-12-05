import {describe,it,expect,afterEach} from "vitest";
import {mkdtemp,rm,readFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {createHash,randomBytes} from "node:crypto";
import http from "node:http";
import {OwnerOAuth,createPublicGateway} from "../server/metadata-mcp.mjs";
import {createCredentialCatalog} from "../server/credential-catalog.mjs";
const roots=[],servers=[];
afterEach(async()=>{await Promise.all(servers.splice(0).map(s=>new Promise(r=>s.close(r))));await Promise.all(roots.splice(0).map(p=>rm(p,{recursive:true,force:true})));});
const origin="https://credentials.example.test",client="https://chatgpt.com/oauth/client.json",redirect="https://chatgpt.com/connector_platform_oauth_redirect";
const nonce=()=>randomBytes(32).toString("base64url");
async function fixture(){
 const root=await mkdtemp(path.join(tmpdir(),"metadata-oauth-"));roots.push(root);
 const file=path.join(root,"oauth.json"),oauth=new OwnerOAuth(origin,file);
 const catalog=createCredentialCatalog({filePath:path.join(root,"catalog.json")});
 const server=createPublicGateway(oauth,{prepare:a=>catalog.prepare(a),status:id=>catalog.requestStatus(id)},{checkClient:async()=>{}});servers.push(server);
 await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",resolve);});
 const request=(method,route,value,headers={})=>new Promise((resolve,reject)=>{
  const isForm=typeof value==="string",data=value===undefined?"":isForm?value:JSON.stringify(value);
  const requestHeaders={host:"credentials.example.test",...(value===undefined?{}:{"content-type":isForm?"application/x-www-form-urlencoded":"application/json","content-length":Buffer.byteLength(data)}),...headers};
  const req=http.request({host:"127.0.0.1",port:server.address().port,method,path:route,headers:requestHeaders},res=>{let text="";res.on("data",b=>text+=b);res.on("end",()=>{let body=text;try{body=text?JSON.parse(text):null}catch{}resolve({status:res.statusCode,headers:res.headers,body});});});req.on("error",reject);req.end(data);
 });
 return {root,file,oauth,request,catalog};
}
async function authorize({oauth,request},scope="credentials:prepare offline_access"){
 const verifier=nonce(),pair=oauth.makePair();
 const query=new URLSearchParams({client_id:client,redirect_uri:redirect,response_type:"code",resource:origin+"/mcp",scope,code_challenge_method:"S256",code_challenge:createHash("sha256").update(verifier).digest("base64url"),state:"fixture"});
 const page=await request("GET","/oauth/authorize?"+query.toString());
 expect(page.status).toBe(200);expect(page.body).toContain('name="pair"');
 const form=page.body.match(/name="form" value="([^"]+)"/)?.[1];expect(form).toBeTruthy();
 const consent=await request("POST","/oauth/authorize",new URLSearchParams({form,pair,action:"allow"}).toString(),{origin});
 expect(consent.status).toBe(303);
 const callback=new URL(consent.headers.location);
 expect(callback.origin+callback.pathname).toBe(redirect);expect(callback.searchParams.get("iss")).toBe(origin);
 const code=callback.searchParams.get("code");expect(code).toBeTruthy();
 const token=await request("POST","/oauth/token",new URLSearchParams({client_id:client,resource:origin+"/mcp",grant_type:"authorization_code",redirect_uri:redirect,code_verifier:verifier,code,scope}).toString());
 expect(token.status).toBe(200);return token.body;
}
const init={jsonrpc:"2.0",id:1,method:"initialize",params:{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"fixture",version:"1"}}};
const rpc=(id,method,params)=>({jsonrpc:"2.0",id,method,params});
const authHeaders=(token,sid)=>({authorization:"Bearer "+token.access_token,"mcp-session-id":sid,"mcp-protocol-version":"2025-11-25"});
describe("MCP HTTP + OAuth — ChatGPT tool-level authorization",()=>{
 it("allows anonymous discovery, emits the OpenAI OAuth trigger, then completes the same session",async()=>{
  const fixtureData=await fixture();const {oauth,request,catalog,file}=fixtureData;
  const metadata=await request("GET","/.well-known/oauth-authorization-server");expect(metadata.status).toBe(200);
  expect(metadata.body.client_id_metadata_document_supported).toBe(true);expect(metadata.body.authorization_response_iss_parameter_supported).toBe(true);
  expect(metadata.body.token_endpoint_auth_methods_supported).toContain("none");expect(metadata.body.code_challenge_methods_supported).toContain("S256");
  const resource=await request("GET","/.well-known/oauth-protected-resource/mcp");expect(resource.body.authorization_servers).toEqual([origin]);
  const initialized=await request("POST","/mcp",init);expect(initialized.status).toBe(200);
  const sid=initialized.headers["mcp-session-id"];expect(sid).toBeTruthy();
  expect((await request("POST","/mcp",rpc(undefined,"notifications/initialized"),{"mcp-session-id":sid})).status).toBe(202);
  const list=await request("POST","/mcp",rpc(2,"tools/list"),{"mcp-session-id":sid,"mcp-protocol-version":"2025-11-25"});
  expect(list.status).toBe(200);expect(list.body.result.tools.map(t=>t.name)).toEqual(["credential_prepare","credential_request_status"]);
  for(const tool of list.body.result.tools)expect(tool._meta.securitySchemes).toEqual([{type:"oauth2",scopes:["credentials:prepare"]}]);
  const unauth=await request("POST","/mcp",rpc(3,"tools/call",{name:"credential_prepare",arguments:{name:"Synthetic generic",type:"api_key",provider:"Fixture"}}),{"mcp-session-id":sid,"mcp-protocol-version":"2025-11-25"});
  expect(unauth.status).toBe(200);expect(unauth.body.result.isError).toBe(true);
  const challenge=unauth.body.result._meta["mcp/www_authenticate"][0];
  expect(challenge).toContain('error="invalid_token"');expect(challenge).toContain("error_description=");expect(challenge).toContain(origin+"/.well-known/oauth-protected-resource/mcp");
  expect((await catalog.list()).total).toBe(0);
  const grant=await authorize(fixtureData);
  const headers=authHeaders(grant,sid);
  const prepared=await request("POST","/mcp",rpc(4,"tools/call",{name:"credential_prepare",arguments:{name:"Synthetic generic",type:"api_key",provider:"Fixture",scope:"read"}}),headers);
  expect(prepared.status).toBe(200);const receipt=JSON.parse(prepared.body.result.content[0].text);expect(receipt.state).toBe("awaiting_owner");
  const status=await request("POST","/mcp",rpc(5,"tools/call",{name:"credential_request_status",arguments:{id:receipt.id}}),headers);
  expect(JSON.parse(status.body.result.content[0].text)).toEqual({id:receipt.id,state:"awaiting_owner"});
  expect((await catalog.list()).total).toBe(1);
  expect((await request("POST","/mcp",rpc(6,"tools/call",{name:"credential_store",arguments:{}}),headers)).status).toBe(400);
  expect((await request("POST","/mcp",rpc(7,"tools/list"),{...headers,origin:"https://wrong.example"})).status).toBe(403);
  expect((await request("POST","/api/v1/credentials/store",{},headers)).status).toBe(404);
  const raw=await readFile(file,"utf8");expect(raw).not.toContain(grant.access_token);expect(raw).not.toContain(grant.refresh_token);
  oauth.revoke();
  const revoked=await request("POST","/mcp",rpc(8,"tools/call",{name:"credential_request_status",arguments:{id:receipt.id}}),headers);
  expect(revoked.body.result.isError).toBe(true);expect(revoked.body.result._meta["mcp/www_authenticate"][0]).toContain('error="invalid_token"');
 });
 it("does not consume the pending OAuth request after a mistyped pairing code",async()=>{
  const d=await fixture();const pair=d.oauth.makePair(),verifier=nonce();
  const query=new URLSearchParams({client_id:client,redirect_uri:redirect,response_type:"code",resource:origin+"/mcp",scope:"credentials:prepare",code_challenge_method:"S256",code_challenge:createHash("sha256").update(verifier).digest("base64url"),state:"retry"});
  const page=await d.request("GET","/oauth/authorize?"+query.toString());const form=page.body.match(/name="form" value="([^"]+)"/)?.[1];expect(form).toBeTruthy();
  const wrong=await d.request("POST","/oauth/authorize",new URLSearchParams({form,pair:nonce(),action:"allow"}).toString(),{origin});expect(wrong.status).toBe(400);
  const correct=await d.request("POST","/oauth/authorize",new URLSearchParams({form,pair,action:"allow"}).toString(),{origin});expect(correct.status).toBe(303);
 });
 it("explains that the bare authorization URL must be opened by ChatGPT with OAuth parameters",async()=>{
  const d=await fixture();const page=await d.request("GET","/oauth/authorize");
  expect(page.status).toBe(400);expect(page.headers["content-type"]).toContain("text/html");
  expect(page.body).toContain("Esta página só pode ser aberta pelo fluxo de conexão iniciado pelo ChatGPT");
  expect(page.body).not.toContain('name="pair"');
 });
});
