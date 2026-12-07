import {expect,it,vi} from 'vitest';
import {catalogReadFetch,createKanbanCatalog} from '../server/kanban-project-catalog.mjs';

const fixed=[{projectId:'portal',repository:'mmcromero/portal'}];
const repo=(id,patch={})=>({markerStatus:'registered',archived:false,projectId:id,fullName:'mmcromero/'+id,projectName:id,...patch});
it('só expõe projetos registrados inequívocos, sem sobrescrever referência fixa',async()=>{
 const read=async()=>({owner:'mmcromero',repositories:[
  repo('novo'),repo('desativado',{markerStatus:'disabled'}),repo('arquivo',{archived:true}),
  repo('dup'),repo('dup',{fullName:'mmcromero/outro'}),repo('portal',{fullName:'mmcromero/terceiro'}),
  repo('alheio',{fullName:'outro/alheio'}),repo('falha',{markerStatus:'unavailable'}),
 ]});
 expect(await createKanbanCatalog({fixed,read}).list()).toEqual({catalogUnavailable:true,
  targets:[...fixed,{projectId:'novo',repository:'mmcromero/novo',name:'novo'}]});
});
it('atualiza catálogo sob demanda e não mantém alvos antigos após falha',async()=>{
 const read=vi.fn().mockResolvedValueOnce({owner:'mmcromero',repositories:[repo('novo')]}).mockRejectedValueOnce(Error('offline'));
 const c=createKanbanCatalog({fixed,read});
 expect((await c.list()).targets).toHaveLength(2);
 expect((await c.list()).targets).toHaveLength(2);
 expect(read).toHaveBeenCalledTimes(1);
 expect(await c.list({refresh:true})).toEqual({targets:fixed,catalogUnavailable:true});
});
it('só deixa o catálogo ler marcadores da conta e listar repositórios próprios',()=>{
 const f=vi.fn();
 const get=catalogReadFetch(f);
 for(const [url,method] of [
  ['https://api.github.com/repos/mmcromero/p/issues','GET'],
  ['https://api.github.com/repos/outro/p/contents/.portal-governanca.json','GET'],
  ['https://api.github.com/user/repos?affiliation=collaborator','GET'],
  ['https://api.github.com/repos/mmcromero/p/contents/.portal-governanca.json','PUT'],
 ])expect(()=>get(url,{method})).toThrow();
 get('https://api.github.com/user/repos?affiliation=owner',{method:'GET'});
 get('https://api.github.com/repos/mmcromero/p/contents/.portal-governanca.json?ref=main',{method:'GET'});
 expect(f).toHaveBeenCalledTimes(2);
});
