import {describe,it,expect} from "vitest";
import {createGitHubClient} from "../server/github.mjs";
import {applyRepositoryCatalogToPortfolioSnapshot} from "../src/repository-catalog-state.ts";
const evidence={summary:"Escopo comprovado",sourceUrl:"https://github.com/mmcromero/demo/issues/1",observedAt:"2026-12-26T00:00:00Z",responsible:"Marco",environment:"HA",version:"1"};
function lab({readback=true,writeToken="write"}={}){
 const repo={full_name:"mmcromero/demo",name:"demo",default_branch:"main",owner:{login:"mmcromero"},node_id:"id",html_url:"https://github.com/mmcromero/demo",archived:false};
 let manifest={schema_version:1,project:{id:"demo",name:"Demo",domain:"Produto",description:"Real",enabled:true,lifecycle:{product:{state:"operation",...evidence},delivery:{state:"maintenance",...evidence}}}},sha="before";let writes=[];
 const json=(value,status=200)=>new Response(JSON.stringify(value),{status});
 const marker=()=>({type:"file",content:Buffer.from(JSON.stringify(manifest)).toString("base64"),sha});
 const fetchImpl=async(url,opts={})=>{
  const p=new URL(url).pathname;
  if(p==="/user/repos")return json([repo]);
  if(p==="/repos/mmcromero/demo")return json(repo);
  if(p==="/repos/mmcromero/demo/contents/.portal-governanca.json"){
   if(opts.method==="PUT"){const body=JSON.parse(opts.body);writes.push(body);if(body.sha!==sha)return json({},409);if(readback){manifest=JSON.parse(Buffer.from(body.content,"base64"));sha="after"}return json({content:{sha:"after"},commit:{sha:"commit"}})}
   return json(marker());
  }
  throw Error("unexpected route: "+p);
 };
 return {client:createGitHubClient({token:"read",writeToken,fetchImpl,now:()=>new Date("2026-12-27T12:00:00Z"),logImpl:()=>{}}),writes,manifest:()=>manifest};
}
describe("fonte canônica nas rotas reais GitHub do Portal",()=>{
 it("propaga JSON por descoberta, catálogo e projeção de UI",async()=>{
  const {client}=lab(),d=await client.discoverProjects(),catalog=await client.getRepositoryCatalog();
  expect(d.projects[0].repositories[0].lifecycle.product.state).toBe("operation");
  expect(catalog.repositories[0].lifecycle.delivery.state).toBe("maintenance");
  const p=applyRepositoryCatalogToPortfolioSnapshot({projects:[],discovery:{warnings:[]}},catalog);
  expect(p.projects[0].repositories[0].lifecycle.product.state).toBe("operation");
 });
 it("grava somente marcador por CAS, relê e preserva estado ao mudar fase",async()=>{
  const l=lab(),before=l.manifest().project.lifecycle.product;
  const r=await l.client.writeProjectLifecycle("demo",{deliveryPhase:"testing",...evidence});
  expect(r.sha).toBe("commit");expect(l.writes).toHaveLength(1);expect(l.writes[0].sha).toBe("before");
  expect(l.manifest().project.lifecycle.delivery.state).toBe("testing");
  expect(l.manifest().project.lifecycle.product).toMatchObject(before);
 });
 it("não confirma escrita sem readback",async()=>{
  const l=lab({readback:false});await expect(l.client.writeProjectLifecycle("demo",{deliveryPhase:"testing",...evidence})).rejects.toMatchObject({code:"GITHUB_LIFECYCLE_READBACK"});expect(l.writes).toHaveLength(1);
 });
 it("sem credencial não grava",async()=>{
  const l=lab({writeToken:""});await expect(l.client.writeProjectLifecycle("demo",{deliveryPhase:"testing",...evidence})).rejects.toMatchObject({code:"GITHUB_WRITE_NOT_CONFIGURED"});expect(l.writes).toHaveLength(0);
 });
});
