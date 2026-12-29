import {afterAll,beforeAll,expect,test} from "vitest";
import {execFileSync} from "node:child_process";
import {randomUUID,X509Certificate} from "node:crypto";
import {once} from "node:events";
import {mkdtemp,readFile,rm} from "node:fs/promises";
import {request} from "node:https";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createCredentialConsumer} from "../clients/credential-consumer.mjs";
import {deliveryPath,pinOf} from "../clients/delivery-protocol.mjs";
import {createCredentialDelivery,loadDeliveryTransport} from "../server/credential-delivery.mjs";

const scope={consumer:"forja-fixture",credential:"wifi-lab",purpose:"wifi:validate"};
const owner="a".repeat(32);
let root;

beforeAll(async()=>{root=await mkdtemp(join(tmpdir(),"credential-delivery-"));});
afterAll(async()=>{await rm(root,{recursive:true,force:true});});

async function certificate(name, usages, subjectAltName){
 const certFile=join(root,name+".pem"),keyFile=join(root,name+"-key.pem");
 execFileSync("openssl",["req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1","-nodes","-days","1",
  "-subj","/CN="+name,"-addext","basicConstraints=critical,CA:FALSE","-addext","extendedKeyUsage="+usages,
  "-addext","subjectAltName="+subjectAltName,"-out",certFile,"-keyout",keyFile],{stdio:"ignore"});
 return {cert:await readFile(certFile),key:await readFile(keyFile)};
}
const pin=cert=>pinOf(new X509Certificate(cert).raw);

function post(origin,client,ca,payload){
 return new Promise((resolve,reject)=>{
  const req=request(new URL(deliveryPath,origin),{...client,ca,method:"POST",
   headers:{"Content-Type":"application/json"}},res=>{
    const chunks=[];
    res.on("data",chunk=>chunks.push(chunk));
    res.on("end",()=>resolve(JSON.parse(Buffer.concat(chunks))));
   });
  req.on("error",reject);
  req.end(JSON.stringify(payload));
 });
}

test("reuses owner grants, authenticates the destination, preserves receipts and never runs a dispatched request twice",async()=>{
 const central=await certificate("central","clientAuth","DNS:central.lab");
 const other=await certificate("other","clientAuth","DNS:other.lab");
 const consumer=await certificate("forja","serverAuth","IP:127.0.0.1");
 const targetPin=pin(consumer.cert);
 const synthetic=randomUUID();
 let uses=0,vaultAvailable=true;
 const receiver=await createCredentialConsumer({identity:{...consumer,ca:Buffer.concat([central.cert,other.cert])},
  consumer:scope.consumer,centralFingerprint:pin(central.cert),journal:join(root,"recipient.sqlite"),
  reader:{async read(name){expect(name).toBe(scope.credential);return {value:synthetic,version:3};}},
  purposes:[{...scope,use({value,version}){
   uses++;
   return value===synthetic&&version===3;
  }}]});
 receiver.listen(0,"127.0.0.1");
 await once(receiver,"listening");
 const origin=new URL("https://127.0.0.1:"+receiver.address().port);
 const options={journal:join(root,"central.sqlite"),targets:new Map([[scope.consumer,{origin,
  ca:consumer.cert,pin:targetPin,binding:targetPin}]]), identity:central,
  admin:()=>({async sharedCredentials({principal}){
   if(!vaultAvailable||principal!==owner)return {status:409};
   return {status:200,data:{writable:true,credentials:[{name:scope.credential,
    version:3,scope:[scope.purpose],provider:"wifi",label:"Wi-Fi lab",apps:[{app:scope.consumer,active:true}]}]}};
  }})};
 let service=await createCredentialDelivery(options);
 try{
  const grant={operation:"authorize",actor:"Codex",...scope};
  await expect(service.manage("b".repeat(32),grant,true)).rejects.toThrow();
  await service.manage(owner,grant,true);
  const op={operationId:randomUUID(),...scope};
  expect(await service.use("Dot",op)).toEqual({state:"denied"});
  const result=await service.use("Codex",op);
  expect(result).toEqual({id:expect.any(String),state:"confirmed"});
  expect(uses).toBe(1);
  service.close();
  service=await createCredentialDelivery(options);
  expect(await service.use("Codex",op)).toEqual(result);
  expect(service.status("Codex",op.operationId)).toEqual(result);
  expect(service.status("Dot",op.operationId)).toEqual({state:"unknown"});
  expect(await service.use("Codex",{...op,purpose:"wifi:write"})).toEqual({state:"conflict"});
  expect(uses).toBe(1);
  const command={id:result.id,deadline:Date.now()+5000,...scope};
  expect(await post(origin,other,consumer.cert,command)).toEqual({error:"denied"});
  expect(await post(origin,central,consumer.cert,command)).toEqual({state:"unconfirmed"});
  expect(uses).toBe(1);
  vaultAvailable=false;
  expect(await service.use("Codex",{...op,operationId:randomUUID()})).toEqual({state:"unavailable"});
  await service.manage(owner,{...grant,operation:"revoke"},false);
  vaultAvailable=true;
  expect(await service.use("Codex",{...op,operationId:randomUUID()})).toEqual({state:"denied"});
  expect((await readFile(options.journal)).includes(synthetic)).toBe(false);
 }finally{
  service.close();
  await new Promise(resolve=>receiver.close(resolve));
 }
});

test("rejects missing protected transport configuration",async()=>{
 await expect(loadDeliveryTransport(root)).rejects.toThrow();
});
