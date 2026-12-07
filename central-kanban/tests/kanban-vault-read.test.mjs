import {expect, it} from 'vitest';
import {allowedVaultReadMethod, createVaultReadKanban, vaultReadEnabled} from '../server/kanban-vault-read.mjs';

const target = {projectId:'fixture',repository:'mmcromero/fixture'};
const auth = {audience:'central-kanban-fixture',projectId:'fixture',repository:target.repository,boardId:'PVT_FIXTURE',
  repositoryRead:{profile:'a'.repeat(32),scope:['contents:read']},
  projects:{profile:'b'.repeat(32),scope:['project','repo']}};
const readResult = structuredClone(auth);
const shared = {source:'shared-v1',app:'central-kanban-fixture',projectId:target.projectId,repository:target.repository,
  boardId:auth.boardId,repositoryRead:'github-repo-read',projects:'github-projects-read',serverFingerprint:'c'.repeat(64)};
const connection = nodes => ({nodes,pageInfo:{hasNextPage:false,endCursor:null}});
const fixture = async ({settings=readResult, refuse=false, linked=true, projectsFailure=null, onRead=async()=>{}, sharedReader, providerHeaders}={}) => {
  const reads=[], requests=[];
  const client = await createVaultReadKanban({
    target,load:async()=>({settings}),
    ...(sharedReader && {makeSharedReader:({app,serverFingerprint})=>{
      expect(app).toBe(shared.app);
      expect(serverFingerprint).toBe(shared.serverFingerprint);
      return {read:async name=>{reads.push(name);return sharedReader(name);}};
    }}),
    makeProvider:({profile,audience})=>async()=>{
      expect(audience).toBe(auth.audience);
      reads.push(profile);
      await onRead(profile);
      if(refuse && profile===auth.projects.profile) throw Error('sensitive detail not to surface');
      return profile===auth.projects.profile?'synthetic-project':'synthetic-repo';
    },
    fetchImpl:async(url,init)=>{
      requests.push([url.pathname,init.method]);
      expect(url.origin).toBe('https://api.github.com');
      expect(init.redirect).toBe('error');
      if(init.method==='GET'){
        expect(init.headers.Authorization).toBe(providerHeaders?.repository() ?? 'Bearer synthetic-repo');
        if(url.pathname.includes('/contents/')) return Response.json({type:'file',content:Buffer.from(JSON.stringify({
          schema_version:1,project:{id:'fixture',name:'Fixture',domain:'teste',description:'teste'}
        })).toString('base64')});
        expect(url.pathname).toBe('/repos/mmcromero/fixture');
        return Response.json({full_name:target.repository,node_id:'R_FIXTURE',default_branch:'main',owner:{login:'mmcromero'}});
      }
      expect(init.headers.Authorization).toBe(providerHeaders?.projects() ?? 'Bearer synthetic-project');
      const {query,variables}=JSON.parse(init.body);
      expect(query.startsWith('query')).toBe(true);
      if(query.includes('projectsV2(first:50') && projectsFailure) {
        if (projectsFailure === 'network') throw Error('synthetic-project');
        if (projectsFailure === 'nodata') return Response.json({errors:[{message:'synthetic-project'}]});
        return Response.json({message:'synthetic-project'}, {status:projectsFailure});
      }
      if(query.includes('projectsV2(first:50')) return Response.json({data:{user:{projectsV2:connection([{
        id:auth.boardId,title:'Fixture',url:'https://github.com/users/mmcromero/projects/9',number:9,
        repositories:connection([{id:linked?'R_FIXTURE':'R_OUT',nameWithOwner:linked?target.repository:'mmcromero/outro'}])
      },{id:'PVT_OTHER',title:'Outro',url:'https://github.com/users/mmcromero/projects/10',number:10,
        repositories:connection([{id:'R_FIXTURE',nameWithOwner:target.repository}])}])}}});
      expect(variables.id).toBe(auth.boardId);
      if(query.includes('fields(first:50')) return Response.json({data:{node:{fields:{nodes:[{
        id:'F_STATUS',name:'Status',options:[{id:'todo',name:'A fazer',color:'GRAY'}]
      }]}}}});
      if(query.includes('items(first:100')) return Response.json({data:{node:{items:connection([
        {id:'I_OK',content:{__typename:'Issue',number:1,title:'Card do alvo',url:'https://github.com/mmcromero/fixture/issues/1'},fieldValueByName:{optionId:'todo'}},
        {id:'I_OUT',content:{__typename:'Issue',number:2,title:'Card de fora',url:'https://github.com/mmcromero/outro/issues/2'},fieldValueByName:{optionId:'todo'}}
      ])}}});
      throw new Error('unexpected request');
    }
  });
  return {client,reads,requests};
};
it('carrega só o quadro autorizado com os dois perfis por chamada',async()=>{
  const {client,reads,requests}=await fixture();
  const result=await client.getBoard({projectId:target.projectId});
  expect(result.boards.map(x=>x.id)).toEqual([auth.boardId]);
  expect(result.board.items.map(x=>x.id)).toEqual(['I_OK']);
  expect(JSON.stringify(result)).not.toContain('synthetic-');
  expect(reads).toEqual([auth.repositoryRead.profile,auth.projects.profile]);
  expect(requests.some(x=>x[1]==='GET')).toBe(true);
  expect(requests.some(x=>x[1]==='POST')).toBe(true);
  await client.getBoard({projectId:target.projectId});
  expect(reads).toHaveLength(4);
});
it('não usa credencial fora do alvo ou board configurado',async()=>{
  const {client,reads}=await fixture();
  await expect(client.getBoard({projectId:'outro'})).rejects.toMatchObject({status:403});
  await expect(client.getBoard({projectId:'fixture',boardId:'PVT_OTHER'})).rejects.toMatchObject({status:403});
  expect(reads).toEqual([]);
});
it('não usa GitHub quando um perfil falha e não repassa o erro do cofre',async()=>{
  const {client,requests}=await fixture({refuse:true});
  await expect(client.getBoard({projectId:'fixture'})).rejects.toMatchObject({code:'KANBAN_VAULT_CREDENTIAL_UNAVAILABLE',status:503});
  expect(requests).toEqual([]);
});
it('não serve quadro cuja associação com o repositório não foi confirmada',async()=>{
  const {client}=await fixture({linked:false});
  await expect(client.getBoard({projectId:'fixture'})).rejects.toMatchObject({code:'KANBAN_BOARD_NOT_LINKED',status:404});
});
it('rejeita vínculo diferente, perfil duplicado e configuração mista',async()=>{
  await expect(fixture({settings:{...auth,repository:'mmcromero/outro'}})).rejects.toMatchObject({code:'KANBAN_VAULT_BINDING_INVALID'});
  await expect(fixture({settings:{...auth,projects:{...auth.repositoryRead}}})).rejects.toMatchObject({code:'KANBAN_VAULT_BINDING_INVALID'});
  expect(vaultReadEnabled({},[target])).toBe(false);
  expect(vaultReadEnabled({vault_read_enabled:true},[target])).toBe(true);
  for(const key of ['github_read_token','github_projects_token','kanban_mcp_enabled','event_sync_enabled','credential_admin_enabled']){
    expect(()=>vaultReadEnabled({vault_read_enabled:true,[key]:true},[target])).toThrow();
  }
  expect(()=>vaultReadEnabled({vault_read_enabled:true},[target,target])).toThrow();
  expect(['GET','HEAD','POST','PUT','PATCH','DELETE'].filter(allowedVaultReadMethod)).toEqual(['GET','HEAD']);
});

