// Dedicated MCP endpoint; enabled only by explicit local grant configuration.
import {createHash,randomBytes,timingSafeEqual} from 'node:crypto';
import {readFile,lstat} from 'node:fs/promises';
import {agentOperations} from './kanban-agent.mjs';
const protocol='2025-11-25';
const object=(properties,required=Object.keys(properties))=>({type:'object',properties,required,additionalProperties:false});
const str={type:'string'},id={type:'string',minLength:1,maxLength:200},opId={type:'string',pattern:'^[A-Za-z0-9_-]{8,100}$'},nullableId={type:['string','null']};
const schemas={
 discover:object({}),get_board:object({}),get_card:object({itemId:id}),verify:object({operationId:opId}),
 ensure_board:object({operationId:opId}),add_issue:object({operationId:opId,issueNumber:{type:'integer',minimum:1}}),
 create_draft:object({operationId:opId,title:str,body:str,columnId:id}),
 edit_draft:object({operationId:opId,itemId:id,expectedRevision:str,title:str,body:str}),
 move:object({operationId:opId,itemId:id,expectedColumnId:nullableId,columnId:id}),
 reorder:object({operationId:opId,itemId:id,expectedColumnId:nullableId,afterItemId:nullableId}),
 configure_columns:object({operationId:opId,expectedRevision:str,columns:{type:'array',minItems:1,maxItems:20,items:object({id,name:str,color:{enum:['GRAY','BLUE','GREEN','YELLOW','ORANGE','RED','PINK','PURPLE']},description:str},['name','color'])}})
};
const validGrant=g=>g&&typeof g.actor==='string'&&/^[A-Za-z0-9_.-]{1,100}$/.test(g.actor)&&typeof g.projectId==='string'&&/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(g.projectId)&&typeof g.repository==='string'&&/^mmcromero\/[A-Za-z0-9_.-]+$/.test(g.repository)&&typeof g.repositoryId==='string'&&/^[A-Za-z0-9_+=-]{1,200}$/.test(g.repositoryId)&&typeof g.tokenHash==='string'&&/^[a-f0-9]{64}$/.test(g.tokenHash)&&Number.isSafeInteger(g.expiresAt)&&Array.isArray(g.operations)&&g.operations.length>0&&new Set(g.operations).size===g.operations.length&&g.operations.every(x=>agentOperations.includes(x));
export async function readKanbanGrants(path){
 const info=await lstat(path);
 if(!info.isFile()||info.isSymbolicLink()||(info.mode&0o077)!==0||info.size>65536)throw Error('GRANT_FILE_INVALID');
 return parseKanbanGrants(await readFile(path,'utf8'));
}
// Supervisor options contain only grant hashes, never bearer values.
export function parseKanbanGrants(text){
 if(typeof text!=="string"||Buffer.byteLength(text,"utf8")>65536)throw Error("GRANT_FILE_INVALID");
 const value=JSON.parse(text);
 if(value.version!==1||!Array.isArray(value.grants)||value.grants.length>100||!value.grants.every(g=>validGrant(g)&&Object.keys(g).every(k=>["actor","projectId","repository","repositoryId","tokenHash","expiresAt","operations"].includes(k)))||new Set(value.grants.map(g=>g.tokenHash)).size!==value.grants.length)throw Error('GRANT_FILE_INVALID');
 return value.grants;
}
const projectArgument={type:'string',minLength:1,maxLength:100,pattern:'^[a-z0-9]+(?:[-_][a-z0-9]+)*$'};
const validProjectId=id=>typeof id==='string'&&id.length<=100&&/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(id);
function catalogSchema(op){
 const base=schemas[op];
 return {...base,properties:{...base.properties,projectId:projectArgument},
  required:op==='discover'?base.required:[...base.required,'projectId']};
}
const validCatalogGrant=g=>g?.catalog===true&&validGrant({...g,
 projectId:'catalog',repository:'mmcromero/catalog',repositoryId:'catalog'});
