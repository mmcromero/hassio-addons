import {exact, matches, operationId, purposeId, slug} from "../clients/delivery-protocol.mjs";
import {accessSchema} from "./access-requests.mjs";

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
const inventoryTools=[
 {name:"credential_list",description:"Lista metadados registrados da Central, paginados, sem segredos ou referências ao cofre. Estado de armazenamento registrado não é prova de saúde atual do cofre.",inputSchema:{type:"object",properties:{limit:{type:"integer",minimum:1,maximum:50},offset:{type:"integer",minimum:0,maximum:10000},query:{type:"string",maxLength:120}},additionalProperties:false},annotations:{readOnlyHint:true,destructiveHint:false}},
 {name:"credential_capabilities",description:"Informa o gate de escrita de metadados e limites de gestão desta origem, sem consultar segredos.",inputSchema:{type:"object",properties:{},additionalProperties:false},annotations:{readOnlyHint:true,destructiveHint:false}}
];
const statuses=new Set(["active","rotating","compromised","revoked","unknown"]);
const storageStates=new Set(["not_stored","stored","unconfirmed","pending"]);
const clean=(v,n)=>typeof v==="string"&&v.length<=n&&!/[\x00-\x1f\x7f]/.test(v)?v:"";
function publicInventory(value,args,metadataWritesEnabled){
 if(!value||!Array.isArray(value.items)||value.integrity!=="valid"||value.items.length>10000)throw Error("INVALID_CATALOG");
 const rows=value.items.map(item=>{
  const id=clean(item.id,36);if(!/^[a-fA-F0-9-]{36}$/.test(id))throw Error("INVALID_CATALOG");
  return {id,name:clean(item.name,160),type:clean(item.type,24),provider:clean(item.provider,120),service:clean(item.service,120),
   environment:clean(item.environment,100),expiresAt:/^\d{4}-\d{2}-\d{2}$/.test(item.expiresAt||"")?item.expiresAt:"",
   status:statuses.has(item.status)?item.status:"unknown",storageState:storageStates.has(item.vaultState)?item.vaultState:"unconfirmed"};
 }).filter(item=>!args.query||[item.name,item.provider,item.service,item.environment,item.type].join(" ").toLowerCase().includes(args.query.toLowerCase()));
 const items=rows.slice(args.offset,args.offset+args.limit);
 return {source:"registered_metadata",metadataWritesEnabled,items,total:rows.length,offset:args.offset,nextOffset:args.offset+items.length<rows.length?args.offset+items.length:null};
}
function capabilityResult(value){
 return {metadataWritesEnabled:value?.metadataWritesEnabled===true,management:"empty_requests_only",secretValuesAvailable:false,storageProof:"registered_metadata_only"};
}
const result=(id,value)=>({jsonrpc:"2.0",id,result:value});
const rpcError=(id,code,message)=>({jsonrpc:"2.0",id,error:{code,message}});
const content=(v,isError=false)=>({content:[{type:"text",text:JSON.stringify(v)}],isError});
const pattern=regex=>({type:"string",pattern:regex.source});
const useProperties={operationId:pattern(operationId),consumer:pattern(slug),credential:pattern(slug),purpose:pattern(purposeId)};
const useTools=[
 {name:"credential_use",description:"Solicita que o consumidor autorizado execute a finalidade cadastrada. Retorna apenas estado e recibo. Reutilize o mesmo operationId UUID v4 para consultar o resultado de uma tentativa.",
  inputSchema:{type:"object",properties:useProperties,required:Object.keys(useProperties),additionalProperties:false},
  annotations:{readOnlyHint:false,idempotentHint:true,openWorldHint:true}},
 {name:"credential_use_status",description:"Consulta o estado do pedido desta identidade pelo operationId original.",
  inputSchema:{type:"object",properties:{operationId:useProperties.operationId},required:["operationId"],additionalProperties:false},
  annotations:{readOnlyHint:true}}
];
// Mesmo nome de ferramenta: o MCP Universal já a conhece e usa este esquema.
const prepareWithAccess={...metadataTools[0],
 description:metadataTools[0].description+" Informe name e type para uma credencial nova; inclua access para o proprietário liberar tudo no mesmo clique em que digita o valor, ou envie só access para credencial existente. Avise o proprietário do pedido e acompanhe por credential_request_status.",
 inputSchema:{type:"object",properties:{...props,access:accessSchema},additionalProperties:false}};
export function createMetadataDispatch(domain,{beforeCall=()=>{}}={}){
 return async (msg,actor)=>{
  if(msg.method==="initialize")return result(msg.id,{protocolVersion:"2025-11-25",capabilities:{tools:{listChanged:false}},serverInfo:{name:"central-credential-metadata",version:"0.1.0"}});
  if(msg.method==="notifications/initialized")return;
  if(msg.method==="ping")return result(msg.id,{});
  if(msg.method==="tools/list")return result(msg.id,{tools:[...(domain.access?[prepareWithAccess,...metadataTools.slice(1)]:metadataTools),...inventoryTools.filter(t=>t.name==="credential_list"?typeof domain.inventory==="function"&&typeof domain.capabilities==="function":typeof domain.capabilities==="function"),...(domain.delivery?useTools:[])]});
  if(msg.method!=="tools/call")return rpcError(msg.id,-32601,"Method not found");
  try{
   beforeCall();
   const a=msg.params?.arguments;
   if(!a||typeof a!=="object"||Array.isArray(a))return rpcError(msg.id,-32602,"Invalid arguments");
   let receipt;
   if(msg.params.name==="credential_use"&&domain.delivery&&actor){
    return result(msg.id,content(await domain.delivery.use(actor,a)));
   }else if(msg.params.name==="credential_use_status"&&domain.delivery&&actor){
    if(!exact(a,"operationId")||!matches(operationId,a.operationId))return rpcError(msg.id,-32602,"Invalid operation ID");
    return result(msg.id,content(await domain.delivery.status(actor,a.operationId)));
   }else if(msg.params.name==="credential_capabilities"&&typeof domain.capabilities==="function"){
    if(Object.keys(a).length)return rpcError(msg.id,-32602,"Invalid arguments");
    return result(msg.id,content(capabilityResult(await domain.capabilities())));
   }else if(msg.params.name==="credential_list"&&typeof domain.inventory==="function"&&typeof domain.capabilities==="function"){
    if(Object.keys(a).some(k=>!["limit","offset","query"].includes(k)))return rpcError(msg.id,-32602,"Invalid arguments");
    const limit=a.limit??20,offset=a.offset??0,query=a.query??"";
    if(!Number.isInteger(limit)||limit<1||limit>50||!Number.isInteger(offset)||offset<0||offset>10000||typeof query!=="string"||query.length>120)return rpcError(msg.id,-32602,"Invalid pagination");
    const capabilities=capabilityResult(await domain.capabilities());
    return result(msg.id,content(publicInventory(await domain.inventory(),{limit,offset,query},capabilities.metadataWritesEnabled)));
   }else if(msg.params.name==="credential_prepare"&&domain.access&&Object.hasOwn(a,"access")){
    const {access,...metadata}=a,keys=Object.keys(metadata);
    if(keys.some(k=>!Object.hasOwn(props,k))||keys.length&&(typeof a.name!=="string"||typeof a.type!=="string"))return rpcError(msg.id,-32602,"Only credential metadata accepted");
    receipt=await domain.access.prepare(access,keys.length?metadata:null);
   }else if(msg.params.name==="credential_prepare"){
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