it.each([
  [401, 'GITHUB_PROJECTS_HTTP_401', 401],
  [403, 'GITHUB_PROJECTS_HTTP_403', 403],
  [502, 'KANBAN_ASSOCIATION_INDETERMINATE', 502],
  ['nodata', 'KANBAN_ASSOCIATION_INDETERMINATE', 502],
  ['network', 'GITHUB_PROJECTS_NETWORK_ERROR', 503],
])('classifica falha GitHub %s sem dizer que o quadro é de outro projeto', async (projectsFailure, code, status) => {
  const {client}=await fixture({projectsFailure});
  const error=await client.getBoard({projectId:'fixture'}).catch(value=>value);
  expect(error).toMatchObject({code,status});
  expect(error.message).not.toContain('synthetic-project');
});

it('não disputa o lock de entrega entre os perfis nem entre pedidos simultâneos', async () => {
  let locked = false;
  const {client,reads} = await fixture({onRead:async()=>{
    if (locked) throw Error('fixture: lock ocupado');
    locked = true;
    try { await Promise.resolve(); } finally { locked = false; }
  }});
  const replies = await Promise.all([client.getBoard({projectId:'fixture'}),client.getBoard({projectId:'fixture'})]);
  expect(replies.map(r=>r.board.items[0].id)).toEqual(['I_OK','I_OK']);
  expect(reads).toEqual([auth.repositoryRead.profile,auth.projects.profile,auth.repositoryRead.profile,auth.projects.profile]);
});
it('uma falha do cofre não trava o próximo pedido', async () => {
  let failure = true;
  const {client} = await fixture({onRead:async()=>{
    if (failure) { failure = false; throw Error('fixture: primeira entrega indisponível'); }
  }});
  const first = client.getBoard({projectId:'fixture'});
  const second = client.getBoard({projectId:'fixture'});
  await expect(first).rejects.toMatchObject({code:'KANBAN_VAULT_CREDENTIAL_UNAVAILABLE'});
  await expect(second).resolves.toMatchObject({board:{items:[{id:'I_OK'}]}});
});

