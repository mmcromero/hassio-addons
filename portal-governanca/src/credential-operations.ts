type Row = Record<string, unknown>;
const namePattern = /^[a-zA-Z0-9_.:-]{1,80}$/;
const leasePattern = /^[a-f0-9]{32}$/;
const policy = ['register_consumer','authorize_consumer','suspend_consumer'];
const mutation = ['issue','renew','rotate'];
const metadata = new Set(['contracts','leases','events','next_after','next_before','id','contract','project','service','consumer','audience','ttl','scope','role','state','lease_id','phase','issued_at','expires_at','credential_id','consumer_confirmed','event','action','at','timestamp','seq','status','reason','operation_id']);
const row = (v: unknown): Row => v !== null && typeof v === 'object' && !Array.isArray(v) ? v as Row : {};
const name = (v:unknown) => typeof v === 'string' && namePattern.test(v) ? v : '';
const lease = (v:unknown) => typeof v === 'string' && leasePattern.test(v) ? v : '';
export function publicMetadata(v:unknown, depth=0):unknown {
  if (depth > 5) return null;
  if (Array.isArray(v)) return v.slice(0,100).map(x=>publicMetadata(x,depth+1));
  if (v===null || typeof v==='boolean' || typeof v==='number') return v;
  if (typeof v==='string') return v.slice(0,256);
  return Object.fromEntries(Object.entries(row(v)).filter(([k])=>metadata.has(k)).map(([k,x])=>[k,publicMetadata(x,depth+1)]));
}
export function operationFields(op:string):Record<string,boolean> {
  return {contract:op!=='contracts',project:op==='register_consumer',lease_id:!['contracts','leases','issue','lookup',...policy].includes(op),operation_id:[...mutation,'lookup'].includes(op)};
}
export function requestKey(op:string, contract:string, id:string):string {
  return JSON.stringify([op,contract,op==='issue'?'':id]);
}
export function mountCredentialOperations(form:HTMLFormElement, run:(request:Record<string,string>)=>Promise<unknown>) {
  const input=(key:string)=>form.elements.namedItem(key) as HTMLInputElement;
  const op=form.elements.namedItem('operation') as HTMLSelectElement;
  const contract=input('contract'), project=input('project'), lid=input('lease_id'), oid=input('operation_id');
  const submit=form.querySelector<HTMLButtonElement>('button[type=submit]')!;
  const output=form.querySelector<HTMLOutputElement>('[data-credential-result]')!;
  const info=form.querySelector<HTMLElement>('[data-credential-contract-info]')!;
  const page=form.querySelector<HTMLButtonElement>('[data-credential-next]')!;
  const contracts=form.querySelector<HTMLDataListElement>('#credential-contract-options')!;
  const leases=form.querySelector<HTMLDataListElement>('#credential-lease-options')!;
  const known=new Map<string,Row>();
  const pending=new Map<string,string>();
  let cursor='', cursorContext='', next=false, busy=false, lastContract='', lastKey='';
  const add=(list:HTMLDataListElement,value:string,label:string)=>{
    if(Array.from(list.options).some(x=>x.value===value))return;
    const option=document.createElement('option');option.value=value;option.label=label;list.append(option);
  };
  const context=()=>JSON.stringify([op.value,op.value==='contracts'?'':contract.value.trim()]);
  function update(){
    const cid=contract.value.trim(), selected=known.get(cid);
    if(cid!==lastContract){lid.value='';leases.replaceChildren();lastContract=cid;}
    if(selected&&name(selected.project))project.value=name(selected.project);
    info.textContent=selected?JSON.stringify(publicMetadata(selected)):'';
    const option=Array.from(op.options).find(x=>x.value==='leases')!;
    option.disabled=!selected||!['owner','maintenance'].includes(String(selected.role));
    if(op.value==='leases'&&option.disabled)op.value='contracts';
    const key=requestKey(op.value,cid,lid.value.trim());
    if(key!==lastKey){oid.value=mutation.includes(op.value)?pending.get(key)??'':'';lastKey=key;}
    const fields=operationFields(op.value);
    for(const label of form.querySelectorAll<HTMLElement>('[data-operation-field]')){
      const field=label.dataset.operationField!, el=label.querySelector('input')!;
      label.hidden=!fields[field];el.disabled=busy||!fields[field];el.required=fields[field]&&(field!=='operation_id'||op.value==='lookup');
    }
    if(cursorContext!==context()){cursor='';next=false;}
    page.hidden=!cursor;page.disabled=busy;submit.disabled=busy;
  }
  op.addEventListener('change',update);contract.addEventListener('input',update);lid.addEventListener('input',update);
  page.addEventListener('click',()=>{if(!busy&&cursor&&cursorContext===context()){next=true;form.requestSubmit();next=false;}});
  update();
  form.addEventListener('submit',async e=>{
    e.preventDefault();if(busy)return;
    const operation=op.value, cid=contract.value.trim(), id=lid.value.trim(), key=requestKey(operation,cid,id), ctx=context();
    const request:Record<string,string>={operation,reauth:input('reauth').value};input('reauth').value='';
    if(operation!=='contracts')request.contract=cid;
    if(operation==='register_consumer')request.project=project.value.trim();
    if(operationFields(operation).lease_id)request.lease_id=id;
    if(mutation.includes(operation)){
      request.operation_id=pending.get(key)||oid.value||crypto.randomUUID().replaceAll('-','');
      pending.set(key,request.operation_id);oid.value=request.operation_id;
    }else if(operation==='lookup')request.operation_id=oid.value;
    const continuation=next&&cursor&&ctx===cursorContext;
    if(continuation)request[operation==='contracts'?'after':'before']=cursor;
    busy=true;op.disabled=true;input('reauth').disabled=true;update();output.textContent='Processando…';
    try {
      const result=row(await run(request));
      if(operation==='contracts'&&Array.isArray(result.contracts)){
        if(!continuation){known.clear();contracts.replaceChildren();}
        for(const raw of result.contracts){const item=row(raw), value=name(item.id);if(!value)continue;known.set(value,item);add(contracts,value,[item.service,item.consumer,item.state].map(x=>String(x??'')).join(' · '));}
        cursor=name(result.next_after);cursorContext=ctx;
      }else if(operation==='leases'&&Array.isArray(result.leases)){
        if(!continuation)leases.replaceChildren();
        for(const raw of result.leases){const item=row(raw),value=lease(item.lease_id);if(value)add(leases,value,String(item.phase??''));}
        cursor=lease(result.next_before);cursorContext=ctx;
      }
      if(mutation.includes(operation)){pending.delete(key);oid.value='';}
      if(lease(result.lease_id)&&!['contracts','leases'].includes(operation)){lid.value=lease(result.lease_id);add(leases,lid.value,String(result.phase??''));}
      output.textContent=JSON.stringify(publicMetadata(result));
    } catch {
      output.textContent='Operação recusada ou indeterminada. Preserve o ID para consultar o estado.'+(request.operation_id?' ID: '+request.operation_id:'');
    } finally {busy=false;op.disabled=false;input('reauth').disabled=false;update();}
  });
}
