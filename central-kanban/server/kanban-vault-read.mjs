import { catalogReadFetch, createKanbanCatalog } from "./kanban-project-catalog.mjs";
import {lstat} from 'node:fs/promises';
import path from 'node:path';
import {readPrivate} from './credential-admin.mjs';
import {createExternalCredentialProvider} from './external-credential-client.mjs';
import {createSharedCredentialReader} from './shared-credential.mjs';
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
  if ((options.vault_read_use_project_catalog && options.vault_read_discover_linked !== true) ||
      (options.vault_read_discover_linked === true ? !discoverableTargets(targets) : targets.length !== 1) ||
      ['github_read_token', 'github_projects_token', 'event_sync_enabled', 'kanban_mcp_enabled',
       'kanban_g6_mcp_enabled', 'kanban_mcp_direct_enabled', 'kanban_mcp_tls_enabled',
       'kanban_mcp_managed_grants', 'credential_admin_enabled'].some(k => options[k])) throw invalid();
  return true;
}

function discoverableTargets(targets) {
  return Array.isArray(targets) && targets.length >= 1 && targets.length <= 50 &&
    new Set(targets.map(target => target.projectId)).size === targets.length &&
    new Set(targets.map(target => target.repository.toLowerCase())).size === targets.length;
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

// Uses the same private app certificate, but names a shared credential instead
// of a one-off profile. Invalid mixed profiles cannot silently use the old route.
function sharedBinding(value, target) {
  const name = input => typeof input === 'string' && /^[a-z0-9][a-z0-9_-]{0,79}$/.test(input);
  if (!keys(value, 'app,boardId,projectId,projects,repository,repositoryRead,serverFingerprint,source') ||
      value.source !== 'shared-v1' || value.projectId !== target?.projectId || value.repository !== target?.repository ||
      !/^PVT_[A-Za-z0-9_=-]{1,100}$/.test(value.boardId) ||
      !name(value.app) || !name(value.repositoryRead) || !name(value.projects) ||
      typeof value.serverFingerprint !== 'string' || !/^[a-f0-9]{64}$/.test(value.serverFingerprint)) throw invalid();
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

function isTargetItem(item, repository, allowDrafts) {
  if (item.kind === 'draft') return allowDrafts;
  try {
    const url = new URL(item.url);
    return url.origin === 'https://github.com' && !url.username && !url.password &&
      url.pathname.toLowerCase().startsWith('/' + repository.toLowerCase() + '/');
  } catch { return false; }
}

export async function createVaultReadKanban({directory,target,targets = [target], discoverLinked = false, useProjectCatalog = false,
    load = readBinding, makeProvider = createExternalCredentialProvider,
    makeSharedReader = createSharedCredentialReader, fetchImpl = fetch}) {
  let pinned, providers, sameSharedName = false;
  try {
    const {settings, ...transport} = await load(directory);
    if ((useProjectCatalog && !discoverLinked) || (discoverLinked ? !discoverableTargets(targets) : targets.length !== 1)) throw invalid();
    const anchor = targets.find(entry => entry?.projectId === settings?.projectId);
    if (settings?.source === 'shared-v1') {
      pinned = sharedBinding(settings, anchor);
      const reader = makeSharedReader({...transport,app:pinned.app,serverFingerprint:pinned.serverFingerprint});
      providers = [pinned.repositoryRead,pinned.projects].map(name => async () => (await reader.read(name)).value);
      sameSharedName = pinned.repositoryRead === pinned.projects;
    } else {
      pinned = binding(settings, anchor);
      providers = [pinned.repositoryRead,pinned.projects].map(profile =>
        makeProvider({...transport,...profile,audience:pinned.audience}));
    }
  } catch { throw invalid(); }
  // OpenBao takes a nonblocking exclusive lock while delivering a credential.
  // Serialize pairs across requests, but never keep credentials in the queue tail.
  let deliveryTail = Promise.resolve();
  const serialize = task => {
    const delivery = deliveryTail.then(task);
    deliveryTail = delivery.then(() => undefined, () => undefined);
    return delivery;
  };
  const readCredentials = () => serialize(async () => {
    const readToken = await providers[0]();
    return [readToken, sameSharedName ? readToken : await providers[1]()];
  });
  const catalog = useProjectCatalog && createKanbanCatalog({fixed:targets,read:async()=>{
    const token=await serialize(providers[0]);
    return createGitHubClient({token,fetchImpl:catalogReadFetch(fetchImpl),logImpl:()=>{}}).getRepositoryCatalog();
  }});
  const targetsById = new Map((discoverLinked ? targets : [targets.find(entry => entry?.projectId === pinned.projectId)]).map(entry => [entry.projectId,entry]));
  return Object.freeze({
    shared: pinned.source==='shared-v1',
    async listTargets(refresh = false) {
      return catalog ? catalog.list({refresh}) : {targets, catalogUnavailable:false};
    },
    async getBoard({projectId,boardId,expectedRepository,expectedRepositoryId}) {
      if (typeof projectId!=="string" || !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId)) throw denied();
      const listed = targetsById.has(projectId) ? null : catalog ? await catalog.list() : null;
      const target = targetsById.get(projectId) || listed?.targets.find(entry=>entry.projectId===projectId);
      const isAnchor = projectId === pinned.projectId;
      if (!target || (boardId && (isAnchor ? boardId !== pinned.boardId : !/^PVT_[A-Za-z0-9_=-]{1,100}$/.test(boardId)))) throw denied();
      if(expectedRepository!==undefined && expectedRepository.toLowerCase()!==target.repository.toLowerCase()) throw denied();
      const scopedFetch = onlyGitHubReads(fetchImpl, target.repository);
      let readToken, projectsToken;
      try {
        [readToken, projectsToken] = await readCredentials();
        if (!readToken || !projectsToken) throw unavailable();
      } catch { throw unavailable(); }
      const github = createGitHubClient({token:readToken,fetchImpl:scopedFetch,logImpl:()=>{}});
      const getPortfolio=async()=>{
        const portfolio=await github.getAuthorizedProjects([{projectId:target.projectId,repository:target.repository}]);
        if(expectedRepositoryId!==undefined){
          const repos=portfolio.projects.find(project=>project.id===target.projectId)?.repositories??[];
          if(!repos.some(repo=>repo.fullName?.toLowerCase()===target.repository.toLowerCase()&&repo.nodeId===expectedRepositoryId)) throw denied();
        }
        return portfolio;
      };
      const client = createProjectKanbanClient({projectsToken,issuesToken:readToken,
        fetchImpl:scopedFetch,classifyBoardReadFailures:true,
        requireCompleteDiscovery:discoverLinked && !isAnchor,getPortfolio});
      const selected = isAnchor ? pinned.boardId : boardId;
      const result = await client.getBoard({projectId,boardId:selected});
      let setup;
      // The old link assistant only reads GitHub. It returns a guided link
      // and never creates or links a Project; the operator confirms on GitHub.
      if (!isAnchor && discoverLinked && !selected && !result.board && !result.boards.length &&
          result.association !== "indeterminate") {
        try { setup = await client.ensureBoard({projectId}); }
        catch (err) {
          if (!["KANBAN_PROJECT_MATCH_AMBIGUOUS","KANBAN_PROJECT_NAME_OWNED_BY_OTHER_REPOSITORY"].includes(err.code)) throw err;
          setup = {action:"not_found",projectId,boardId:null,warning:
            "Não foi possível escolher um quadro com segurança. Confira os Projects deste repositório."};
        }
        if (setup && ["needs_link","not_found"].includes(setup.action))
          setup = {...setup,repositoryFullName:target.repository, repositoryProjectsUrl:"https://github.com/"+target.repository+"/projects"};
      }
      if ((isAnchor || selected) && result.board?.board?.id !== selected) throw denied();
      return {...result,...(setup&&{setup}),boards:result.boards.filter(board=>!isAnchor || board.id===pinned.boardId).map(board=>({...board,
        repositories:board.repositories.filter(repository=>repository.toLowerCase()===target.repository.toLowerCase())})),
        board:result.board && {...result.board,items:result.board.items.filter(item=>isTargetItem(item,target.repository,!discoverLinked))}};
    }
  });
}
