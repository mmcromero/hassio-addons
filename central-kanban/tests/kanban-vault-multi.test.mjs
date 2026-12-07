import {expect, it} from 'vitest';
import {createVaultReadKanban, vaultReadEnabled} from '../server/kanban-vault-read.mjs';

const a = {projectId:'alpha',repository:'mmcromero/alpha'};
const b = {projectId:'beta',repository:'mmcromero/beta'};
const settings = {
  audience:'central-kanban-read',boardId:'PVT_A',...a,
  repositoryRead:{profile:'a'.repeat(32),scope:['kanban-repository-read']},
  projects:{profile:'b'.repeat(32),scope:['kanban-projects-read']}
};
const pages = (nodes, hasNextPage = false) => ({nodes,pageInfo:{hasNextPage,endCursor:null}});
const board = (id,number,target,partial) => ({id,number,title:'Mesmo nome',url:'https://github.com/users/mmcromero/projects/'+number,
  repositories:pages([{id:'R_'+target.projectId,nameWithOwner:target.repository}],partial)});
async function fixture({ambiguous=false,partial=false,unlinked=false,selfService=false,homonym=false}={}) {
  const traces=[]; let providers=0;
  const client = await createVaultReadKanban({
    targets:selfService?[a]:[b,a],discoverLinked:true,useProjectCatalog:selfService,load:async()=>({settings}),
    makeProvider:({profile})=>async()=>{providers++;return profile===settings.repositoryRead.profile?'repo-fixture':'projects-fixture';},
    fetchImpl:async(url,init)=>{
      traces.push([url.pathname,init.method]);
      if(init.method==='GET') {
        if(url.pathname==='/user/repos') return Response.json([{full_name:b.repository,name:'beta',node_id:'R_beta',default_branch:'main',owner:{login:'mmcromero'}}]);
        const projectId = url.pathname.split('/')[3], repository = 'mmcromero/'+projectId;
        if(url.pathname.includes('/contents/')) return Response.json({type:'file',content:Buffer.from(JSON.stringify({
          schema_version:1,project:{id:projectId,name:projectId,domain:'test',description:'test'}
        })).toString('base64')});
        return Response.json({full_name:repository,node_id:'R_'+projectId,default_branch:'main',owner:{login:'mmcromero'}});
      }
      const {query,variables} = JSON.parse(init.body);
      expect(query.startsWith('query')).toBe(true);
      if(query.includes('projectsV2(first:50')) return Response.json({data:{user:{projectsV2:pages([
        board('PVT_A',22,a,false),
        ...(unlinked ? (homonym?[{...board('PVT_B',23,b,false),title:'beta',repositories:pages([])}]:[]) : [board('PVT_B',23,b,partial)]),
        ...(ambiguous ? [board('PVT_B2',24,b,false)] : []),
      ])}}});
      if(query.includes('fields(first:50')) return Response.json({data:{node:{fields:{nodes:[{
        id:'STATUS', name:'Status', options:[{id:'todo',name:'Todo',color:'GRAY'}],
      }]}}}});
      if(!query.includes('items(first:100')) throw Error('Unexpected query');
      return Response.json({data:{node:{items:pages([
        ...[a,b].map(target=>({id:target.projectId,content:{__typename:'Issue',number:1,title:target.projectId,url:'https://github.com/'+target.repository+'/issues/1'},fieldValueByName:{optionId:'todo'}})),
        {id:'unattributed',content:{__typename:'DraftIssue',title:'Sem repositório'},fieldValueByName:{optionId:'todo'}},
      ])}}});
    }
  });
  return {client,traces,deliveries:()=>providers};
}
it('descobre o segundo quadro associado sem ID manual e isola dados em A, B, A',async()=>{
  const {client,traces} = await fixture();
  for(const [target,id] of [[a,'PVT_A'],[b,'PVT_B'],[a,'PVT_A']]){
    const start = traces.length;
    const r = await client.getBoard({projectId:target.projectId});
    expect(r.board.board.id).toBe(id);
    expect(r.boards.flatMap(x=>x.repositories)).toEqual([target.repository]);
    expect(r.board.items.map(x=>x.id)).toEqual([target.projectId]);
    expect(traces.slice(start).filter(([,method])=>method==='GET').every(([p])=>p.startsWith('/repos/'+target.repository))).toBe(true);
  }
});
it('nega projeto desconhecido antes de solicitar tokens e nunca aceita quadro do outro repositório',async()=>{
  const {client,deliveries} = await fixture();
  await expect(client.getBoard({projectId:'outro'})).rejects.toMatchObject({status:403});
  await expect(client.getBoard({projectId:a.projectId,boardId:'PVT_B'})).rejects.toMatchObject({status:403});
  expect(deliveries()).toBe(0);
  await expect(client.getBoard({projectId:b.projectId,boardId:'PVT_A'})).rejects.toMatchObject({status:404});
});
it('deixa o usuário escolher entre quadros comprovados sem confundir nomes iguais',async()=>{
  const {client}=await fixture({ambiguous:true});
  const r=await client.getBoard({projectId:b.projectId});
  expect(r.board).toBeNull();
  expect(r.boards.map(x=>x.id)).toEqual(['PVT_B','PVT_B2']);
  const chosen=await client.getBoard({projectId:b.projectId,boardId:'PVT_B2'});
  expect(chosen.board.board.number).toBe(24);
});
it('distingue ausência confirmada de descoberta parcial, sem escolher quadro sozinho',async()=>{
  const empty=await fixture({unlinked:true});
  const partial=await fixture({partial:true,ambiguous:true});
  expect(await empty.client.getBoard({projectId:b.projectId})).toMatchObject({boards:[],board:null});
  expect(await partial.client.getBoard({projectId:b.projectId})).toMatchObject({boards:[],board:null,association:'indeterminate'});
});
it('é opt-in e não aceita projeto ou repositório duplicado no modo seletor',()=>{
  expect(()=>vaultReadEnabled({vault_read_enabled:true},[a,b])).toThrow();
  const opt={vault_read_enabled:true,vault_read_discover_linked:true};
  expect(vaultReadEnabled(opt,[a,b])).toBe(true);
  expect(()=>vaultReadEnabled(opt,[a,{...b,projectId:a.projectId}])).toThrow();
  expect(()=>vaultReadEnabled(opt,[a,{...b,repository:'MMCROMERO/ALPHA'}])).toThrow();
});

it('descobre projetos pelo marcador já existente, sem pôr B na configuração',async()=>{
  const {client,traces}=await fixture({selfService:true});
  const listed=await client.listTargets();
  expect(listed).toEqual({targets:[a,{...b,name:'beta'}],catalogUnavailable:false});
  expect(traces).toEqual([['/user/repos','GET'],['/repos/mmcromero/beta/contents/.portal-governanca.json','GET']]);
  expect((await client.getBoard({projectId:b.projectId})).board.board.id).toBe('PVT_B');
});
it('guia o vínculo de um quadro ainda não associado e não faz mutação no GitHub',async()=>{
  const {client,traces}=await fixture({selfService:true,unlinked:true,homonym:true});
  const r=await client.getBoard({projectId:b.projectId});
  expect(r.board).toBeNull();
  expect(r.setup).toMatchObject({action:'needs_link',boardNumber:23,repositoryProjectsUrl:'https://github.com/mmcromero/beta/projects'});
  expect(traces.every(([path,method])=>method==='GET'||(path==='/graphql'&&method==='POST'))).toBe(true);
});
