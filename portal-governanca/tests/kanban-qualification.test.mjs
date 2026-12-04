import {mkdtemp, rm, readFile, readdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {expect, it} from 'vitest';
import {createKanbanQualification} from '../server/kanban-qualification.mjs';

it('binds providers and journal to one private empty repository and observes upstream denial independently', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'kanban-qualification-synthetic-'));
  const target = {actor: 'qa', projectId: 'isolated-fixture', repository: 'mmcromero/isolated-fixture',
                  repositoryId: 'R_synthetic', operations: ['discover','ensure_board']};
  const g = {...target, expiresAt: Date.now() + 60000};
  const positive = async () => 'synthetic-positive', negative = async () => 'synthetic-negative';
  const owner = {id: 'owner', login: 'mmcromero'};
  const connection = nodes => ({nodes, pageInfo: {hasNextPage: false, endCursor: null}});
  let boards = [], denied = true;
  const seen = [];
  const fetchImpl = async (url, input) => {
    const p = JSON.parse(input.body);
    seen.push(p.query);
    expect(url).toBe('https://api.github.com/graphql');
    if (input.headers.Authorization === 'Bearer synthetic-negative') {
      return {ok: true, status: 200, headers: {get: () => 'project'}, json: async () => (
        {data: {viewer: owner, node: denied ? null : {id: target.repositoryId}}, errors: denied ? [{type: 'NOT_FOUND', path: ['node']}] : []}
      )};
    }
    expect(input.headers.Authorization).toBe('Bearer synthetic-positive');
    const data = p.query.includes('viewer{id login}') ? {viewer: owner, node: {id: target.repositoryId,
      nameWithOwner: target.repository, isPrivate: true, isArchived: false, owner}}
      : {user: {projectsV2: connection(boards)}};
    return {ok: true, status: 200, headers: {get: () => 'project, repo'}, json: async () => ({data})};
  };
  try {
    const factory = () => createKanbanQualification({target, journalDirectory: directory, positive, negative, fetchImpl});
    const instance = factory();
    expect(await instance.dispatch({...g, repositoryId: 'R_pilot'}, 'discover', {})).toMatchObject({status:'denied'});
    expect(seen).toHaveLength(0);
    expect(await instance.dispatch(g, 'ensure_board', {operationId: 'ensure-qa-01'})).toMatchObject({reason:'INITIAL_DISCOVERY_REQUIRED'});
    expect(await instance.dispatch(g, 'discover', {})).toMatchObject({status:'confirmed', boardId:null});
    const state = JSON.parse(await readFile(join(directory, (await readdir(directory)).find(name => name.endsWith('.json'))), 'utf8'));
    expect(state.initialAbsenceVerified).toBe(true);
    expect(JSON.stringify(state)).not.toContain('synthetic-positive');
    boards = [{id:'PVT_foreign', title:'Other board', number:1, public:false, closed:false,
               repositories:connection([{id:target.repositoryId,nameWithOwner:target.repository}])}];
    expect(await factory().dispatch(g, 'ensure_board', {operationId:'ensure-qa-01'})).toMatchObject({reason:'INITIAL_BOARD_ALREADY_EXISTS'});
    expect(await instance.negativeProbe(g)).toEqual({status:'denied_by_github', http_status:200});
    denied = false;
    expect(await instance.negativeProbe(g)).toMatchObject({reason:'GITHUB_DENIAL_UNCONFIRMED'});
    expect(seen.every(query => query.startsWith('query'))).toBe(true);
  } finally {
    await rm(directory, {recursive:true, force:true});
  }
});
