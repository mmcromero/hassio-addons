import {useRef,useState} from 'react';

type Entry={sourceKey:string;name:string;sku:string;png:string;sha256:string};
type Batch={format:'artesao-photo-batch-v1';entries:Entry[]};
type Preview={receipt:string;ready:number;applied:number;rows:{name:string;sku:string;status:'ready'|'already_has_photo'|'not_found'|'different_product'}[]};
const labels={ready:'Pronta para anexar',already_has_photo:'Já tem foto: preservada',not_found:'Produto não encontrado',different_product:'Vínculo não confere'};
const maxBytes=12*1024*1024;
const chunkLimit=820000;
function chunks(entries:Entry[]){
 const batches:Entry[][]=[];let current:Entry[]=[],size=128;
 const keys=new Set<string>();
 for(const entry of entries){
  if(!entry||typeof entry.sourceKey!=='string'||keys.has(entry.sourceKey))throw Error('O lote tem vínculo inválido ou repetido.');
  keys.add(entry.sourceKey);
  const bytes=new TextEncoder().encode(JSON.stringify(entry)).length+1;
  if(bytes>chunkLimit-128)throw Error('Uma foto excede o limite para envio.');
  if(size+bytes>chunkLimit){batches.push(current);current=[];size=128;}
  current.push(entry);size+=bytes;
 }
 if(current.length)batches.push(current);
 return batches;
}
export default function ProductPhotoBatch({disabled,onApplied}:{disabled:boolean;onApplied:()=>Promise<void>}){
 const dialog=useRef<HTMLDialogElement>(null),lock=useRef(false);
 const [busy,setBusy]=useState(false),[prepared,setPrepared]=useState<{batch:Batch;preview:Preview}[]>([]),[error,setError]=useState(''),[report,setReport]=useState('');
 async function send(input:Batch,receipt?:string){
  const response=await fetch(new URL('api/records/products/photos',document.baseURI),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...input,confirm:!!receipt,...(receipt?{receipt}:{})}),signal:AbortSignal.timeout(90000)});
  const data=await response.json();if(!response.ok)throw Error(data.message||'Não foi possível conferir o lote.');
  return data as Preview;
 }
 async function openFile(file?:File){
  if(!file||lock.current)return;
  lock.current=true;setBusy(true);setError('');setReport('');setPrepared([]);
  try{
   if(!file.size||file.size>maxBytes)throw Error('Escolha um arquivo de lote de até 12 MB.');
   let data:Batch;try{data=JSON.parse(await file.text());}catch{throw Error('O arquivo não é um JSON de fotos válido.');}
   if(data?.format!=='artesao-photo-batch-v1'||!Array.isArray(data.entries)||data.entries.length===0||data.entries.length>50)throw Error('Use um lote preparado com até 50 fotos.');
   const result:{batch:Batch;preview:Preview}[]=[];
   for(const entries of chunks(data.entries)){const batch:Batch={format:data.format,entries};result.push({batch,preview:await send(batch)});}
   setPrepared(result);
  }catch(e){setError(e instanceof Error?e.message:'Não foi possível ler o lote.');}
  finally{lock.current=false;setBusy(false);}
 }
 const totals={ready:prepared.reduce((n,x)=>n+x.preview.ready,0),rows:prepared.flatMap(x=>x.preview.rows)};
 async function confirm(){
  if(lock.current||!totals.ready)return;
  lock.current=true;setBusy(true);setError('');
  let applied=0;
  try{
   for(const {batch,preview} of prepared){if(preview.ready)applied+=(await send(batch,preview.receipt)).applied;}
   setReport(`${applied} foto(s) anexada(s). Preços e demais dados foram preservados.`);
   await onApplied();
  }catch(e){
   if(applied){setReport(`${applied} foto(s) já confirmada(s) antes da interrupção.`);await onApplied().catch(()=>{});}
   setError(e instanceof Error?e.message:'Não foi possível confirmar o restante. Gere outra prévia para conferir antes de tentar novamente.');
  }  finally{setPrepared([]);lock.current=false;setBusy(false);}
 }
 return <>
  <button type="button" disabled={disabled||busy} onClick={()=>{setError('');setReport('');setPrepared([]);dialog.current?.showModal();}}>Anexar fotos em lote</button>
  <dialog ref={dialog} onCancel={e=>{if(lock.current)e.preventDefault();}} aria-labelledby="product-photo-batch-title" style={{width:'min(92vw,650px)',maxHeight:'90vh',overflow:'auto'}}>
   <h2 id="product-photo-batch-title">Anexar fotos em lote</h2>
   <p>Preenche fotos de produtos próprios já cadastrados, sem substituir fotos ou alterar preços, estoque ou visibilidade.</p>
   <label>Arquivo do lote <input type="file" accept=".json,application/json" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value='';void openFile(file);}}/></label>
   {busy&&<p role="status">Conferindo fotos e vínculos…</p>}
   {error&&<p role="alert">{error}</p>}
   {report&&<p role="status">{report}</p>}
   {totals.rows.length>0&&<><p role="status">{totals.ready} de {totals.rows.length} fotos prontas para anexar.</p><ul>{totals.rows.map((r,i)=><li key={i}>{r.name}{r.sku?` (${r.sku})`:''}: {labels[r.status]}</li>)}</ul></>}
   <button type="button" disabled={busy||!totals.ready} onClick={()=>void confirm()}>Aplicar fotos conferidas</button>{' '}
   <button type="button" disabled={busy} onClick={()=>dialog.current?.close()}>Fechar</button>
  </dialog>
 </>;
}
