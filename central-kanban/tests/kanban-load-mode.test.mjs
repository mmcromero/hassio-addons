import {afterEach, expect, it, vi} from 'vitest';
import {loadProjectKanban} from '../src/kanban-api.ts';

afterEach(() => vi.unstubAllGlobals());

function fixture() {
  const result = {projectId:'fixture', boards:[], board:null};
  const setup = {projectId:'fixture', action:'already_linked', boardId:'PVT_FIXTURE'};
  vi.stubGlobal('document', {baseURI:'https://ha.test/api/hassio_ingress/fixture/'});
  const call = vi.fn(async (url) => Response.json(url.pathname.endsWith('/ensure') ? setup : result));
  vi.stubGlobal('fetch', call);
  return {call, result, setup};
}

it('consulta a Central no modo cofre pelo Ingress com exatamente um GET e nenhum POST', async () => {
  const {call, result}=fixture();
  await expect(loadProjectKanban('fixture', 'PVT_FIXTURE', true, true)).resolves.toEqual({setup:null,result});
  expect(call).toHaveBeenCalledTimes(1);
  const [[url, init]]=call.mock.calls;
  expect(url.href).toBe('https://ha.test/api/hassio_ingress/fixture/api/v1/kanban?project=fixture&board=PVT_FIXTURE&refresh=1');
  expect(init.method || 'GET').toBe('GET');
});

it('preserva a sequência do modo normal', async () => {
  const {call, result, setup}=fixture();
  await expect(loadProjectKanban('fixture', null, false, false)).resolves.toEqual({setup,result});
  expect(call.mock.calls.map(([url, init])=>[url.pathname.split('/').at(-1),init.method||'GET']))
    .toEqual([['ensure','POST'],['kanban','GET']]);
});
