import https from 'node:https';
import {readFileSync} from 'node:fs';
import {createKanbanMcpHandler,readKanbanGrants} from './kanban-mcp.mjs';
const [dir]=process.argv.slice(2);
const handler=createKanbanMcpHandler({
 domain:{async dispatch(scope,op,args){
  if(scope.actor!=='homologacao-17'||scope.repositoryId!=='R_kgDOWD-y9Q'||scope.repository!=='mmcromero/poc-kanban-mcp-001'||scope.projectId!=='poc-kanban-mcp-001'||op!=='discover')throw Error('SCOPE');
  return {status:'confirmed',boardId:'PVT_kwHOAINYaM4BuQbZ',fixture:21,simulatedDomain:true};
 }},
 loadGrants:()=>readKanbanGrants(dir+'/grants.json'),
 async readJson(req,max){let n=0;const parts=[];for await(const p of req){n+=p.length;if(n>max)throw Error('SIZE');parts.push(p)}return JSON.parse(Buffer.concat(parts))},
 sendJson(res,status,value,headers){const body=JSON.stringify(value);res.writeHead(status,{'Content-Type':'application/json','Content-Length':Buffer.byteLength(body),...headers});res.end(body)}
});
https.createServer({key:readFileSync(dir+'/tls/key.pem'),cert:readFileSync(dir+'/tls/cert.pem'),minVersion:'TLSv1.2'},(req,res)=>{
 if(req.url!=='/internal/kanban-mcp'){res.writeHead(404);res.end();return}
 handler(req,res);
}).listen(18444,'127.0.0.1',()=>console.log('DIRECT_HANDLER_READY'));
