import {EventEmitter} from "node:events";
import {describe,it,expect} from "vitest";
import {createTailscaleMonitorHttpClient} from "../server/forja-monitor-tailscale-http-client.mjs";

const origin="https://forja-01.taila6d74.ts.net:8443";
const connectAddress="100.91.192.102";
function fakeRequest({status=200,body={contract_version:"1.0",status:"available"},contentType="application/json"}={}){
 let captured=null;
 const requestImpl=(url,options,callback)=>{
  captured={url,options};
  const req=new EventEmitter();
  req.end=()=>{
   const raw=Buffer.from(JSON.stringify(body));
   const res=new EventEmitter();
   res.statusCode=status;
   res.headers={"content-type":contentType,"content-length":String(raw.length)};
   res.destroy=()=>{};
   callback(res);
   queueMicrotask(()=>{res.emit("data",raw);res.emit("end");});
  };
  return req;
 };
 return {requestImpl,get captured(){return captured;}};
}
describe("Forja monitor Tailscale transport",()=>{
 it("pins the Tailscale IP while retaining hostname SNI and strict TLS without Bearer",async()=>{
  const mock=fakeRequest();
  const transport=createTailscaleMonitorHttpClient({origin,connectAddress,requestImpl:mock.requestImpl});
  const response=await transport("/v1/health");
  expect(response.status).toBe(200);
  expect(response.body.contract_version).toBe("1.0");
  expect(mock.captured.url.hostname).toBe("forja-01.taila6d74.ts.net");
  expect(mock.captured.url.port).toBe("8443");
  expect(mock.captured.options.servername).toBe("forja-01.taila6d74.ts.net");
  expect(mock.captured.options.rejectUnauthorized).toBe(true);
  expect(mock.captured.options.agent).toBe(false);
  expect(mock.captured.options.headers).toEqual({Accept:"application/json"});
  expect(mock.captured.options.ca).toBeUndefined();
  expect(mock.captured.options.headers.Authorization).toBeUndefined();
  let resolved;
  mock.captured.options.lookup("forja-01.taila6d74.ts.net",{},(error,address,family)=>{resolved={error,address,family};});
  expect(resolved).toEqual({error:null,address:connectAddress,family:4});
 });
 it("rejects public DNS addresses, wrong origins and wrong ports",()=>{
  expect(()=>createTailscaleMonitorHttpClient({origin,connectAddress:"199.38.181.54"})).toThrow();
  expect(()=>createTailscaleMonitorHttpClient({origin:"https://forja-01.taila6d74.ts.net:443",connectAddress})).toThrow();
  expect(()=>createTailscaleMonitorHttpClient({origin:"https://example.com:8443",connectAddress})).toThrow();
 });
 it("rejects routes and query keys outside the read-only contract",async()=>{
  const mock=fakeRequest();
  const transport=createTailscaleMonitorHttpClient({origin,connectAddress,requestImpl:mock.requestImpl});
  await expect(transport("/v1/health",new URLSearchParams({cursor:"unexpected"}))).rejects.toThrow();
  await expect(transport("/v1/admin",new URLSearchParams())).rejects.toThrow();
 });
 it("rejects redirects and non-JSON responses",async()=>{
  const redirect=fakeRequest({status:302,body:{}});
  await expect(createTailscaleMonitorHttpClient({origin,connectAddress,requestImpl:redirect.requestImpl})("/v1/health")).rejects.toThrow("MONITOR_HTTPS_FAILED");
  const html=fakeRequest({contentType:"text/html"});
  await expect(createTailscaleMonitorHttpClient({origin,connectAddress,requestImpl:html.requestImpl})("/v1/health")).rejects.toThrow("MONITOR_HTTPS_FAILED");
 });
 it("enforces response byte limits before parsing",async()=>{
  const body={value:"x".repeat(40000)};
  const mock=fakeRequest({body});
  const transport=createTailscaleMonitorHttpClient({origin,connectAddress,maxBytes:32768,requestImpl:mock.requestImpl});
  await expect(transport("/v1/health")).rejects.toThrow("MONITOR_HTTPS_FAILED");
 });
});
