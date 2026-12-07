const props={
 name:{type:"string",maxLength:160},type:{type:"string",enum:["password","api_token","api_key","ssh_key","certificate","license","database","totp","other"]},
 credentialFormat:{type:"string",maxLength:100},provider:{type:"string",maxLength:120},service:{type:"string",maxLength:120},purpose:{type:"string",maxLength:300},account:{type:"string",maxLength:160},scope:{type:"string",maxLength:500},projectIds:{type:"array",maxItems:30,items:{type:"string",maxLength:64}},consumers:{type:"array",maxItems:30,items:{type:"string",maxLength:180}},environment:{type:"string",maxLength:100},configLocation:{type:"string",maxLength:200},expiresAt:{type:"string",description:"Data real AAAA-MM-DD ou vazio se desconhecida."},responsible:{type:"string",maxLength:100},rotationMethod:{type:"string",maxLength:300},revokeUrl:{type:"string",maxLength:500},notes:{type:"string",maxLength:1000},issuanceUrl:{type:"string",maxLength:500,description:"URL HTTPS oficial de emissão no fornecedor, quando conhecida e verificada. Opcional; quando ausente, a Central deriva a orientação dos demais metadados."},issuanceSteps:{type:"array",maxItems:10,items:{type:"string",maxLength:300},description:"Passos manuais de emissão no fornecedor, sem segredos. Opcional; quando ausente, a Central deriva os passos dos demais metadados."}
};
const idProp={type:"string",pattern:"^[a-fA-F0-9-]{36}$"};
export const metadataTools=[
 {name:"credential_prepare",description:"Prepara apenas metadados para revisão e cadastro manual pelo proprietário. Nunca envie valores secretos. Não emite, grava, revela nem distribui segredos. Não modifica registros existentes. Aceita orientação de emissão opcional (issuanceUrl, issuanceSteps), sem segredos, validada contra o endereço oficial do fornecedor.",inputSchema:{type:"object",properties:props,required:["name","type"],additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:false,idempotentHint:true,openWorldHint:false}},
 {name:"credential_request_status",description:"Consulta apenas o estado local de uma solicitação criada por este MCP, pelo identificador retornado. Não consulta valores nem referências do cofre.",inputSchema:{type:"object",properties:{id:{type:"string",pattern:"^[a-fA-F0-9-]{36}$"}},required:["id"],additionalProperties:false},annotations:{readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false}},
 {name:"credential_edit",description:"Edita metadados de solicitação MCP sem segredo, por ID. Não altera cofre nem permissões no provedor.",inputSchema:{type:"object",properties:{id:idProp,patch:{type:"object",properties:props,additionalProperties:false,minProperties:1}},required:["id","patch"],additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:false,idempotentHint:false,openWorldHint:false}},
 {name:"credential_delete",description:"Exclui solicitação MCP sem segredo, por ID. Mantém auditoria e não toca no cofre.",inputSchema:{type:"object",properties:{id:idProp},required:["id"],additionalProperties:false},annotations:{readOnlyHint:false,destructiveHint:true,idempotentHint:false,openWorldHint:false}}
];
const result=(id,value)=>({jsonrpc:"2.0",id,result:value});
const rpcError=(id,code,message)=>({jsonrpc:"2.0",id,error:{code,message}});
const content=(v,isError=false)=>({content:[{type:"text",text:JSON.stringify(v)}],isError});
export function createMetadataDispatch(domain,{beforeCall=()=>{}}={}){
 return async msg=>{
  if(msg.method==="initialize")return result(msg.id,{protocolVersion:"2025-11-25",capabilities:{tools:{listChanged:false}},serverInfo:{name:"central-credential-metadata",version:"0.1.0"}});
  if(msg.method==="notifications/initialized")return;
  if(msg.method==="ping")return result(msg.id,{});
  if(msg.method==="tools/list")return result(msg.id,{tools:metadataTools});
  if(msg.method!=="tools/call")return rpcError(msg.id,-32601,"Method not found");
  try{
   beforeCall();
   const a=msg.params?.arguments;
   if(!a||typeof a!=="object"||Array.isArray(a))return rpcError(msg.id,-32602,"Invalid arguments");
   let receipt;
   if(msg.params.name==="credential_prepare"){
    if(Object.keys(a).some(k=>!Object.hasOwn(props,k))||typeof a.name!=="string"||typeof a.type!=="string")return rpcError(msg.id,-32602,"Only credential metadata accepted");
    receipt=await domain.prepare(a);
   }else if(msg.params.name==="credential_request_status"){
    if(Object.keys(a).join(",")!=="id"||typeof a.id!=="string")return rpcError(msg.id,-32602,"Invalid request ID");
    receipt=await domain.status(a.id);
   }else if(msg.params.name==="credential_edit"){
    if(Object.keys(a).sort().join(",")!=="id,patch"||typeof a.id!=="string"||!a.patch||typeof a.patch!=="object"||Array.isArray(a.patch)||Object.keys(a.patch).some(k=>!Object.hasOwn(props,k)))return rpcError(msg.id,-32602,"Only credential metadata accepted");
    receipt=await domain.edit(a.id,a.patch);
   }else if(msg.params.name==="credential_delete"){
    if(Object.keys(a).join(",")!=="id"||typeof a.id!=="string")return rpcError(msg.id,-32602,"Invalid request ID");
    receipt=await domain.remove(a.id);
   }else return rpcError(msg.id,-32602,"Tool not allowed");
   return result(msg.id,content({id:receipt.id,state:receipt.state}));
  }catch(error){
   const allowed=["SECRET_LIKE_CONTENT","CREDENTIAL_REQUEST_CONFLICT","CREDENTIAL_REQUEST_NOT_FOUND","METADATA_WRITES_DISABLED","CREDENTIAL_CATALOG_LIMIT","INVALID_CREDENTIAL","INVALID_ISSUANCE_URL","CREDENTIAL_HAS_SECRET"];
   return result(msg.id,content({error:allowed.includes(error?.code)?error.code:"REQUEST_NOT_CONFIRMED"},true));
  }
 };
}
