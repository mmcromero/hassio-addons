import {randomUUID} from 'node:crypto';
import type {Principal} from './mcp-oauth.js';
import type {Product} from '../products.js';
import {compatibleUnits,definitionOf,materialUseCost,type MaterialUnit,type MaterialUse,type SavedMaterial} from '../material-model.js';

export type Receipt={id:number;updatedAt:string};
type Category={path:string;reserved:number};
export type CatalogPort={
 products(p:Principal):Promise<Array<{id:number;name:string;sku?:string}>>;
 materials(p:Principal):Promise<SavedMaterial[]>;
 categories(p:Principal):Promise<Category[]>;
 create(p:Principal,requestId:string,product:Product):Promise<Receipt>;
 receipt(p:Principal,requestId:string):Promise<Receipt|null>;
};
type Draft={owner:Principal;product:Product;expires:number;busy:boolean};
const same=(a:Principal,b:Principal)=>a.userId===b.userId&&a.tenantId===b.tenantId;
const record=(value:unknown):Record<string,unknown>=>{if(!value||typeof value!=='object'||Array.isArray(value))throw Error('Informe um objeto válido.');return value as Record<string,unknown>;};
function exact(value:Record<string,unknown>,keys:string[]){if(Object.keys(value).some(k=>!keys.includes(k)))throw Error('Campo não autorizado.');}
function str(v:unknown,max:number,required=false){if(v===undefined&&!required)return '';if(typeof v!=='string'||v.length>max||(required&&!v.trim()))throw Error('Texto inválido.');return v.trim();}
function num(v:unknown,max:number,integer=false,minimum=0):number|null{if(v===null||v===undefined)return null;if(typeof v!=='number'||!Number.isFinite(v)||v<minimum||v>max||(integer&&!Number.isSafeInteger(v)))throw Error('Valor numérico inválido.');return v;}
const idPattern=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const schema=(properties:Record<string,unknown>,required:string[]=[])=>({type:'object',additionalProperties:false,properties,required});
const text=(maxLength:number)=>({type:'string',maxLength});
const amount=(max:number,integer=false)=>({type:integer?'integer':'number',minimum:0,maximum:max});
const duration=amount(3600000000,true);
const units=['g','kg','ml','l','mm','cm','m','un','custom'];
const inputSchema=schema({name:text(200),sku:text(100),description:text(20000),category:text(200),retailCents:amount(10000000000,true),machineSeconds:duration,humanSeconds:duration,weightGrams:amount(1000000),materials:{type:'array',maxItems:20,items:schema({id:{type:'integer',minimum:1},quantity:amount(1000000000),unit:{enum:units}},['id','quantity','unit'])}},['name','retailCents']);
const readOnly={readOnlyHint:true,destructiveHint:false,openWorldHint:false};
export const catalogTools=[
 {name:'buscar_produtos',description:'Consulte produtos da conta autorizada por nome ou SKU.',inputSchema:schema({query:text(200)}),annotations:readOnly},
 {name:'listar_materiais',description:'Liste materiais existentes e seus IDs; não crie materiais.',inputSchema:schema({}),annotations:readOnly},
 {name:'listar_categorias',description:'Liste categorias existentes para produto próprio.',inputSchema:schema({}),annotations:readOnly},
 {name:'preparar_cadastro_produto',description:'Prepare cadastro privado, sem gravar. Informe preços em centavos, tempos em segundos, peso final separado do consumo. Use materiais existentes. Não invente valores. Abra o link de revisão para confirmação humana.',inputSchema,annotations:{readOnlyHint:false,destructiveHint:false,idempotentHint:false,openWorldHint:false}},
 {name:'consultar_recibo',description:'Consulte a gravação real após confirmação no navegador. Não confunda rascunho com produto salvo.',inputSchema:schema({requestId:text(36)},['requestId']),annotations:readOnly}
];

