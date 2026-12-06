import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {test} from 'node:test';
import Fastify from 'fastify';
import {PNG} from 'pngjs';
import {registerProductPhotos} from '../server/product-photos.js';

const png=PNG.sync.write(new PNG({width:16,height:16}));
const sha256=createHash('sha256').update(png).digest('hex');
const original={name:'Peça sintética',sku:'ST-01',origin:'own',prices:{retail:12,wholesale:8},catalogVisible:false,manufacturing:{unchanged:true}};
const primary={sourceKey:'test:synthetic:001',name:original.name,sku:original.sku,png:png.toString('base64'),sha256};
async function fixture(run:(args:any)=>Promise<void>){
 const d=await mkdtemp(join(tmpdir(),'artesao-photo-test-')),db=new DatabaseSync(':memory:'),app=Fastify(),at='2026-01-01T00:00:00.000Z';
 db.exec('CREATE TABLE products(id INTEGER PRIMARY KEY,data TEXT,updated_at TEXT,archived INTEGER DEFAULT 0); CREATE TABLE product_sources(source_key TEXT PRIMARY KEY,product_id INTEGER);');
 const insert=(id:number,key:string,record=original,arch=0)=>{db.prepare('INSERT INTO products VALUES(?,?,?,?)').run(id,JSON.stringify(record),at,arch);db.prepare('INSERT INTO product_sources VALUES(?,?)').run(key,id);};
 insert(1,primary.sourceKey);
 registerProductPhotos(app,db,d);
 const inject=(entries:any[],confirm=false,receipt?:string)=>app.inject({method:'POST',url:'/api/records/products/photos',payload:{format:'artesao-photo-batch-v1',entries,confirm,...(receipt?{receipt}:{})}});
 const row=(id=1)=>JSON.parse(String(db.prepare('SELECT data FROM products WHERE id=?').get(id)?.data));
 try{await run({app,db,row,inject,insert,at});}finally{await app.close();db.close();await rm(d,{recursive:true,force:true});}
}
test('preview is read-only; applies only photo with a verified preview and owned reference',()=>fixture(async({inject,row,app})=>{
 const p=(await inject([primary])).json();assert.equal(p.ready,1);assert.deepEqual(row(),original);
 const r=await inject([primary],true,p.receipt);assert.equal(r.statusCode,200);assert.equal(r.json().applied,1);
 const {imageUrl,...rest}=row();assert.deepEqual(rest,original);
 assert.match(imageUrl,/^api\/product-photos\//);
 assert.equal((await app.inject({method:'GET',url:'/'+imageUrl})).statusCode,200);
 const retry=(await inject([primary])).json();assert.equal(retry.rows[0].status,'already_has_photo');assert.equal(retry.ready,0);
}));
test('keeps existing photo, ignores wrong, missing and archived product',()=>fixture(async({inject,insert,row})=>{
 insert(2,'test:photo:present',{...original,imageUrl:'https://example.test/photo.png'});
 insert(3,'test:photo:archived',original,1);
 const alt=(sourceKey:string)=>({...primary,sourceKey});
 const p=(await inject([{...primary,name:'Outro'},alt('test:photo:present'),alt('test:photo:absent'),alt('test:photo:archived')])).json();
 assert.deepEqual(p.rows.map((x:any)=>x.status),['different_product','already_has_photo','not_found','not_found']);assert.equal(p.ready,0);
 assert.equal(row(2).imageUrl,'https://example.test/photo.png');
}));
test('rejects changed product revision and cross-image recap',()=>fixture(async({inject,db,row})=>{
 const p=(await inject([primary])).json();
 assert.equal((await inject([primary],true)).statusCode,409);
 db.exec("UPDATE products SET updated_at='2026-01-02T00:00:00.000Z'");
 assert.equal((await inject([primary],true,p.receipt)).statusCode,409);
 assert.deepEqual(row(),original);
}));
test('rejects invalid photo digest and duplicate keys without changes',()=>fixture(async({inject,row})=>{
 assert.equal((await inject([{...primary,sha256:'0'.repeat(64)}])).statusCode,400);
 assert.equal((await inject([primary,primary])).statusCode,400);
 assert.deepEqual(row(),original);
}));