it('lê pelo nome compartilhado e mantém as duas permissões distintas quando indicado', async()=>{
  const {client,reads}=await fixture({settings:shared,sharedReader:async name=>({
    value:name===shared.repositoryRead?'synthetic-repo':'synthetic-project',version:1
  })});
  expect((await client.getBoard({projectId:target.projectId})).board.items).toHaveLength(1);
  expect(reads).toEqual([shared.repositoryRead,shared.projects]);
});
it('busca uma vez por consulta se os dois usos apontam para o mesmo cadastro e enxerga troca', async()=>{
  let version=1;
  const header=()=> 'Bearer synthetic-shared-'+version;
  const {client,reads}=await fixture({
    settings:{...shared,projects:shared.repositoryRead},
    sharedReader:async ()=>({value:'synthetic-shared-'+version,version}),
    providerHeaders:{repository:header,projects:header}
  });
  for(const next of [1,2]){
    version=next;
    const result=await client.getBoard({projectId:target.projectId});
    expect(JSON.stringify(result)).not.toContain('synthetic-shared');
  }
  expect(reads).toEqual([shared.repositoryRead,shared.repositoryRead]);
});
it('não recorre ao vínculo anterior quando o cofre nega a credencial compartilhada', async()=>{
  const {client,reads,requests}=await fixture({settings:shared,sharedReader:async ()=>{throw Error('detalhe privado');}});
  await expect(client.getBoard({projectId:target.projectId})).rejects.toMatchObject({code:'KANBAN_VAULT_CREDENTIAL_UNAVAILABLE',status:503});
  expect(reads).toEqual([shared.repositoryRead]);
  expect(requests).toEqual([]);
});
it('recusa configuração que misture os contratos, use origem solta ou mude o alvo', async()=>{
  for(const value of [
    {...shared,projects:auth.projects},
    {...shared,repositoryRead:'../github-repo-read'},
    {...shared,repository:'mmcromero/outro'},
    {...shared,serverFingerprint:'abc'},
    {...shared,source:'shared-v2'}
  ]) await expect(fixture({settings:value})).rejects.toMatchObject({code:'KANBAN_VAULT_BINDING_INVALID'});
});
it('confere o node id do repositório para não aceitar um repositório recriado com o mesmo nome',async()=>{
  const {client,requests}=await fixture();
  await expect(client.getBoard({projectId:'fixture',expectedRepository:target.repository,expectedRepositoryId:'R_OTHER'})).rejects.toMatchObject({status:403});
  expect(requests.some(([,method])=>method==='POST')).toBe(false);
  await expect(client.getBoard({projectId:'fixture',expectedRepository:target.repository,expectedRepositoryId:'R_FIXTURE'})).resolves.toMatchObject({board:{board:{id:auth.boardId}}});
});
