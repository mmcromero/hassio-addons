import {createHash} from 'node:crypto';
import type {DatabaseSync} from 'node:sqlite';
import type {FastifyInstance} from 'fastify';
import {optimizedPng, type ProductPhotos} from './product-photos.js';

type Entry={sourceKey:string;name:string;sku:string;png:string;sha256:string};
type Request={format:'artesao-photo-batch-v1';entries:Entry[];confirm:boolean;receipt?:string};
type Stored={id:number;data:string;updatedAt:string};
type Product={name?:string;sku?:string;origin?:string;imageUrl?:string};
const BATCH_SIZE=50,MAX_BYTES=900000;
const norm=(s:string|undefined)=>(s??'').normalize('NFC').trim().replace(/\s+/g,' ').toLocaleLowerCase('pt-BR');
const digest=(s:string|Buffer)=>createHash('sha256').update(s).digest('hex');
const fields={sourceKey:{type:'string',minLength:1,maxLength:250},name:{type:'string',minLength:1,maxLength:300},sku:{type:'string',maxLength:100},png:{type:'string',minLength:44,maxLength:683000},sha256:{type:'string',pattern:'^[a-f0-9]{64}$'}};

export function registerProductPhotoBatch(app:FastifyInstance,db:DatabaseSync,photos:ProductPhotos){
 const lookup=db.prepare('SELECT p.id,p.data,p.updated_at AS updatedAt FROM products p JOIN product_sources s ON s.product_id=p.id WHERE s.source_key=? AND p.archived=0');
 const update=db.prepare('UPDATE products SET data=?,updated_at=? WHERE id=? AND archived=0 AND updated_at=?');
 app.post<{Body:Request}>('/api/records/products/photos',{
  bodyLimit:MAX_BYTES,
  schema:{body:{type:'object',additionalProperties:false,required:['format','entries','confirm'],properties:{
   format:{const:'artesao-photo-batch-v1'},confirm:{type:'boolean'},receipt:{type:'string',pattern:'^[a-f0-9]{64}$'},
   entries:{type:'array',minItems:1,maxItems:BATCH_SIZE,items:{type:'object',additionalProperties:false,required:Object.keys(fields),properties:fields}}
  }}}
 },(req,reply)=>{
  const {entries,confirm,receipt}=req.body;
  const keys=new Set<string>(),ids=new Set<number>();
  const plan:Array<{entry:Entry;row?:Stored;product?:Product;status:'ready'|'already_has_photo'|'not_found'|'different_product'}>=[];
  for(const entry of entries){
   if(keys.has(entry.sourceKey))return reply.code(400).send({message:'O lote tem um vínculo de produto repetido.'});
   keys.add(entry.sourceKey);
   const row=lookup.get(entry.sourceKey) as Stored|undefined;
   if(!row){plan.push({entry,status:'not_found'});continue;}
   if(ids.has(row.id))return reply.code(400).send({message:'O lote tenta atualizar o mesmo produto mais de uma vez.'});
   ids.add(row.id);
   const product=JSON.parse(row.data) as Product;
   if(product.origin!=='own'||norm(product.name)!==norm(entry.name)||norm(product.sku)!==norm(entry.sku)){
    plan.push({entry,row,product,status:'different_product'});continue;
   }
   if(product.imageUrl?.trim()){plan.push({entry,row,product,status:'already_has_photo'});continue;}
   try{
    if(digest(Buffer.from(entry.png,'base64'))!==entry.sha256)throw Error();
    optimizedPng(entry.png);
   }catch{return reply.code(400).send({message:'O lote contém foto inválida ou alterada. Nenhum produto foi atualizado.'});}
   plan.push({entry,row,product,status:'ready'});
  }
  const stamp=digest(JSON.stringify(plan.map(x=>[x.entry.sourceKey,x.entry.name,x.entry.sku,x.entry.sha256,x.row?.id,x.row?.updatedAt,x.status])));
  const rows=plan.map(x=>({name:x.entry.name,sku:x.entry.sku,status:x.status}));
  const ready=plan.filter(x=>x.status==='ready');
  if(!confirm)return {receipt:stamp,rows,ready:ready.length,applied:0};
  if(!receipt||receipt!==stamp)return reply.code(409).send({message:'O cadastro ou o lote mudou. Gere outra prévia antes de aplicar.'});
  if(!ready.length)return {receipt:stamp,rows,ready:0,applied:0};
  const images:Array<{row:Stored;product:Product;url:string}>=[];
  try{for(const item of ready){images.push({row:item.row!,product:item.product!,url:photos.put(item.entry.png).url});}}
  catch{return reply.code(503).send({message:'Falha ao guardar as fotos. Nenhum cadastro de produto foi alterado.'});}
  db.exec('BEGIN IMMEDIATE');
  try{
   for(const {row,product,url} of images){
    const now=new Date(Math.max(Date.now(),(Date.parse(row.updatedAt)||0)+1)).toISOString();
    const result=update.run(JSON.stringify({...product,imageUrl:url}),now,row.id,row.updatedAt);
    if(result.changes!==1)throw Error('conflict');
   }
   db.exec('COMMIT');
  }catch{
   db.exec('ROLLBACK');
   return reply.code(409).send({message:'O cadastro mudou. Nenhuma foto foi vinculada. Gere outra prévia.'});
  }
  return {receipt:stamp,rows,ready:ready.length,applied:images.length};
 });
}
