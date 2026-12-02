import {createHash,randomBytes,timingSafeEqual} from 'node:crypto';

// AD-MCP-001: núcleo restrito da POC. Sem rotas, cookies ou credenciais do HA.
// O gateway deve fornecer a identidade da sessão autenticada e o consentimento.
export const scope='catalogo:cadastro';
export type Principal={userId:string;tenantId:string};
export type Client={id:string;redirect:string};
type Authorization={clientId:string;redirect:string;resource:string;state:string;challenge:string;challengeMethod:string;responseType:string;scope:string};
type Pending={auth:Authorization;principal:Principal;browserBinding:string;expires:number};
type Code={auth:Authorization;principal:Principal;expires:number};
type Grant={principal:Principal;clientId:string;expires:number};
const opaque=/^[A-Za-z0-9_-]{43}$/;
const verifier=/^[A-Za-z0-9._~-]{43,128}$/;
const hash=(s:string)=>createHash('sha256').update(s).digest('hex');
const nonce=()=>randomBytes(32).toString('base64url');
const same=(a:string,b:string)=>{const x=Buffer.from(a),y=Buffer.from(b);return x.length===y.length&&timingSafeEqual(x,y);};
const identity=(a:Principal,b:Principal)=>a.userId===b.userId&&a.tenantId===b.tenantId;
const deny=():never=>{throw new Error('invalid_grant');};

/** Clientes aprovados por configuração; não resolve URLs de cliente arbitrárias.
 * A rota deve validar a sessão, CSRF e origem antes de chamar consent().
 * elegibilidade deve verificar conta ativa, tenant, módulos, termos e licença.
 * Estado em memória somente para POC; reinício invalida todas as autorizações.
 */
export class McpOAuth {
 private pending=new Map<string,Pending>();
 private codes=new Map<string,Code>();
 private grants=new Map<string,Grant>();
 private readonly clients:ReadonlyArray<Client>;
 readonly resource:string;
 constructor(resource:string,clients:ReadonlyArray<Client>,private eligible:(p:Principal)=>boolean,private now:()=>number=Date.now){
  const url=new URL(resource);if(url.protocol!=='https:'||url.username||url.password||url.search||url.hash)throw Error('invalid_resource');
  this.resource=url.href;this.clients=clients.map(c=>({...c}));
  if(!this.clients.length||this.clients.some(c=>{const u=new URL(c.redirect);return !c.id||u.protocol!=='https:'||!!u.username||!!u.password||!!u.hash||!!u.search;}))throw Error('invalid_client');
 }
 private put<T extends {expires:number}>(map:Map<string,T>,value:T){
  for(const [k,v] of map)if(v.expires<=this.now())map.delete(k);
  if(map.size>=128)throw Error('temporarily_unavailable');
  const secret=nonce();map.set(hash(secret),value);return secret;
 }
 private take<T extends {expires:number}>(map:Map<string,T>,key:string):T{
  if(!opaque.test(key))return deny();const h=hash(key),v=map.get(h);map.delete(h);if(!v||v.expires<=this.now())return deny();return v;
 }
 begin(auth:Authorization,principal:Principal,browserBinding:string){
  if(!this.clients.some(c=>c.id===auth.clientId&&c.redirect===auth.redirect)||auth.resource!==this.resource||auth.responseType!=='code'||auth.scope!==scope||auth.challengeMethod!=='S256'||!opaque.test(auth.challenge)||!auth.state||auth.state.length>1024||!browserBinding||!this.eligible(principal))return deny();
  return this.put(this.pending,{auth:{...auth},principal:{...principal},browserBinding:hash(browserBinding),expires:this.now()+300000});
 }
 consent(form:string,principal:Principal,browserBinding:string,approved:boolean){
  const p=this.take(this.pending,form);
  if(approved!==true||!identity(p.principal,principal)||!same(p.browserBinding,hash(browserBinding))||!this.eligible(principal))return deny();
  const code=this.put(this.codes,{auth:p.auth,principal:p.principal,expires:this.now()+60000});
  return {code,state:p.auth.state,redirect:p.auth.redirect};
 }
 decline(form:string,principal:Principal,browserBinding:string){
  const p=this.take(this.pending,form);
  if(!identity(p.principal,principal)||!same(p.browserBinding,hash(browserBinding))||!this.eligible(principal))return deny();
  return {error:'access_denied' as const,state:p.auth.state,redirect:p.auth.redirect};
 }
 exchange(input:{code:string;clientId:string;redirect:string;resource:string;verifier:string}){
  if(input.resource!==this.resource||!verifier.test(input.verifier))return deny();
  const c=this.take(this.codes,input.code);
  const challenge=createHash('sha256').update(input.verifier).digest('base64url');
  if(input.clientId!==c.auth.clientId||input.redirect!==c.auth.redirect||!same(challenge,c.auth.challenge)||!this.eligible(c.principal))return deny();
  const access_token=this.put(this.grants,{principal:c.principal,clientId:c.auth.clientId,expires:this.now()+3600000});
  return {access_token,token_type:'Bearer',expires_in:3600,scope};
 }
 resolve(token:string):Principal{
  if(!opaque.test(token))return deny();const key=hash(token),g=this.grants.get(key);
  if(!g||g.expires<=this.now()||!this.eligible(g.principal)){this.grants.delete(key);return deny();}
  return {...g.principal};
 }
 revoke(principal:Principal){
  for(const [k,v] of this.pending)if(identity(v.principal,principal))this.pending.delete(k);
  for(const [k,v] of this.codes)if(identity(v.principal,principal))this.codes.delete(k);
  for(const [k,v] of this.grants)if(identity(v.principal,principal))this.grants.delete(k);
 }
}
