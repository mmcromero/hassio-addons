/** Independent integration for an explicitly authorized synthetic project. */
import {AsyncLocalStorage} from 'node:async_hooks';
import {agentOperations, createAgentJournal} from './kanban-agent.mjs';
import {createProjectKanbanClient} from './kanban.mjs';

function check(ok) {
  if (!ok) throw Error('QUALIFICATION_CONTRACT_REJECTED');
}

function isCredential(value) {
  return typeof value === 'string' && value.length > 0 && value.length <= 8192 && !/[\s\u0000-\u001f\u007f]/.test(value);
}

export function createKanbanQualification({target, journalDirectory, positive, negative, fetchImpl = fetch, now = Date.now}) {
  const config = structuredClone(target);
  check(config && typeof config.actor === 'string' && /^[a-zA-Z0-9_.-]{1,100}$/.test(config.actor)
        && typeof config.projectId === 'string' && /^[a-z0-9][a-z0-9_-]{0,79}$/.test(config.projectId)
        && typeof config.repository === 'string' && /^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(config.repository)
        && typeof config.repositoryId === 'string' && /^R_[A-Za-z0-9_+=-]{1,199}$/.test(config.repositoryId)
        && Array.isArray(config.operations) && config.operations.length > 0
        && new Set(config.operations).size === config.operations.length
        && config.operations.every(operation => agentOperations.includes(operation))
        && typeof positive === 'function' && typeof negative === 'function' && positive !== negative
        && typeof journalDirectory === 'string' && journalDirectory.startsWith('/'));
  const call = new AsyncLocalStorage();
  const getPortfolio = () => ({projects: [{id: config.projectId, name: config.projectId,
    repositories: [{fullName: config.repository, nodeId: config.repositoryId}]}]});
  const client = createProjectKanbanClient({getProjectsToken: () => call.getStore(), getPortfolio, fetchImpl, now});
  const domain = client.agentDomain(createAgentJournal(journalDirectory), {requireInitialAbsence: true});

  function bound(grant) {
    const {actor, projectId, repository, repositoryId} = config;
    return grant?.actor === actor && grant.projectId === projectId && grant.repository === repository &&
      grant.repositoryId === repositoryId && Number.isSafeInteger(grant.expiresAt) && grant.expiresAt > now() &&
      Array.isArray(grant.operations) && grant.operations.length > 0 &&
      new Set(grant.operations).size === grant.operations.length && grant.operations.every(op => config.operations.includes(op));
  }

  async function dispatch(grant, op, args) {
    if (!bound(grant) || !grant.operations.includes(op)) return {status: 'denied', reason: 'GRANT_FORBIDDEN'};
    try {
      const credential = await positive();
      check(isCredential(credential));
      return await call.run(credential, () => domain.dispatch(grant, op, args));
    } catch {
      return {status: 'indeterminate', reason: 'QUALIFICATION_UNAVAILABLE'};
    }
  }

  async function negativeProbe(grant) {
    if (!bound(grant) || !grant.operations.includes('discover'))
      return {status: 'indeterminate', reason: 'GRANT_FORBIDDEN'};
    try {
      const denied = await negative();
      check(isCredential(denied));
      const response = await fetchImpl('https://api.github.com/graphql', {method: 'POST', redirect: 'error',
        signal: AbortSignal.timeout(15000), headers: {Authorization: 'Bearer ' + denied, 'Content-Type': 'application/json'},
        body: JSON.stringify({query: 'query($id:ID!){viewer{id} node(id:$id){... on Repository{id}}}',
                              variables: {id: config.repositoryId}})});
      const scopes = new Set((response.headers.get('x-oauth-scopes') ?? '').split(',').map(value => value.trim()));
      check(scopes.has('project') && !scopes.has('repo'));
      if (response.ok) {
        const payload = await response.json();
        check(payload.data?.viewer?.id && payload.data.node === null && Array.isArray(payload.errors) &&
              payload.errors.some(error => error.path?.[0] === 'node' &&
                ['NOT_FOUND', 'FORBIDDEN'].includes(error.type ?? error.extensions?.type)));
      } else check(response.status === 403 || response.status === 404);
      return {status: 'denied_by_github', http_status: response.status};
    } catch {
      return {status: 'indeterminate', reason: 'GITHUB_DENIAL_UNCONFIRMED'};
    }
  }

  return {dispatch, negativeProbe};
}
