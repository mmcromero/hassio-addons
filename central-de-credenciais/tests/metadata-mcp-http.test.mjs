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
 await new Promise(r=>server.listen(0,"127.0.0.1",r));
 const request=(method,route,body,headers={})=>new Promise((resolve,reject)=>{
  const data=body===undefined?"":JSON.stringify(body);
  const req=http.request({host:"127.0.0.1",port:server.address().port,method,path:route,headers:{host:"credentials.example.test",...(body===undefined?{}:{"content-type":"application/json","content-length":Buffer.byteLength(data)}),...headers}},res=>{let value="";res.on("data",b=>value+=b);res.on("end",()=>resolve({status:res.statusCode,headers:res.headers,body:value?JSON.parse(value):null}));});req.on("error",reject);req.end(data);
 });
 const verifier=nonce(),pair=oauth.makePair(),form=oauth.begin({client_id:client,redirect_uri:redirect,response_type:"code",resource:origin+"/mcp",scope:"credentials:prepare",code_challenge_method:"S256",code_challenge:createHash("sha256").update(verifier).digest("base64url"),state:"fixture"});
 const code=new URL(oauth.consent({action:"allow",form,pair})).searchParams.get("code");
 const grant=oauth.token({client_id:client,resource:origin+"/mcp",grant_type:"authorization_code",redirect_uri:redirect,code_verifier:verifier,code});
 return {oauth,grant,request,file,catalog};
}
describe("MCP HTTP + OAuth — escopo exclusivo de metadados",()=>{
 it("recusa anônimo, permite sessão autorizada e revoga sem acessar o cofre",async()=>{
  const {oauth,grant,request,file,catalog}=await fixture();
  const init={jsonrpc:"2.0",id:1,method:"initialize",params:{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"fixture",version:"1"}}};
  expect((await request("POST","/mcp",init)).status).toBe(401);
  const auth={authorization:"Bearer "+grant.access_token};
  const r=await request("POST","/mcp",init,auth);expect(r.status).toBe(200);expect(r.body.result.serverInfo.name).toBe("central-credential-metadata");
  const headers={...auth,"mcp-session-id":r.headers["mcp-session-id"],"mcp-protocol-version":"2025-11-25"};
  expect((await request("POST","/mcp",{jsonrpc:"2.0",method:"notifications/initialized"},headers)).status).toBe(202);
  const list=await request("POST","/mcp",{jsonrpc:"2.0",id:2,method:"tools/list"},headers);expect(list.body.result.tools.map(t=>t.name)).toEqual(["credential_prepare","credential_request_status"]);
  const prepare=await request("POST","/mcp",{jsonrpc:"2.0",id:3,method:"tools/call",params:{name:"credential_prepare",arguments:{name:"Fixture generic",type:"api_key",provider:"Fixture"}}},headers);expect(prepare.status).toBe(200);expect(JSON.parse(prepare.body.result.content[0].text).state).toBe("awaiting_owner");expect((await catalog.list()).total).toBe(1);
  expect((await request("POST","/mcp",{jsonrpc:"2.0",id:4,method:"tools/call",params:{name:"credential_store",arguments:{}}},headers)).status).toBe(400);
  expect((await request("POST","/api/v1/credentials/store",{},headers)).status).toBe(404);
  expect((await request("POST","/mcp",{jsonrpc:"2.0",id:5,method:"tools/list"},{...headers,origin:"https://wrong.example"})).status).toBe(403);
  const raw=await readFile(file,"utf8");expect(raw).not.toContain(grant.access_token);expect(raw).not.toContain(grant.refresh_token);
  oauth.revoke();expect((await request("POST","/mcp",init,auth)).status).toBe(401);
 });
});
