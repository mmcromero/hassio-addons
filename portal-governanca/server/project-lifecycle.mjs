// Canonical .portal-governanca.json v1 additive lifecycle extension.
// Read each dimension independently; invalid data is explicit, not a hidden fallback.
const products=new Set(["development","homologation","operation","paused","discontinued","finished","cancelled","unknown"]);
const phases=new Set(["development","testing","homologation","maintenance","paused","complete","unknown"]);
const bounded=(v,n)=>typeof v==="string"&&v.trim().length>0&&v.trim().length<=n;
const optional=(v,n)=>v===null||v===undefined||v===""||bounded(v,n);
const plain=v=>v&&typeof v==="object"&&!Array.isArray(v);
const safeUrl=v=>{if(!bounded(v,500))return false;try{const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password;}catch{return false;}};
function dimension(value,states,now){
 if(value===undefined||value===null)return null;
 if(!plain(value)||!states.has(value.state)||!bounded(value.summary,2000)||!bounded(value.responsible,80)||!safeUrl(value.sourceUrl)||!bounded(value.observedAt,40)||!Number.isFinite(Date.parse(value.observedAt))||Date.parse(value.observedAt)>now+300000||!optional(value.environment,80)||!optional(value.version,64)||(value.state==="operation"&&!bounded(value.environment,80)))return {invalid:true};
 return {state:value.state,summary:value.summary.trim(),sourceUrl:value.sourceUrl,observedAt:value.observedAt,responsible:value.responsible.trim(),environment:value.environment?.trim()||null,version:value.version?.trim()||null};
}
export function normalizeProjectLifecycle(value,now=Date.now()){
 if(value===undefined||value===null)return null;
 if(!plain(value))return {product:{invalid:true},delivery:{invalid:true}};
 return {product:dimension(value.product,products,now),delivery:dimension(value.delivery,phases,now)};
}
export function isLifecycleValid(value){
 return Boolean(value&&(!value.product?.invalid)&&(!value.delivery?.invalid)&&(value.product||value.delivery));
}
// One canonical marker per project; any second declared lifecycle means conflict
// rather than choosing by repository order, age or arbitrary branch activity.
export function selectLifecycleRepository(repositories){
 const declared=repositories.filter(item=>item.lifecycle!==null&&item.lifecycle!==undefined);
 return declared.length===1?declared[0]:declared.length===0&&repositories.length===1?repositories[0]:null;
}
export function makeLifecyclePatch(previous,input,now=Date.now()){
 const original=normalizeProjectLifecycle(previous,now);
 if(original&&(original.product?.invalid||original.delivery?.invalid))throw Object.assign(new Error("JSON de ciclo de vida inválido: corrija o marcador no Git antes de registrar uma decisão."),{status:409,code:"INVALID_CANONICAL_LIFECYCLE"});
 if(["finished","cancelled"].includes(original?.product?.state))throw Object.assign(new Error("Projeto encerrado ou cancelado no JSON."),{status:409,code:"PROJECT_ALREADY_TERMINAL"});
 if(!input.productStatus&&!input.deliveryPhase)throw Object.assign(new Error("Informe estado ou fase."),{status:400,code:"INVALID_PROJECT_LIFECYCLE"});
 const evidence={summary:input.summary,sourceUrl:input.sourceUrl,observedAt:input.observedAt,responsible:input.responsible,environment:input.environment||null,version:input.version||null};
 const result={product:input.productStatus?{state:input.productStatus,...evidence}:original?.product||null,delivery:input.deliveryPhase?{state:input.deliveryPhase,...evidence}:original?.delivery||null};
 const normalized=normalizeProjectLifecycle(result,now);
 if(!isLifecycleValid(normalized)||(["paused","discontinued","cancelled","finished"].includes(normalized.product?.state)&&!["paused","complete"].includes(normalized.delivery?.state)))throw Object.assign(new Error("Estado, fase ou evidência inválidos."),{status:400,code:"INVALID_PROJECT_LIFECYCLE"});
 return normalized;
}