export function createKanbanMcpHandler({domain,loadGrants,readJson,sendJson,now=()=>Date.now(),authenticatePeer,catalog}){
 const sessions=new Map();
 const fingerprint=g=>createHash('sha256').update(JSON.stringify(g)).digest('hex');
 async function handle(req,res){
  const send=(status,value,extra={})=>sendJson(res,status,value,{'Cache-Control':'no-store',...extra});
  const deny=status=>send(status,{error:{code:'MCP_ACCESS_DENIED'}});
  try{
   // The outer router enforces an explicitly authorized internal peer and exact path. Never accept Origin.
   if(req.method!=='POST'||req.headers.origin!==undefined)return deny(403);
   let grant;
   if (authenticatePeer) {
    if(req.headers.authorization!==undefined)return deny(401);
    grant=await authenticatePeer(req);
    if(grant&&!(grant.catalog===true?catalog&&validCatalogGrant(grant):validGrant(grant)))return deny(503);
   } else {
    const header=req.headers.authorization;
    if(typeof header!=='string'||!/^Bearer [a-f0-9]{64}$/.test(header))return deny(401);
    const digest=createHash('sha256').update(header.slice(7)).digest();
    const grants=await loadGrants();
    if(!Array.isArray(grants)||!grants.every(validGrant)||new Set(grants.map(x=>x.tokenHash)).size!==grants.length)return deny(503);
    grant=grants.find(g=>timingSafeEqual(digest,Buffer.from(g.tokenHash,'hex')));
   }
   if(!grant||grant.expiresAt<=now())return deny(401);
   for(const [key,value] of sessions)if(value.expiresAt<=now())sessions.delete(key);
   const msg=await readJson(req,32768);
   if(!msg||Array.isArray(msg)||msg.jsonrpc!=='2.0'||typeof msg.method!=='string')return deny(400);
   const id=msg.id,hasId=Object.hasOwn(msg,'id'),sid=req.headers['mcp-session-id'];
   if(hasId&&!(typeof id==='string'&&id.length<=200||Number.isSafeInteger(id)))return deny(400);
   const reply=result=>send(200,{jsonrpc:'2.0',id,result});
   const err=(code,message)=>send(200,{jsonrpc:'2.0',id,error:{code,message}});
   if(msg.method==='initialize'){
    if(!hasId||sid||msg.params?.protocolVersion!==protocol||sessions.size>=500)return deny(400);
    const key=randomBytes(32).toString('hex');
    sessions.set(key,{binding:fingerprint(grant),expiresAt:Math.min(grant.expiresAt,now()+3600000),ready:false});
    return send(200,{jsonrpc:'2.0',id,result:{protocolVersion:protocol,capabilities:{tools:{}},serverInfo:{name:'central-kanban',version:'1.0.0'}}},{'Mcp-Session-Id':key});
   }
   const session=typeof sid==='string'&&sessions.get(sid);
   if(!session||session.binding!==fingerprint(grant)||req.headers['mcp-protocol-version']!==protocol)return deny(403);
   if(msg.method==='notifications/initialized'&&!hasId){session.ready=true;res.writeHead(202,{'Cache-Control':'no-store'});res.end();return;}
   if(!hasId||!session.ready)return deny(400);
   if(msg.method==='ping')return reply({});
   if(msg.method==='tools/list')return reply({tools:grant.operations.map(op=>({name:'kanban_'+op,
    description:grant.catalog===true
     ? (op==='discover'?'List authorized projects without projectId, or discover the linked board for one project.':'Use the projectId from kanban_discover to '+op+' on its linked board.')
     : 'Operate only on the project and repository authorized by the current grant: '+op,
    inputSchema:grant.catalog===true?catalogSchema(op):schemas[op]}))});
   if(msg.method!=='tools/call')return err(-32601,'Method not found');
   const name=msg.params?.name,op=typeof name==='string'&&name.startsWith('kanban_')?name.slice(7):'';
   if(!grant.operations.includes(op))return err(-32602,'Operation denied');
   const args=msg.params?.arguments;
   if(!args||typeof args!=='object'||Array.isArray(args))return err(-32602,'Invalid arguments');
   let result;
   if(grant.catalog===true){
    const {projectId,...toolArgs}=args;
    if(op==='discover'&&projectId===undefined&&Object.keys(toolArgs).length===0){
     const data=await catalog.list();
     result={status:data.catalogUnavailable?'indeterminate':'confirmed',
      projects:data.targets.map(({projectId,repository,name})=>({projectId,repository,...(name?{name}:{})}))};
    }else{
     if(!validProjectId(projectId))return err(-32602,'Use projectId from kanban_discover');
     let target;
     try{target=await catalog.resolve(projectId);}catch{return err(-32602,'Project not authorized or could not be verified');}
     if(!target||target.projectId!==projectId)return err(-32602,'Project not authorized');
     result=await domain.dispatch({actor:grant.actor,expiresAt:grant.expiresAt,
      operations:grant.operations,...target},op,toolArgs);
    }
   }else{
    const {tokenHash,...scope}=grant;
    result=await domain.dispatch(scope,op,args);
   }
   return reply({content:[{type:'text',text:JSON.stringify(result)}],isError:!['confirmed','already_present'].includes(result.status)});
  }catch(e){return deny(e?.status===413?413:e?.status===400?400:503);}
 }
 return handle;
}
