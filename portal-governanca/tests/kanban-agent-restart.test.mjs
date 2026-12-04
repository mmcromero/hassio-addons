import {it,expect} from 'vitest';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createAgentJournal,createKanbanAgentDomain} from '../server/kanban-agent.mjs';

// Disk journal is real; GitHub upstream and fault injection are synthetic.
async function fixture(task){
 const dir=await mkdtemp(join(tmpdir(),'kanban-g6-'));
 try{
  const scope={actor:'g6',projectId:'synthetic',repository:'mmcromero/synthetic',repositoryId:'REPO',expiresAt:100000,operations:['discover','ensure_board','create_draft','get_board','get_card','verify']};
  const target={repository:scope.repository,repoId:'REPO',ownerId:'OWNER'};
  const boards=[],calls=[];
  const b={id:'BOARD',complete:true,fieldId:'FIELD',columns:[{id:'A',name:'Todo',color:'GRAY'}],items:[]};
  let fail='';
  const clone=x=>JSON.parse(JSON.stringify(x));
  const domain=()=>createKanbanAgentDomain({now:()=>1000,journal:createAgentJournal(dir),withLock:async(_,fn)=>fn(),resolveScope:async()=>target,readInventory:async()=>({complete:true,boards:clone(boards)}),readBoard:async(id)=>{if(id!==b.id)throw Error('WRONG_BOARD');return clone(b)},readIssue:async()=>null,mutate:async(op,v)=>{
   calls.push(op);
   if(fail==='before:'+op){fail='';throw Error('synthetic fault before effect');}
   let res={id:'OK'};
   if(op==='create_board'){boards.push({id:b.id,title:v.title,public:false,closed:false,repositories:[]});res={id:b.id,title:v.title,public:false};}
   if(op==='columns')b.columns=v.options.map((c,i)=>({...c,id:c.id||'COL'+i}));
   if(op==='link')boards[0].repositories=[{nodeId:'REPO'}];
   if(op==='create_draft'){b.items.push({id:'ITEM',kind:'draft',contentId:'DRAFT',title:v.title,body:v.body,revision:'1',columnId:null});res={id:'ITEM'};}
   if(op==='move')b.items.find(i=>i.id===v.item).columnId=v.option;
   if(fail==='after:'+op){fail='';throw Error('synthetic fault after effect');}
   return res;
  }});
  await task({run:async(op,args={})=>domain().dispatch(scope,op,args),boards,b,calls,fail:v=>fail=v});
 }finally{await rm(dir,{recursive:true,force:true})}
}
it('recovers captured board after link interruption and pins it across fresh domain instances',async()=>fixture(async f=>{
 const args={operationId:'ensure-g6-001'};
 f.fail('before:link');
 expect((await f.run('ensure_board',args)).status).toBe('indeterminate');
 expect((await f.run('discover')).reason).toBe('BOARD_PROVISIONING_PENDING');
 expect(await f.run('ensure_board',args)).toMatchObject({status:'confirmed',boardId:'BOARD',reconciled:true});
 expect(f.calls.filter(x=>x==='create_board')).toHaveLength(1);
 expect(await f.run('ensure_board',args)).toMatchObject({replayed:true,boardId:'BOARD'});
 expect((await f.run('verify',{operationId:args.operationId})).receipt.boardId).toBe('BOARD');
 f.boards[0].repositories=[];
 f.boards.push({id:'OTHER',title:'Other',public:false,closed:false,repositories:[{nodeId:'REPO'}]});
 const n=f.calls.length;
 expect((await f.run('discover')).reason).toBe('BOARD_SCOPE_CONFLICT');
 expect((await f.run('ensure_board',{operationId:'ensure-g6-002'})).reason).toBe('BOARD_SCOPE_CONFLICT');
 f.boards[1].repositories=[];
 expect((await f.run('ensure_board',{operationId:'ensure-g6-003'})).reason).toBe('BOARD_SCOPE_CONFLICT');
 expect(f.calls).toHaveLength(n);
}));
it('recovers draft partial creation after restarting domain without duplicating the draft',async()=>fixture(async f=>{
 expect((await f.run('ensure_board',{operationId:'ensure-g6-004'})).status).toBe('confirmed');
 const args={operationId:'draft-g6-001',title:'Synthetic draft',body:'Synthetic only',columnId:'COL1'};
 f.fail('after:create_draft');
 expect((await f.run('create_draft',args)).status).toBe('indeterminate');
 expect(f.b.items).toHaveLength(1);
 expect(await f.run('create_draft',args)).toMatchObject({status:'confirmed',reconciled:true,itemId:'ITEM'});
 expect((await f.run('get_card',{itemId:'ITEM'})).item).toMatchObject({body:args.body,columnId:'COL1'});
 expect(f.calls.filter(x=>x==='create_draft')).toHaveLength(1);
 expect((await f.run('create_draft',args)).replayed).toBe(true);
}));
it('never blindly recreates a board whose creation response was lost before ID capture',async()=>fixture(async f=>{
 f.fail('after:create_board');
 const args={operationId:'ensure-g6-005'};
 expect((await f.run('ensure_board',args)).status).toBe('indeterminate');
 const n=f.calls.length;
 expect((await f.run('ensure_board',args)).status).toBe('indeterminate');
 expect(f.calls).toHaveLength(n);expect(f.boards).toHaveLength(1);
}));
