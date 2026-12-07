import {lstat} from 'node:fs/promises';
import path from 'node:path';
import {readPrivate} from './credential-admin.mjs';
import {createExternalCredentialProvider} from './external-credential-client.mjs';
import {createGitHubClient} from './github.mjs';
import {createProjectKanbanClient} from './kanban.mjs';

const error = (code, status, message) => Object.assign(new Error(message), {code, status});
const invalid = () => error('KANBAN_VAULT_BINDING_INVALID', 503, 'Vínculo de leitura com o cofre não configurado.');
const denied = () => error('KANBAN_VAULT_TARGET_FORBIDDEN', 403, 'Quadro fora do vínculo autorizado.');
const unavailable = () => error('KANBAN_VAULT_CREDENTIAL_UNAVAILABLE', 503, 'O cofre não liberou as credenciais para esta consulta.');
const keys = (value, names) => value && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).sort().join(',') === names;

export function vaultReadEnabled(options, targets) {
  if (options.vault_read_enabled !== true) return false;
  if (targets.length !== 1 ||
      ['github_read_token', 'github_projects_token', 'event_sync_enabled', 'kanban_mcp_enabled',
       'kanban_g6_mcp_enabled', 'kanban_mcp_direct_enabled', 'kanban_mcp_tls_enabled',
       'kanban_mcp_managed_grants', 'credential_admin_enabled'].some(k => options[k])) throw invalid();
  return true;
}

export const allowedVaultReadMethod = method => method === 'GET' || method === 'HEAD';

function binding(value, target) {
  if (!keys(value, 'audience,boardId,projectId,projects,repository,repositoryRead') ||
      value.projectId !== target?.projectId || value.repository !== target?.repository ||
      !/^PVT_[A-Za-z0-9_=-]{1,100}$/.test(value.boardId) ||
      typeof value.audience !== 'string' || !/^[a-z0-9][a-z0-9_-]{0,79}$/.test(value.audience)) throw invalid();
  for (const profile of [value.repositoryRead, value.projects]) {
    if (!keys(profile, 'profile,scope') || typeof profile.profile !== 'string' ||
        !/^[a-f0-9]{32}$/.test(profile.profile) ||
        !Array.isArray(profile.scope) || profile.scope.length < 1 || profile.scope.length > 8 ||
        profile.scope.some(s => typeof s !== 'string' || !/^[a-z0-9][a-z0-9:_-]{0,79}$/.test(s)) ||
        new Set(profile.scope).size !== profile.scope.length) throw invalid();
  }
  if (value.repositoryRead.profile === value.projects.profile) throw invalid();
  return value;
}

async function readBinding(directory) {
  const info = await lstat(directory);
  if (!info.isDirectory() || info.uid !== process.getuid() || (info.mode & 0o077)) throw invalid();
  const entries = await Promise.all([
    readPrivate(path.join(directory, 'binding.json'), 4096).then(v => JSON.parse(v.toString('utf8'))),
    readPrivate(path.join(directory, 'origin'), 512).then(v => v.toString('utf8').trim()),
    ...['ca.pem','client.pem','client-key.pem'].map(name => readPrivate(path.join(directory, name),65536))
  ]);
  const [settings,origin,ca,cert,key] = entries;
  return {settings,origin,ca,cert,key};
}

function onlyGitHubReads(fetchImpl, repository) {
  const repoPath = '/repos/' + repository.toLowerCase();
  return (input, options = {}) => {
    const url = new URL(input);
    if (url.origin !== 'https://api.github.com' || url.username || url.password ||
        url.hash || (url.pathname === '/graphql'
          ? options.method !== 'POST' || typeof options.body !== 'string' ||
            !/^query\s*[(\s{]/.test(JSON.parse(options.body).query ?? '')
          : options.method !== 'GET' || !(url.pathname.toLowerCase() === repoPath ||
            url.pathname.toLowerCase().startsWith(repoPath + '/')))) throw denied();
    return fetchImpl(url, {...options, redirect:'error'});
  };
}

function isTargetItem(item, repository) {
  if (item.kind === 'draft') return true;
  try {
    const url = new URL(item.url);
    return url.origin === 'https://github.com' && !url.username && !url.password &&
      url.pathname.toLowerCase().startsWith('/' + repository.toLowerCase() + '/');
  } catch { return false; }
}

export async function createVaultReadKanban({directory,target,
    load = readBinding, makeProvider = createExternalCredentialProvider, fetchImpl = fetch}) {
  let pinned, providers;
  try {
    const {settings, ...transport} = await load(directory);
    pinned = binding(settings, target);
    providers = [pinned.repositoryRead,pinned.projects].map(profile =>
      makeProvider({...transport,...profile,audience:pinned.audience}));
  } catch { throw invalid(); }
  // OpenBao takes a nonblocking exclusive lock while delivering a credential.
  // Serialize pairs across requests, but never keep credentials in the queue tail.
  let deliveryTail = Promise.resolve();
  const readCredentials = () => {
    const delivery = deliveryTail.then(async () => {
      const readToken = await providers[0]();
      const projectsToken = await providers[1]();
      return [readToken, projectsToken];
    });
    deliveryTail = delivery.then(() => undefined, () => undefined);
    return delivery;
  };
  const scopedFetch = onlyGitHubReads(fetchImpl, target.repository);
  return Object.freeze({
    async getBoard({projectId,boardId}) {
      if (projectId !== pinned.projectId || (boardId && boardId !== pinned.boardId)) throw denied();
      let readToken, projectsToken;
      try {
        [readToken, projectsToken] = await readCredentials();
        if (!readToken || !projectsToken) throw unavailable();
      } catch { throw unavailable(); }
      const github = createGitHubClient({token:readToken,fetchImpl:scopedFetch,logImpl:()=>{}});
      const client = createProjectKanbanClient({projectsToken,issuesToken:readToken,
        fetchImpl:scopedFetch,classifyBoardReadFailures:true,getPortfolio:()=>github.getAuthorizedProjects([target])});
      const result = await client.getBoard({projectId,boardId:pinned.boardId});
      if (result.board?.board?.id !== pinned.boardId) throw denied();
      return {...result,boards:result.boards.filter(board=>board.id===pinned.boardId).map(board=>({...board,
        repositories:board.repositories.filter(repository=>repository.toLowerCase()===target.repository.toLowerCase())})),
        board:{...result.board,items:result.board.items.filter(item=>isTargetItem(item,target.repository))}};
    }
  });
}