export class McpCatalog{
 private drafts=new Map<string,Draft>();
 constructor(private port:CatalogPort,private eligible:(p:Principal)=>boolean,private reviewBase:string,private now:()=>number=Date.now){}
 private check(p:Principal){if(!this.eligible(p))throw Error('Acesso não autorizado.');}
 private draft(p:Principal,id:string){this.check(p);const d=this.drafts.get(id);if(!d||!same(d.owner,p)||d.expires<=this.now())throw Error('Rascunho inexistente ou expirado.');return d;}
 async call(p:Principal,name:string,args:unknown){
  this.check(p);const a=record(args??{});
  switch(name){
   case 'buscar_produtos':{exact(a,['query']);const q=str(a.query,200).toLocaleLowerCase('pt-BR');return (await this.port.products(p)).filter(x=>[x.name,x.sku??''].some(v=>v.toLocaleLowerCase('pt-BR').includes(q))).slice(0,25).map(({id,name,sku})=>({id,name,sku:sku??''}));}
   case 'listar_materiais':exact(a,[]);return (await this.port.materials(p)).slice(0,100);
   case 'listar_categorias':exact(a,[]);return (await this.port.categories(p)).filter(c=>!c.reserved).slice(0,100);
   case 'preparar_cadastro_produto':return this.prepare(p,a);
   case 'consultar_recibo':{exact(a,['requestId']);const id=str(a.requestId,36,true);if(!idPattern.test(id))throw Error('Recibo inválido.');const receipt=await this.port.receipt(p,id);if(receipt)return {status:'saved',requestId:id,...receipt};const d=this.drafts.get(id);return {status:d&&same(d.owner,p)&&d.expires>this.now()?'pending':'not_found',requestId:id};}
   default:throw Error('Ferramenta não autorizada.');
  }
 }
 private async prepare(p:Principal,a:Record<string,unknown>){
  exact(a,['name','sku','description','category','retailCents','machineSeconds','humanSeconds','weightGrams','materials']);
  const name=str(a.name,200,true),sku=str(a.sku,100),description=str(a.description,20000),category=str(a.category,200);
  const retail=num(a.retailCents,10000000000,true);if(retail===null)throw Error('Informe o preço de varejo em centavos.');
  const machineSeconds=num(a.machineSeconds,3600000000,true),humanSeconds=num(a.humanSeconds,3600000000,true),weightGrams=num(a.weightGrams,1000000,false,Number.MIN_VALUE);
  if(category&&!(await this.port.categories(p)).some(c=>!c.reserved&&c.path===category))throw Error('Escolha uma categoria existente ou deixe em branco.');
  if(a.materials!==undefined&&!Array.isArray(a.materials))throw Error('Materiais inválidos.');
  const inputs=(a.materials??[]) as unknown[];if(inputs.length>20)throw Error('Muitos materiais.');
  const references=inputs.length?await this.port.materials(p):[];
  const materials:MaterialUse[]=inputs.map(raw=>{
   const m=record(raw);exact(m,['id','quantity','unit']);const id=num(m.id,Number.MAX_SAFE_INTEGER,true,1),quantity=num(m.quantity,1000000000,false,Number.MIN_VALUE),unit=str(m.unit,10,true) as MaterialUnit;
   const saved=references.find(x=>x.id===id);if(!saved||saved.mode!=='quantity'||quantity===null||!units.includes(unit)||!compatibleUnits(saved.purchaseUnit,unit))throw Error('Escolha material e unidade de consumo válidos.');
   const used={...definitionOf(saved),materialId:saved.id,materialRevision:saved.revision,quantity,unit};
   if(materialUseCost(used).issue)throw Error('Material sem referência de custo válida.');return used;
  });
  const product:Product={name,sku,description,category,origin:'own',publicAllowed:false,catalogVisible:false,prices:{wholesale:null,factory:null,retail},weightGrams,lengthCm:null,widthCm:null,heightCm:null,colors:[],sourceKeys:[],family:''};
  if(machineSeconds!==null||humanSeconds!==null||materials.length)product.manufacturing={machineSeconds,humanSeconds,materialGrams:null,extras:null,packaging:null,label:null,materials};
  this.check(p);
  for(const [id,d] of this.drafts)if(d.expires<=this.now()&&!d.busy)this.drafts.delete(id);
  if(this.drafts.size>=128||[...this.drafts.values()].filter(d=>same(d.owner,p)).length>=5)throw Error('Limite de rascunhos. Cancele ou confirme os anteriores.');
  const requestId=randomUUID();this.drafts.set(requestId,{owner:{...p},product,expires:this.now()+600000,busy:false});
  return {status:'pending_confirmation',requestId,reviewUrl:this.reviewBase+requestId,product:structuredClone(product),expiresIn:600};
 }
 review(p:Principal,id:string){return structuredClone(this.draft(p,id).product);}
 cancel(p:Principal,id:string){const d=this.draft(p,id);if(d.busy)throw Error('Gravação em andamento. Consulte o recibo.');this.drafts.delete(id);}
 revoke(p:Principal){for(const [id,d] of this.drafts)if(same(d.owner,p)&&!d.busy)this.drafts.delete(id);}
 async confirm(p:Principal,id:string):Promise<Receipt>{
  this.check(p);if(!idPattern.test(id))throw Error('Recibo inválido.');
  const previous=await this.port.receipt(p,id);if(previous)return previous;
  const d=this.draft(p,id);if(d.busy)throw Error('Gravação em andamento. Consulte o recibo.');
  d.busy=true;
  try{this.check(p);const result=await this.port.create(p,id,structuredClone(d.product));this.drafts.delete(id);return result;}
  finally{d.busy=false;}
 }
}
