import {afterEach, expect, it, vi} from 'vitest';
import {mountProjectKanban} from '../src/project-kanban.ts';

afterEach(()=>vi.unstubAllGlobals());

it('em A → B → A ignora respostas antigas mesmo se o fetch já não puder ser interrompido', async()=>{
  vi.stubGlobal('document',{baseURI:'https://ha.test/api/hassio_ingress/fixture/'});
  const calls=[];
  vi.stubGlobal('fetch',vi.fn((url,init)=>new Promise(resolve=>calls.push({
    id:url.searchParams.get('project'),signal:init.signal,resolve
  }))));
  const root=()=>({innerHTML:'',dataset:{},addEventListener(){},querySelector(){return null;}});
  const first=root(), second=root(), last=root();
  const toA=mountProjectKanban(first,'alpha',true);
  toA();
  const toB=mountProjectKanban(second,'beta',true);
  toB();
  const final=mountProjectKanban(last,'alpha',true);
  expect(calls.map(call=>[call.id,call.signal.aborted]))
    .toEqual([['alpha',true],['beta',true],['alpha',false]]);
  const reply=(i,title)=>calls[i].resolve(Response.json({
    projectId:calls[i].id,boards:[],board:{projectId:calls[i].id,board:{id:'PVT_1',title,url:'https://github.com/users/u/projects/1'},
      columns:[],items:[]}
  }));
  reply(2,'ATUAL');
  await vi.waitFor(()=>expect(last.innerHTML).toContain('ATUAL'));
  reply(1,'ANTIGO B'); reply(0,'ANTIGO A');
  await new Promise(resolve=>setTimeout(resolve,0));
  expect(first.innerHTML).not.toContain('ANTIGO A');
  expect(second.innerHTML).not.toContain('ANTIGO B');
  expect(last.innerHTML).toContain('ATUAL');
  expect(last.innerHTML).not.toContain('ANTIGO');
  final();
});
