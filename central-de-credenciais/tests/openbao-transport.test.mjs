import {scryptSync} from "node:crypto";
import {execFileSync} from "node:child_process";
import {createServer} from "node:https";
import {chmod,mkdtemp,readFile,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {afterAll,beforeAll,expect,it} from "vitest";
import {configureCredentialAdmin} from "../server/credential-admin.mjs";
import {configureExternalProfileAdmin} from "../server/external-profile-admin.mjs";
import {configureOpenBaoConnection,ensureCentralClientIdentity} from "../server/openbao-identity.mjs";
import {readOwnerInventory} from "../server/inventory-read.mjs";

const host="45c28620-openbao";
const principal="a".repeat(32);
const lookup=(hostname,options,callback)=>options.all
 ? callback(null,[{address:"127.0.0.1",family:4}])
 : callback(null,"127.0.0.1",4);
let root,directory,server,client,reply,requests=0;

async function serverCertificate(name,{cn=host+"-server",san=host,role="serverAuth",expired=false}={}){
 const pem=path.join(root,name+".pem"),key=path.join(root,name+".key");
 execFileSync("openssl",["req","-x509","-newkey","rsa:2048","-nodes","-days","1",
  "-subj","/CN="+cn,"-addext","subjectAltName=DNS:"+san,"-addext","basicConstraints=critical,CA:FALSE",
  "-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage="+role,
  "-keyout",key,"-out",pem],{stdio:"ignore",timeout:20000});
 const certificatePath=expired?path.join(root,name+"-expired.pem"):pem;
 if(expired)execFileSync("openssl",["x509","-in",pem,"-signkey",key,"-days","0","-out",certificatePath],{stdio:"ignore",timeout:20000});
 return {certificate:await readFile(certificatePath,"utf8"),key:await readFile(key)};
}

beforeAll(async()=>{
 root=await mkdtemp(path.join(tmpdir(),"central-tls-test-"));
 directory=path.join(root,"identity-volume");
 const identity=await ensureCentralClientIdentity(directory,{allowedRoot:root});
 const {certificate,key}=await serverCertificate("server");
 await configureOpenBaoConnection(directory,certificate,{allowedRoot:root});
 client=await configureExternalProfileAdmin(directory,{lookup,timeoutMs:5000});
 server=createServer({key,cert:certificate,ca:identity.certificate,requestCert:true,rejectUnauthorized:true},async(req,res)=>{
  const data=[];
  for await(const chunk of req)data.push(chunk);
  requests++;
  expect(req.socket.authorized).toBe(true);
  expect(req.url).toBe("/v1/external-profiles");
  reply(res,JSON.parse(Buffer.concat(data).toString()));
 });
 await new Promise((resolve,reject)=>server.once("error",reject).listen(18447,"127.0.0.1",resolve));
},20000);

afterAll(async()=>{
 if(server?.listening)await new Promise(resolve=>server.close(resolve));
 if(root)await rm(root,{recursive:true,force:true});
});

it("recarrega o par protegido e lê um inventário legítimo maior que 16 KiB por mTLS",async()=>{
 const rows=Array.from({length:64},(_,index)=>({
  id:index.toString(16).padStart(32,"0"),credential:"a".repeat(80),label:"🔒".repeat(160),state:"stored"
 }));
 const wire=JSON.stringify({credentials:rows,write_enabled:true}).replace(/[\ud800-\udfff]/g,
  unit=>"\\u"+unit.charCodeAt(0).toString(16));
 expect(Buffer.byteLength(wire)).toBeGreaterThan(16384);
 reply=(res,body)=>{
  expect(body).toEqual({operation:"inventory_list",principal});
  res.end(wire);
 };
 const inventory=await readOwnerInventory(client,principal);
 expect(inventory.status).toMatchObject({state:"ready",write_enabled:true});
 expect(inventory.items).toHaveLength(64);
 const keyFile=path.join(directory,"identity","client-key.pem");
 await chmod(keyFile,0o644);
 try{await expect(configureExternalProfileAdmin(directory,{lookup})).rejects.toThrow("OPENBAO_IDENTITY_INCOMPLETE");}
 finally{await chmod(keyFile,0o600);}
});

it.each([
 ["HTTP não-200",res=>res.writeHead(409).end("{}"),"OPENBAO_REMOTE_REJECTED"],
 ["JSON inválido",res=>res.end("{"),"OPENBAO_INVENTORY_RESPONSE_INVALID"],
 ["JSON com esquema inválido",res=>res.end("{}"),"OPENBAO_INVENTORY_RESPONSE_INVALID"],
 ["timeout",()=>{},"OPENBAO_TIMEOUT"],
 ["conexão interrompida",res=>res.destroy(),"OPENBAO_CONNECTION"],
])("sanitiza %s",async(_,respond,code)=>{
 reply=respond;
 const result=await readOwnerInventory(client,principal);
 expect(result).toMatchObject({status:{state:"unavailable",code},items:[]});
},10000); // o caso "timeout" espera os 5 s do cliente; precisa de folga acima do limite padrão do Vitest

it("impõe limites de bytes no valor e no JSON antes de enviar",async()=>{
 const before=requests;
 for(const value of ["é".repeat(8192),String.fromCharCode(92).repeat(8192)]){
  const result=await client.ownerInventory({operation:"inventory_store",principal,profile:"b".repeat(32),value});
  expect(result.status).toBe(400);
 }
 expect(requests).toBe(before);
});

it.each([
 ["CN",{cn:host+"-server-other"}],
 ["SAN",{san:host+".invalid"}],
 ["finalidade",{role:"clientAuth"}],
 ["validade",{expired:true}],
])("rejeita servidor com %s incompatível",async(name,options)=>{
 const {certificate}=await serverCertificate(name,options);
 await expect(configureOpenBaoConnection(directory,certificate,{allowedRoot:root}))
  .rejects.toThrow("OPENBAO_SERVER_CERTIFICATE_INVALID");
});

it("rejeita certificate PEM inválido",async()=>{
 await expect(configureOpenBaoConnection(directory,"fixture inválida",{allowedRoot:root}))
  .rejects.toThrow("OPENBAO_SERVER_CERTIFICATE_INVALID");
});


it("mantém o verificador e o bloqueio do cliente legado",async()=>{
 const salt=Buffer.alloc(16,1);
 const config={
  PORTAL_CREDENTIAL_ADMIN_ENABLED:"true",
  PORTAL_CREDENTIAL_ADMIN_ORIGIN:"https://45c28620-openbao:18447",
  PORTAL_CREDENTIAL_ADMIN_CA:path.join(directory,"ca.pem"),
  PORTAL_CREDENTIAL_ADMIN_CERT:path.join(directory,"identity","client.pem"),
  PORTAL_CREDENTIAL_ADMIN_KEY:path.join(directory,"identity","client-key.pem"),
 };
 await expect(configureCredentialAdmin(config,{externalProfiles:true})).rejects.toThrow("CREDENTIAL_ADMIN_REAUTH_CONFIG");
 config.PORTAL_CREDENTIAL_ADMIN_REAUTH=salt.toString("hex")+":"+scryptSync("synthetic-reauth",salt,32).toString("hex");
 const legacy=await configureCredentialAdmin(config,{externalProfiles:true});
 await expect(legacy({operation:"list"})).resolves.toMatchObject({status:403,error:"ADMIN_REAUTH_REQUIRED"});
 await expect(legacy({operation:"list",reauth:"invalid-synthetic-reauth"})).resolves.toMatchObject({status:403,error:"ADMIN_REAUTH_REQUIRED"});
});

it("transporta ações de acesso explícitas usando o mesmo mTLS fixado, sem rotear operações de inventário",async()=>{
 const before=requests;
 reply=(res,body)=>{
  expect(body).toEqual({operation:"access_suspend",profile:"d".repeat(32),principal});
  res.end(JSON.stringify({id:"d".repeat(32),state:"suspended"}));
 };
 const rejected=await client.consumerAccess({operation:"inventory_list",principal});
 expect(rejected.status).toBe(400);
 expect(requests).toBe(before);
 const result=await client.consumerAccess({operation:"access_suspend",profile:"d".repeat(32),principal});
 expect(result).toEqual({status:200,data:{id:"d".repeat(32),state:"suspended"}});
});

it("repete só leituras quando outro aplicativo está com a trava do cofre",async()=>{
 const list={credentials:[],writable:true};
 let left=2;
 reply=res=>left-->0?res.writeHead(409).end("{}"):res.end(JSON.stringify(list));
 let before=requests;
 expect(await client.sharedCredentials({operation:"shared_list",principal})).toEqual({status:200,data:list});
 expect(requests-before).toBe(3);
 reply=res=>res.writeHead(409).end("{}");
 before=requests;
 expect((await client.sharedCredentials({operation:"shared_list",principal})).status).toBe(409);
 expect(requests-before).toBe(4);
 for(const write of [{operation:"shared_revoke",name:"x",app:"y",principal},{operation:"shared_rotate",name:"x",expected:1,value:"synthetic",principal}]){
  before=requests;
  expect((await client.sharedCredentials(write)).status).toBe(409);
  expect(requests-before).toBe(1);
 }
});
