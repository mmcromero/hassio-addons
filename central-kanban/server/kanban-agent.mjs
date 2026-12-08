// Shared Kanban agent domain. The caller supplies server-authorized scope, never raw GraphQL.
import {createHash,randomUUID} from 'node:crypto';
import {mkdir,open,readFile,rename,unlink} from 'node:fs/promises';
import {join} from 'node:path';
const OWNER='mmcromero';
const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;
const hash=v=>createHash('sha256').update(typeof v==='string'?v:JSON.stringify(canonical(v))).digest('hex');
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const guard=(ok,code)=>{if(!ok)throw Object.assign(new Error(code),{guard:true,code});};
const colors=new Set(['GRAY','BLUE','GREEN','YELLOW','ORANGE','RED','PINK','PURPLE']);
const keys={discover:[],get_board:[],get_card:['itemId'],ensure_board:['operationId'],add_issue:['operationId','issueNumber'],create_draft:['operationId','title','body','columnId'],edit_draft:['operationId','itemId','expectedRevision','title','body'],move:['operationId','itemId','expectedColumnId','columnId'],reorder:['operationId','itemId','expectedColumnId','afterItemId'],configure_columns:['operationId','expectedRevision','columns'],verify:['operationId']};
export const agentOperations=Object.freeze(Object.keys(keys));
const readOps=new Set(['discover','get_board','get_card','verify']);
const nodeId=v=>typeof v==='string'&&/^[A-Za-z0-9_+=-]{1,200}$/.test(v);
const operationId=v=>typeof v==='string'&&/^[A-Za-z0-9_-]{8,100}$/.test(v);
const exact=(o,k)=>o&&typeof o==='object'&&!Array.isArray(o)&&same(Object.keys(o).sort(),[...k].sort());
const options=b=>b.columns.map(c=>({id:c.id,name:c.name,color:c.color,description:c.description||''}));
const revision=b=>hash(options(b));
const safeBoard=b=>({id:b.id,columns:options(b),revision:revision(b),items:b.items.map(({id,kind,title,columnId,revision,number})=>({id,kind,title,columnId,revision,number}))});
function bodyWithMarker(body,marker){return body+'\n\n<!-- portal-kanban-operation:'+marker+' -->';}
function validText(v,max,required=false){return typeof v==='string'&&v.length<=max&&(!required||v.trim().length>0);}
export function createAgentJournal(directory){
 return {async lock(repoId,task){
  await mkdir(directory,{recursive:true,mode:0o700});
  const base=join(directory,hash(repoId)),lock=base+'.lock',file=base+'.json';
  let l;try{l=await open(lock,'wx',0o600);}catch{throw Object.assign(new Error('JOURNAL_LOCKED'),{guard:true,code:'JOURNAL_LOCKED'});}
  try{
   let state;try{state=JSON.parse(await readFile(file,'utf8'));}catch(e){if(e.code!=='ENOENT')throw e;state={version:1,repoId,operations:{}};}
   guard(state.version===1&&state.repoId===repoId&&state.operations&&typeof state.operations==='object','JOURNAL_INVALID');
   const save=async()=>{const tmp=base+'.'+randomUUID()+'.tmp',f=await open(tmp,'wx',0o600);try{await f.writeFile(JSON.stringify(state));await f.sync();}finally{await f.close();}await rename(tmp,file);const d=await open(directory,'r');try{try{await d.sync();}catch(error){if(!['EINVAL','ENOTSUP','EOPNOTSUPP'].includes(error?.code))throw error;}}finally{await d.close();}};
   return await task(state,save);
  }finally{await l.close();await unlink(lock);}
 }};
}
// Adapter injects the same GraphQL client, project resolution and lock used by the browser.
export function createKanbanAgentDomain({resolveScope,readInventory,readBoard,readIssue,mutate,withLock,journal,now=()=>Date.now(),requireInitialAbsence=false}){
 const result=(status,extra={})=>({status,...extra,verifiedAt:new Date(now()).toISOString()});
 async function dispatch(scope,op,args={}){
  try{
   guard(scope&&typeof scope.actor==='string'&&typeof scope.projectId==='string'&&typeof scope.repository==='string'&&Array.isArray(scope.operations)&&scope.operations.includes(op),'GRANT_FORBIDDEN');
   guard(Object.hasOwn(keys,op)&&exact(args,keys[op]),'INVALID_ARGUMENTS');
   if(!readOps.has(op)||op==='verify')guard(operationId(args.operationId),'INVALID_OPERATION_ID');
   const checkGrant=()=>guard(Number.isSafeInteger(scope.expiresAt)&&scope.expiresAt>now(),'GRANT_EXPIRED');
   checkGrant();
   const write=async(op,vars)=>{checkGrant();return mutate(op,vars);};
   const target=await resolveScope(scope);
   guard(target&&nodeId(target.repoId)&&nodeId(target.ownerId)&&target.repository===scope.repository,'TARGET_FORBIDDEN');
   return await withLock('agent:'+target.repoId,()=>journal.lock(target.repoId,async(state,save)=>{
    // A board created by this journal remains the only authorized board for this repository.
    // Recover the binding from older journals that already captured an ensure ID.
    const createdIds=[...new Set(Object.values(state.operations).filter(e=>e?.plan?.kind==='ensure'&&e.boardId).map(e=>e.boardId))];
    guard(createdIds.length<=1&&createdIds.every(nodeId),'JOURNAL_BOARD_BINDING_INVALID');
    if(state.boundBoardId!==undefined)guard(nodeId(state.boundBoardId)&&createdIds.length===1&&createdIds[0]===state.boundBoardId,'JOURNAL_BOARD_BINDING_INVALID');
    if(createdIds.length===1&&state.boundBoardId===undefined){state.boundBoardId=createdIds[0];await save();}
    const inventory=async()=>{
     const i=await readInventory(target,{includeUnlinked:op==='ensure_board'});
     guard(i.complete&&Array.isArray(i.boards),'INVENTORY_INDETERMINATE');
     const linked=i.boards.filter(b=>b.repositories.some(r=>r.nodeId===target.repoId));
     guard(linked.length<=1,'MULTIPLE_BOARDS');
     const b=linked[0];
     if(scope.expectedBoardId!==undefined)guard(b?.id===scope.expectedBoardId,'BOARD_SCOPE_CONFLICT');
     if(state.boundBoardId!==undefined){
      const pending=Object.values(state.operations).some(e=>e?.plan?.kind==='ensure'&&e.boardId===state.boundBoardId&&!e.receipt);
      guard(b?b.id===state.boundBoardId:pending,'BOARD_SCOPE_CONFLICT');
     }
     if(b)guard(b.public===false&&b.closed===false&&b.repositories.length===1&&b.repositories[0].nodeId===target.repoId,'BOARD_SCOPE_CONFLICT');
     return {all:i.boards,linked:b||null};
    };
    const fresh=async id=>{
     const i=await inventory();guard(i.linked?.id===id,'BOARD_SCOPE_CONFLICT');
     const b=await readBoard(id,target);guard(b?.id===id&&b.complete,'BOARD_INDETERMINATE');
     guard(b.items.every(x=>x.kind==='draft'||x.repositoryId===target.repoId),'FOREIGN_ITEM');
     return b;
    };
    // Reconcile against a fresh, complete GitHub read. A successful mutation
    // response is not the source of truth; the persisted ProjectV2 state is.
    const verifyPlan=async entry=>{
     const plan=entry?.plan;if(!plan)return null;
     if(plan.kind==='existing'){const i=await inventory();return i.linked?.id===entry.boardId?{boardId:entry.boardId}:null;}
     if(plan.kind==='ensure'){
      const i=await inventory();if(!i.linked||!entry.boardId||i.linked.id!==entry.boardId)return null;
      const bb=await fresh(entry.boardId);
      return bb.columns.map(c=>c.name+':'+c.color).join('|')==='A fazer:BLUE|Em execução:YELLOW|Concluído:GREEN'?{boardId:bb.id}:null;
     }
     if(!entry.boardId)return null;
     const bb=await fresh(entry.boardId),item=bb.items.find(i=>i.id===plan.itemId);
     if(plan.kind==='issue'){
      const matches=bb.items.filter(i=>i.kind==='issue'&&i.contentId===plan.contentId);
      return matches.length===1?{itemId:matches[0].id}:null;
     }
     if(plan.kind==='draft'){
      const matches=bb.items.filter(i=>i.kind==='draft'&&i.body?.endsWith('\n\n<!-- portal-kanban-operation:'+plan.marker+' -->')&&hash({title:i.title,body:i.body})===plan.contentHash);
      if(matches.length!==1)return null;
      if(matches[0].columnId!==plan.columnId)return {partial:true,itemId:matches[0].id};
      return {itemId:matches[0].id};
     }
     if(plan.kind==='edit')return item?.kind==='draft'&&hash({title:item.title,body:item.body})===plan.contentHash?{itemId:item.id}:null;
     if(plan.kind==='move')return item?.columnId===plan.columnId?{itemId:item.id}:null;
     if(plan.kind==='reorder'){
      const ids=bb.items.filter(i=>i.columnId===plan.columnId).map(i=>i.id);
      return ids.includes(plan.itemId)&&(plan.afterItemId?ids.indexOf(plan.afterItemId)>=0&&ids.indexOf(plan.itemId)===ids.indexOf(plan.afterItemId)+1:ids[0]===plan.itemId)?{itemId:plan.itemId}:null;
     }
     if(plan.kind==='columns'){
      const current=options(bb);
      return current.length===plan.columnProof.length&&plan.columnProof.every((c,i)=>hash({...current[i],id:c.existingId?current[i].id:null})===c.hash)?{}:null;
     }
     return null;
    };
    const inv=await inventory(),boardId=inv.linked?.id;
    if(requireInitialAbsence&&state.boundBoardId===undefined){
     guard(!boardId,'INITIAL_BOARD_ALREADY_EXISTS');
     if(state.initialAbsenceVerified!==true){
      guard(op==='discover','INITIAL_DISCOVERY_REQUIRED');
      state.initialAbsenceVerified=true;
      await save();
     }
    }
    if(op==='discover'){
     if(state.boundBoardId&&!boardId)return result('indeterminate',{reason:'BOARD_PROVISIONING_PENDING'});
     return result('confirmed',{projectId:scope.projectId,repository:target.repository,boardId:boardId||null});
    }
    if(op==='get_board'||op==='get_card'){
     guard(boardId,'BOARD_NOT_FOUND');const b=await fresh(boardId);
     if(op==='get_board')return result('confirmed',{board:safeBoard(b)});
     guard(nodeId(args.itemId),'INVALID_ITEM');const item=b.items.find(x=>x.id===args.itemId);guard(item,'ITEM_NOT_FOUND');
     const {id,kind,title,columnId,revision,number,body}=item;return result('confirmed',{item:{id,kind,title,columnId,revision,number,...(kind==='draft'?{body:body.replace(/\n\n<!-- portal-kanban-operation:[a-f0-9]{64} -->$/,'')}: {})}});
    }
    const opKey=hash(scope.actor+'\0'+scope.projectId+'\0'+scope.repository+'\0'+args.operationId),old=state.operations[opKey];
    if(op==='verify'){
     if(!old)return result('not_found');
     if(old.receipt)return {...old.receipt,historical:true};
     let proof=null;
     try{proof=await verifyPlan(old);}catch{
      return result('indeterminate',{operationId:args.operationId,historical:true,reason:'RECONCILIATION_READ_FAILED'});
     }
     if(proof&&!proof.partial){
      old.operationId=old.operationId||args.operationId;
      old.receipt=result('confirmed',{operationId:args.operationId,boardId:old.boardId||null,...proof,reconciled:true});
      await save();
      return {...old.receipt,historical:true};
     }
     return result('indeterminate',{operationId:args.operationId,historical:true,reason:'RECONCILIATION_REQUIRED'});
    }
    const fingerprint=hash({op,actor:scope.actor,projectId:scope.projectId,repository:scope.repository,args});
    if(old)guard(old.fingerprint===fingerprint,'OPERATION_ID_REUSED');
    if(old?.receipt)return {...old.receipt,replayed:true};
    // Resolve earlier ambiguous writes before blocking a new operation. This
    // prevents a completed add_issue with a lost response from poisoning the
    // repository journal forever, while unresolved or partial writes still block.
    for(const [pendingKey,pending] of Object.entries(state.operations)){
     if(pendingKey===opKey||pending.receipt)continue;
     let proof=null;
     try{proof=await verifyPlan(pending);}catch{
      return result('indeterminate',{operationId:args.operationId,reason:'RECONCILIATION_READ_FAILED'});
     }
     if(!proof||proof.partial)guard(false,'RECONCILIATION_REQUIRED');
     pending.receipt=result('confirmed',{
      ...(pending.operationId?{operationId:pending.operationId}:{}),
      boardId:pending.boardId||null,...proof,reconciled:true
     });
     await save();
    }
    // Existing UI uses the same board lock. All agent writes are performed after a fresh scope check.
    const run=async()=>{
     let b=boardId?await fresh(boardId):null;
     let entry=old;
     const finish=async(status,extra={})=>{entry.receipt=result(status,{operationId:args.operationId,boardId:b?.id||entry.boardId||null,...extra});await save();return entry.receipt;};
     if(entry){
      // Never repeat creation when the result is ambiguous and no board ID was returned.
      // If the ID was durably captured, only incomplete configuration/link steps may resume.
      if(entry.plan.kind==='ensure'&&entry.boardId&&!boardId){
       const i=await inventory(),candidate=i.all.find(x=>x.id===entry.boardId);
       guard(candidate?.title===entry.plan.title&&candidate.public===false&&candidate.closed===false&&candidate.repositories.length===0,'RECONCILIATION_REQUIRED');
       const bb=await readBoard(entry.boardId,target,{allowUnlinked:true});guard(bb?.id===entry.boardId&&bb.complete&&bb.items.length===0,'RECONCILIATION_REQUIRED');
       const names=[['A fazer','BLUE'],['Em execução','YELLOW'],['Concluído','GREEN']];
       if(!same(bb.columns.map(c=>[c.name,c.color]),names))await write('columns',{field:bb.fieldId,options:names.map(([name,color],i)=>({name,color,description:'',...(bb.columns[i]?.id?{id:bb.columns[i].id}:{})}))});
       const reread=await readBoard(entry.boardId,target,{allowUnlinked:true});guard(reread?.id===entry.boardId&&reread.complete&&reread.items.length===0&&same(reread.columns.map(c=>[c.name,c.color]),names),'COLUMNS_UNCONFIRMED');
       const again=await inventory();guard(!again.linked&&again.all.some(x=>x.id===entry.boardId&&x.repositories.length===0&&x.title===entry.plan.title),'RECONCILIATION_REQUIRED');
       await write('link',{project:entry.boardId,repository:target.repoId});
      }
      const proof=await verifyPlan(entry);
      if(proof&&!proof.partial)return finish('confirmed',{...proof,reconciled:true});
      // A draft's unique marker is proof of identity; only the missing status step may resume.
      if(proof?.partial&&entry.plan.kind==='draft'){
       const bb=await fresh(entry.boardId),item=bb.items.find(i=>i.id===proof.itemId);
       guard(item&&item.columnId===null&&bb.columns.some(c=>c.id===entry.plan.columnId),'RECONCILIATION_REQUIRED');
       await write('move',{project:bb.id,item:item.id,field:bb.fieldId,option:entry.plan.columnId});
       const p=await verifyPlan(entry);if(p&&!p.partial)return finish('confirmed',{...p,reconciled:true});
      }
      return result('indeterminate',{operationId:args.operationId,reason:'RECONCILIATION_REQUIRED'});
     }
     let plan,apply;
     if(op==='ensure_board'){
      if(b){state.operations[opKey]=entry={fingerprint,boardId:b.id,plan:{kind:'existing'},receipt:null};await save();return finish('already_present');}
      // Do not adopt a homonym or an unrelated/closed board. Stable repo-specific title.
      const title='Kanban '+target.repository.split('/')[1];guard(title.length<=100,'TITLE_TOO_LONG');
      guard(!inv.all.some(x=>x.title.toLowerCase()===title.toLowerCase()),'BOARD_TITLE_CONFLICT');
      plan={kind:'ensure',title};apply=async()=>{
       const made=await write('create_board',{ownerId:target.ownerId,title});guard(nodeId(made?.id)&&made.public===false&&made.title===title,'CREATE_UNCONFIRMED');
       entry.boardId=made.id;state.boundBoardId=made.id;await save();
       const captured=await inventory();
       guard(!captured.linked&&captured.all.some(x=>x.id===made.id&&x.public===false&&x.closed===false&&x.title===title&&x.repositories.length===0),'RECONCILIATION_REQUIRED');
       const bb=await readBoard(made.id,target,{allowUnlinked:true});
       guard(bb?.complete&&bb.id===made.id&&bb.items.length===0,'NEW_BOARD_NOT_EMPTY');
       const names=[['A fazer','BLUE'],['Em execução','YELLOW'],['Concluído','GREEN']];
       await write('columns',{field:bb.fieldId,options:names.map(([name,color],i)=>({name,color,description:'',...(bb.columns[i]?.id?{id:bb.columns[i].id}:{})}))});
       const reread=await readBoard(made.id,target,{allowUnlinked:true});guard(reread?.id===made.id&&reread.complete&&reread.items.length===0&&same(reread.columns.map(c=>[c.name,c.color]),names),'COLUMNS_UNCONFIRMED');
       const again=await inventory();guard(!again.linked&&again.all.some(x=>x.id===made.id&&x.repositories.length===0&&x.title===title),'RECONCILIATION_REQUIRED');
       await write('link',{project:made.id,repository:target.repoId});
      };
     }else{
      guard(b,'BOARD_NOT_FOUND');
      const item=args.itemId&&b.items.find(i=>i.id===args.itemId);
      const col=id=>b.columns.some(c=>c.id===id);
      if(op==='add_issue'){
       guard(Number.isSafeInteger(args.issueNumber)&&args.issueNumber>0&&args.issueNumber<=2147483647,'INVALID_ISSUE');const issue=await readIssue(target,args.issueNumber);
       guard(issue?.repositoryId===target.repoId&&nodeId(issue.id),'ISSUE_FORBIDDEN');
       const present=b.items.filter(i=>i.contentId===issue.id);guard(present.length<=1,'DUPLICATE_ISSUE');
       plan={kind:'issue',contentId:issue.id};apply=()=>present.length?Promise.resolve():write('add_issue',{project:b.id,contentId:issue.id});
      }else if(op==='create_draft'){
       guard(validText(args.title,150,true)&&!/^\s*(?:https?:\/\/|www\.)/i.test(args.title)&&validText(args.body,18000)&&col(args.columnId),'INVALID_DRAFT');
       guard(!args.body.includes('<!-- portal-kanban-operation:'),'INVALID_DRAFT');
       const marker=hash(opKey),body=bodyWithMarker(args.body,marker);
       plan={kind:'draft',marker,contentHash:hash({title:args.title,body}),columnId:args.columnId};
       apply=async()=>{const x=await write('create_draft',{project:b.id,title:args.title,body});guard(nodeId(x?.id),'DRAFT_UNCONFIRMED');const after=await fresh(b.id);guard(after.items.some(i=>i.id===x.id&&i.kind==='draft'&&i.body===body),'DRAFT_UNCONFIRMED');await write('move',{project:b.id,item:x.id,field:b.fieldId,option:args.columnId});};
      }else if(op==='edit_draft'){
       guard(item?.kind==='draft'&&nodeId(item.contentId)&&item.revision===args.expectedRevision&&validText(args.title,150,true)&&validText(args.body,18000),'DRAFT_CONFLICT');
       guard(!args.body.includes('<!-- portal-kanban-operation:'),'INVALID_DRAFT');
       plan={kind:'edit',itemId:item.id,contentHash:hash({title:args.title,body:args.body})};apply=()=>write('edit_draft',{draftIssueId:item.contentId,title:args.title,body:args.body});
      }else if(op==='move'||op==='reorder'){
       guard(item&&item.columnId===args.expectedColumnId,'ITEM_CONFLICT');
       if(op==='move'){guard(col(args.columnId),'COLUMN_NOT_FOUND');plan={kind:'move',itemId:item.id,columnId:args.columnId};apply=()=>item.columnId===args.columnId?Promise.resolve():write('move',{project:b.id,item:item.id,field:b.fieldId,option:args.columnId});}
       else{const anchor=args.afterItemId&&b.items.find(i=>i.id===args.afterItemId);guard(args.afterItemId===null||anchor&&anchor.id!==item.id&&anchor.columnId===item.columnId,'ANCHOR_INVALID');plan={kind:'reorder',itemId:item.id,columnId:item.columnId,afterItemId:args.afterItemId};apply=()=>write('reorder',{project:b.id,item:item.id,after:args.afterItemId});}
      }else if(op==='configure_columns'){
       guard(args.expectedRevision===revision(b)&&Array.isArray(args.columns)&&args.columns.length>=1&&args.columns.length<=20,'COLUMNS_CONFLICT');
       const ids=new Set(),names=new Set(),current=new Map(options(b).map(c=>[c.id,c]));
       const wanted=args.columns.map(c=>{guard(c&&typeof c==='object'&&Object.keys(c).every(k=>['id','name','color','description'].includes(k))&&validText(c.name,40,true)&&c.name===c.name.trim()&&colors.has(c.color),'INVALID_COLUMN');const key=c.name.toLowerCase();guard(!names.has(key),'DUPLICATE_COLUMN');names.add(key);if(c.id){guard(current.has(c.id)&&!ids.has(c.id),'UNKNOWN_COLUMN');ids.add(c.id);}guard(c.description===undefined||validText(c.description,200),'INVALID_DESCRIPTION');return { ...(c.id?{id:c.id}:{}),name:c.name,color:c.color,description:c.description??current.get(c.id)?.description??''};});
       // No column deletion through agent channel in this release.
       guard([...current.keys()].every(id=>ids.has(id)),'COLUMN_REMOVAL_FORBIDDEN');
       plan={kind:'columns',columnProof:wanted.map(c=>({existingId:!!c.id,hash:hash({...c,id:c.id||null})}))};apply=()=>write('columns',{field:b.fieldId,options:wanted});
      }else throw Object.assign(Error('OPERATION_FORBIDDEN'),{guard:true,code:'OPERATION_FORBIDDEN'});
     }
     entry={operationId:args.operationId,fingerprint,boardId:b?.id||null,plan,receipt:null};state.operations[opKey]=entry;await save();
     try{
      await apply();
      const proof=await verifyPlan(entry);
      if(proof&&!proof.partial)return finish('confirmed',proof);
      return result('indeterminate',{operationId:args.operationId,reason:'RECONCILIATION_REQUIRED'});
     }catch{
      // The upstream may have committed before its response was lost. Read
      // the exact operation plan again before returning an indeterminate result.
      try{
       const proof=await verifyPlan(entry);
       if(proof&&!proof.partial)return finish('confirmed',{...proof,reconciled:true});
      }catch{}
      return result('indeterminate',{operationId:args.operationId,reason:'RECONCILIATION_REQUIRED'});
     }
    };
    return boardId?withLock(boardId,run):run();
   }));
  }catch(e){return result(e?.guard?'conflict':'indeterminate',{reason:e?.guard?e.code:'KANBAN_OPERATION_FAILED'});}
 }
 return {dispatch};
}
