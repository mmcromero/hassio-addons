import assert from 'node:assert/strict';
import {test} from 'node:test';
import {McpCatalog,type CatalogPort,type Receipt,catalogTools} from '../server/pilot/mcp-catalog.js';
import type {Principal} from '../server/pilot/mcp-oauth.js';
import type {Product} from '../server/products.js';
const a={userId:'alice',tenantId:'tenant-a'},b={userId:'bob',tenantId:'tenant-b'};
const input={name:'Suporte',retailCents:4990,machineSeconds:9600,humanSeconds:600,materials:[{id:1,quantity:85,unit:'g'}]};
type Preview={status:string;requestId:string;product:Product;reviewUrl:string};
function fixture(){
 let now=0,writes=0;const saved=new Map<string,Receipt>(),denied=new Set<string>(),products=new Map<string,Product[]>();
 const key=(p:Principal,id:string)=>p.tenantId+':'+p.userId+':'+id;
 const port:CatalogPort={
  async products(p){return (products.get(p.tenantId)??[]).map((x,i)=>({...x,id:i+1}));},
  async materials(p){return [{id:p.tenantId==='tenant-a'?1:2,revision:3,updatedAt:'2026-12-02',name:'PLA',mode:'quantity',purchaseQuantity:1,purchasePrice:130,purchaseUnit:'kg',customUnit:''}];},
  async categories(){return [{path:'Impressão 3D',reserved:0},{path:'Produtos de cliente',reserved:1}];},
  async receipt(p,id){return saved.get(key(p,id))??null;},
  async create(p,id,product){const k=key(p,id);const old=saved.get(k);if(old)return old;writes++;const list=products.get(p.tenantId)??[];list.push(product);products.set(p.tenantId,list);const r={id:list.length,updatedAt:'2026-12-02T00:00:00Z'};saved.set(k,r);return r;}
 };
 const eligible=(p:Principal)=>!denied.has(p.userId);
 const make=()=>new McpCatalog(port,eligible,'https://example.test/review/',()=>now);
 const catalog=make();
 const prepare=async(p=a,args:unknown=input)=>await catalog.call(p,'preparar_cadastro_produto',args) as Preview;
 return {catalog,prepare,make,port,denied,advance:(ms:number)=>{now+=ms;},writes:()=>writes};
}
test('prepare validates fields, units and private product without writing',async()=>{
 const f=fixture(),d=await f.prepare();assert.equal(f.writes(),0);assert.equal(d.status,'pending_confirmation');assert.equal(d.product.prices.retail,4990);assert.equal(d.product.manufacturing?.machineSeconds,9600);assert.equal(d.product.manufacturing?.humanSeconds,600);assert.equal(d.product.manufacturing?.materials?.[0].quantity,85);assert.equal(d.product.manufacturing?.materials?.[0].purchasePrice,130);assert.equal(d.product.weightGrams,null);assert.equal(d.product.publicAllowed,false);assert.equal(d.product.catalogVisible,false);assert.equal(d.product.manufacturing?.packaging,null);
});
test('rejects unknown fields, invalid money, invalid material and reserved category',async()=>{
 const f=fixture();for(const args of [{...input,tenantId:'tenant-b'},{...input,publicAllowed:true},{...input,retailCents:49.9},{...input,retailCents:-1},{...input,category:'Produtos de cliente'},{...input,category:'New'},{...input,materials:[{id:2,quantity:85,unit:'g'}]},{...input,materials:[{id:1,quantity:85,unit:'ml'}]},{...input,materials:[{id:1,quantity:85,unit:'g',purchasePrice:0}]}])await assert.rejects(f.prepare(a,args));assert.equal(f.writes(),0);
});
test('search and materials are account scoped',async()=>{
 const f=fixture();await f.catalog.confirm(a,(await f.prepare()).requestId);assert.deepEqual(await f.catalog.call(b,'buscar_produtos',{}),[]);assert.equal((await f.catalog.call(a,'buscar_produtos',{query:'Suporte'}) as unknown[]).length,1);assert.equal((await f.catalog.call(b,'listar_materiais',{}) as {id:number}[])[0].id,2);
});
test('review is immutable and another identity cannot confirm or see draft',async()=>{
 const f=fixture(),d=await f.prepare();d.product.name='Changed';const review=f.catalog.review(a,d.requestId);review.name='Changed again';assert.equal(f.catalog.review(a,d.requestId).name,'Suporte');assert.throws(()=>f.catalog.review(b,d.requestId));await assert.rejects(f.catalog.confirm(b,d.requestId));assert.equal(f.writes(),0);assert.deepEqual(await f.catalog.call(b,'consultar_recibo',{requestId:d.requestId}),{status:'not_found',requestId:d.requestId});
});
test('only browser confirmation saves; retry returns same receipt',async()=>{
 const f=fixture(),d=await f.prepare();await assert.rejects(f.catalog.call(a,'confirmar_cadastro_produto',{requestId:d.requestId}));assert.equal(f.writes(),0);const r=await f.catalog.confirm(a,d.requestId);assert.deepEqual(await f.catalog.confirm(a,d.requestId),r);assert.equal(f.writes(),1);assert.deepEqual(await f.make().call(a,'consultar_recibo',{requestId:d.requestId}),{status:'saved',requestId:d.requestId,...r});assert.deepEqual(await f.make().call(b,'consultar_recibo',{requestId:d.requestId}),{status:'not_found',requestId:d.requestId});
});
test('concurrent confirmation cannot duplicate write',async()=>{
 const f=fixture(),d=await f.prepare();const results=await Promise.allSettled([f.catalog.confirm(a,d.requestId),f.catalog.confirm(a,d.requestId)]);assert.ok(results.some(r=>r.status==='fulfilled'));assert.equal(f.writes(),1);
});
test('cancel, expiration, revocation and loss of eligibility deny new writes',async()=>{
 const f=fixture();const c=await f.prepare();f.catalog.cancel(a,c.requestId);await assert.rejects(f.catalog.confirm(a,c.requestId));const e=await f.prepare();f.advance(600001);await assert.rejects(f.catalog.confirm(a,e.requestId));const r=await f.prepare();f.catalog.revoke(a);await assert.rejects(f.catalog.confirm(a,r.requestId));const n=await f.prepare();f.denied.add(a.userId);await assert.rejects(f.catalog.confirm(a,n.requestId));await assert.rejects(f.catalog.call(a,'listar_categorias',{}));assert.equal(f.writes(),0);
});
test('drafts capped and no write tool exposed to the model',async()=>{
 const f=fixture();for(let i=0;i<5;i++)await f.prepare();await assert.rejects(f.prepare());assert.equal(catalogTools.length,5);assert.equal(catalogTools.some(t=>t.name.startsWith('confirmar')),false);assert.equal(f.writes(),0);
});
