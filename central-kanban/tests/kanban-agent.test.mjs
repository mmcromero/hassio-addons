import {it,expect} from 'vitest';
import {createKanbanAgentDomain} from '../server/kanban-agent.mjs';
async function runAgentContract(createKanbanAgentDomain){
 const clone=x=>JSON.parse(JSON.stringify(x));
 const now=()=>1000,scope={actor:'agent-a',projectId:'test',repository:'mmcromero/test',repositoryId:'R_TEST',expiresAt:10000,operations:['discover','get_board','get_card','ensure_board','add_issue','create_draft','edit_draft','move','reorder','configure_columns','verify']};
 const target={repository:scope.repository,repoId:'R_TEST',ownerId:'U_TEST',projectId:'test'};
 function fixture({linked=true}={}){
  let boards=linked?[{id:'BOARD',title:'Kanban test',public:false,closed:false,repositories:[{nodeId:'R_TEST'}]}]:[];
  let board={id:'BOARD',complete:true,fieldId:'FIELD',columns:[{id:'A',name:'A fazer',color:'BLUE',description:''},{id:'B',name:'Em execução',color:'YELLOW',description:''},{id:'C',name:'Concluído',color:'GREEN',description:''}],items:[]};
  let state={version:1,repoId:'R_TEST',operations:{}},calls=[],fail='',badInventory=false,seq=0,readFailures=0,readFailuresAfterAdd=0;
  const journal={lock:async(repo,cb)=>cb(state,async()=>{})};
  const domain=createKanbanAgentDomain({resolveScope:async s=>s.repository===target.repository&&s.repositoryId===target.repoId&&s.projectId===target.projectId?target:null,readInventory:async()=>({complete:!badInventory,boards:clone(boards)}),readBoard:async(id,t,o={})=>{if(readFailures>0){readFailures--;throw Error('read response unavailable');}if(id!==board.id)throw Error('bad id');return clone(board);},readIssue:async(t,n)=>({id:'ISSUE_'+n,repositoryId:'R_TEST'}),withLock:async(k,cb)=>cb(),journal,now,mutate:async(op,v)=>{
   calls.push(op);
   if(fail==='before:'+op){fail='';throw Error('response lost before write');}
   let value={id:'OK'};
   if(op==='create_board'){boards.push({id:'BOARD',title:v.title,public:false,closed:false,repositories:[]});value={id:'BOARD',title:v.title,public:false};}
   if(op==='columns'){board.columns=v.options.map((c,i)=>({...c,id:c.id||'NEW_'+i}));}
   if(op==='link')boards[0].repositories=[{nodeId:'R_TEST'}];
   if(op==='add_issue'){board.items.push({id:'ITEM_ISSUE',kind:'issue',contentId:v.contentId,repositoryId:'R_TEST',number:1,title:'test issue',columnId:'A',revision:'1'});}
   if(op==='create_draft'){const id='DRAFT_'+(++seq);board.items.push({id,kind:'draft',contentId:'CONTENT_'+seq,title:v.title,body:v.body,columnId:null,revision:'1'});value={id};}
   if(op==='edit_draft'){const x=board.items.find(i=>i.contentId===v.draftIssueId);Object.assign(x,{title:v.title,body:v.body,revision:'2'});}
   if(op==='move'){board.items.find(i=>i.id===v.item).columnId=v.option;}
   if(op==='reorder'){const ix=board.items.findIndex(i=>i.id===v.item),[x]=board.items.splice(ix,1);const at=v.after?board.items.findIndex(i=>i.id===v.after)+1:0;board.items.splice(at,0,x);}
   if(fail==='after:'+op){fail='';if(op==='add_issue')readFailures=readFailuresAfterAdd;throw Error('response lost after write');}
   return value;
  }});
  return {domain,board,boards,calls,state,setFail:v=>fail=v,setIncomplete:v=>badInventory=v,setReadFailuresAfterAdd:v=>readFailuresAfterAdd=v};
 }
 const passed=[],check=(name,value)=>{if(!value)throw Error('FAIL '+name);passed.push(name);};
 let x=fixture();
 const run=(op,args={},s=scope)=>x.domain.dispatch(s,op,args);
 check('grant denies operation',(await run('ensure_board',{operationId:'ensure-001'},{...scope,operations:['discover']})).reason==='GRANT_FORBIDDEN'&&x.calls.length===0);
 check('expired grant',(await run('discover',{}, {...scope,expiresAt:999})).reason==='GRANT_EXPIRED');
 check('reject foreign target',(await run('discover',{}, {...scope,repository:'mmcromero/other'})).reason==='TARGET_FORBIDDEN');
 check('reject arbitrary arguments',(await run('discover',{boardId:'OTHER'})).reason==='INVALID_ARGUMENTS');
 check('read exact board',(await run('get_board')).board.id==='BOARD');
 check('reuse existing',(await run('ensure_board',{operationId:'ensure-001'})).status==='already_present'&&x.calls.length===0);
 check('add issue',(await run('add_issue',{operationId:'add-issue-1',issueNumber:1})).status==='confirmed');
 check('same issue dedup',(await run('add_issue',{operationId:'add-issue-2',issueNumber:1})).status==='confirmed'&&x.calls.filter(c=>c==='add_issue').length===1);
 x=fixture();x.setReadFailuresAfterAdd(1);x.setFail('after:add_issue');
 const ambiguousIssue=await run('add_issue',{operationId:'add-issue-ambiguous-1',issueNumber:23});
 check('lost add_issue response remains pending when verification read fails',ambiguousIssue.status==='indeterminate'&&x.board.items.length===1);
 const afterAmbiguousMove=await run('move',{operationId:'move-after-add-issue-1',itemId:'ITEM_ISSUE',expectedColumnId:'A',columnId:'B'});
 check('new move reconciles completed add_issue before writing',afterAmbiguousMove.status==='confirmed'&&x.board.items[0].columnId==='B');
 check('reconciliation never repeats add_issue',x.calls.filter(c=>c==='add_issue').length===1&&x.board.items.length===1);
 x=fixture();x.setReadFailuresAfterAdd(2);x.setFail('after:add_issue');
 const pendingIssue=await run('add_issue',{operationId:'add-issue-verify-1',issueNumber:23});
 check('ambiguous add_issue is recorded for later verification',pendingIssue.status==='indeterminate'&&x.board.items.length===1);
 check('verify stays indeterminate while GitHub reread is unavailable',(await run('verify',{operationId:'add-issue-verify-1'})).status==='indeterminate');
 const verifiedIssue=await run('verify',{operationId:'add-issue-verify-1'});
 check('verify reconciles persisted add_issue without repeating it',verifiedIssue.status==='confirmed'&&verifiedIssue.reconciled===true&&x.calls.filter(c=>c==='add_issue').length===1&&x.board.items.length===1);
 check('URL title rejected',(await run('create_draft',{operationId:'draft-url-1',title:'https://github.com/mmcromero/other/issues/1',body:'',columnId:'A'})).reason==='INVALID_DRAFT');
 const draftArgs={operationId:'draft-001',title:'Rascunho',body:'conteúdo sintético',columnId:'B'};
 x.setFail('after:create_draft');check('lost draft response',(await run('create_draft',draftArgs)).status==='indeterminate'&&x.board.items.length===2);
 const n=x.calls.length;check('pending blocks other write',(await run('move',{operationId:'move-001',itemId:'ITEM_ISSUE',expectedColumnId:'A',columnId:'B'})).reason==='RECONCILIATION_REQUIRED'&&x.calls.length===n);
 const rec=await run('create_draft',{...draftArgs});check('recover draft by marker and resume only status',rec.status==='confirmed'&&rec.reconciled&&x.board.items.length===2&&x.calls.filter(c=>c==='create_draft').length===1&&x.board.items[1].columnId==='B');
 check('replay with reordered keys',(await run('create_draft',{columnId:'B',body:'conteúdo sintético',title:'Rascunho',operationId:'draft-001'})).replayed===true);
 check('same id different intent denied',(await run('create_draft',{...draftArgs,title:'different'})).reason==='OPERATION_ID_REUSED');
 check('agent body hides marker',(await run('get_card',{itemId:rec.itemId})).item.body==='conteúdo sintético');
 check('edit issue denied',(await run('edit_draft',{operationId:'edit-issue-1',itemId:'ITEM_ISSUE',expectedRevision:'1',title:'new',body:''})).reason==='DRAFT_CONFLICT');
 check('edit draft',(await run('edit_draft',{operationId:'edit-draft-1',itemId:rec.itemId,expectedRevision:'1',title:'updated',body:'new'})).status==='confirmed');
 check('stale move denied',(await run('move',{operationId:'stale-move-1',itemId:rec.itemId,expectedColumnId:'A',columnId:'C'})).reason==='ITEM_CONFLICT');
 x.setFail('after:move');const move={operationId:'move-draft-1',itemId:rec.itemId,expectedColumnId:'B',columnId:'C'};
 const ambiguousMove=await run('move',move);
  check('ambiguous move reconciled from GitHub',ambiguousMove.status==='confirmed'&&ambiguousMove.reconciled===true);
 const before=x.calls.length;check('reconcile move without repeat',(await run('move',move)).reconciled===true&&x.calls.length===before);
 let snap=(await run('get_board')).board;
 check('column removal denied',(await run('configure_columns',{operationId:'remove-col-1',expectedRevision:snap.revision,columns:snap.columns.filter(c=>c.id!=='C')})).reason==='COLUMN_REMOVAL_FORBIDDEN');
 const want=[snap.columns[0],{name:'Revisão',color:'PURPLE',description:'synthetic'},...snap.columns.slice(1)];
 check('dynamic columns verified',(await run('configure_columns',{operationId:'columns-001',expectedRevision:snap.revision,columns:want})).status==='confirmed'&&x.board.columns.length===4);
 check('no raw draft body or description in journal',!JSON.stringify(x.state).includes('conteúdo sintético')&&!JSON.stringify(x.state).includes('synthetic'));
 check('foreign item stops read',await (async()=>{x.board.items.push({id:'FOREIGN',kind:'issue',repositoryId:'OTHER'});const z=await run('get_board');x.board.items.pop();return z.reason==='FOREIGN_ITEM';})());
 x.boards[0].repositories.push({nodeId:'OTHER'});check('foreign linked repo denied',(await run('discover')).reason==='BOARD_SCOPE_CONFLICT');x.boards[0].repositories.pop();
 x.setIncomplete(true);check('partial inventory denied',(await run('discover')).reason==='INVENTORY_INDETERMINATE');x.setIncomplete(false);
 x=fixture({linked:false});x.setFail('before:link');
 const en={operationId:'ensure-new-1'};check('partial provision recorded',(await run('ensure_board',en)).status==='indeterminate'&&x.boards.length===1&&x.calls.filter(c=>c==='create_board').length===1);
 check('resume known board link',(await run('ensure_board',en)).status==='confirmed'&&x.calls.filter(c=>c==='create_board').length===1&&x.boards[0].repositories.length===1);
 x=fixture({linked:false});x.setFail('after:create_board');
 check('unknown create outcome blocked',(await run('ensure_board',en)).status==='indeterminate'&&x.boards.length===1);
 const c=x.calls.length;check('unknown create never retried',(await run('ensure_board',en)).status==='indeterminate'&&x.calls.length===c);
 return passed;
}
it('validates scoped agent operations, idempotency and partial failures',async()=>{const checks=await runAgentContract(createKanbanAgentDomain);expect(checks).toHaveLength(36);});
