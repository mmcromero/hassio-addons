import { embeddedDocument, embeddedHealth } from "./embedded.mjs";
import http from 'node:http';
import https from 'node:https';
import { readFile, stat } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { reuseKanbanIdentity, prepareCatalogMcp } from './automatic-kanban-identity.mjs';
import { catalogReadFetch, createKanbanCatalog } from './kanban-project-catalog.mjs';
import { allowedVaultReadMethod, createVaultReadKanban, vaultReadEnabled } from './kanban-vault-read.mjs';
import { createGitHubClient } from './github.mjs';
import { createProjectKanbanClient } from './kanban.mjs';
import { agentOperations, createAgentJournal } from './kanban-agent.mjs';
import { createSharedMcpServer } from './shared-mcp.mjs';
import { loadSharedProjectCredentials } from './shared-project-credentials.mjs';
import { createKanbanMcpHandler, parseKanbanGrants } from './kanban-mcp.mjs';
import { createKanbanG6McpHandler, createKanbanMcpComposition } from './kanban-g6-runtime.mjs';
import { createLedger } from './ledger.mjs';
import { configureCredentialAdmin, readPrivate } from './credential-admin.mjs';
import { createCredentialProof } from './credential-proof.mjs';
import { createAgentEventProcessor } from './agent-event-processor.mjs';
import { createAgentEventPoller, createAgentEventGitHub } from './agent-event-poller.mjs';
import { createAgentKanbanSync } from './agent-kanban-sync.mjs';
import { getIngressBasePath, isIngressPeer, isLoopbackPeer, isKanbanMcpPeer, isAllowedPostPath, stripIngressPath } from './ingress.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIST = path.join(ROOT, 'dist');
const DATA = '/data/central-kanban';
const OPTIONS_FILE = process.env.CENTRAL_KANBAN_OPTIONS || path.join(DATA, 'options.json');
const PORT = Number(process.env.PORT || 8099);
const HOST = '0.0.0.0';
const OWNER = 'mmcromero';

const options = JSON.parse(await readFile(OPTIONS_FILE, 'utf8'));
const readToken = typeof options.github_read_token === 'string' && options.github_read_token ? options.github_read_token : (typeof options.github_projects_token === 'string' ? options.github_projects_token : '');
const projectsToken = typeof options.github_projects_token === 'string' && options.github_projects_token ? options.github_projects_token : readToken;

function parseTargets(value) {
  const parsed = typeof value === 'string' ? JSON.parse(value || '[]') : value;
  if (!Array.isArray(parsed) || parsed.length > 50) throw Object.assign(Error('TARGETS_INVALID'), { code: 'TARGETS_INVALID' });
  const targets = parsed.map(item => {
    if (!item || typeof item !== 'object' || Array.isArray(item) ||
        Object.keys(item).sort().join(',') !== 'projectId,repository' ||
        typeof item.projectId !== 'string' || !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(item.projectId) ||
        typeof item.repository !== 'string' || !/^mmcromero\/[A-Za-z0-9_.-]{1,100}$/.test(item.repository)) {
      throw Object.assign(Error('TARGETS_INVALID'), { code: 'TARGETS_INVALID' });
    }
    return { projectId: item.projectId, repository: item.repository };
  });
  if (new Set(targets.map(item => JSON.stringify([item.projectId, item.repository]))).size !== targets.length) {
    throw Object.assign(Error('TARGETS_DUPLICATED'), { code: 'TARGETS_DUPLICATED' });
  }
  return targets;
}

const allowedTargets = parseTargets(options.targets_json || '[]');
const vaultRead = vaultReadEnabled(options, allowedTargets)
  ? await createVaultReadKanban({directory:path.join(DATA,'vault-read'),targets:allowedTargets,
    discoverLinked:options.vault_read_discover_linked === true,
    useProjectCatalog:options.vault_read_use_project_catalog === true})
  : null;
const targetFor = async projectId => {
  const targets = sharedCatalog ? (await sharedCatalog.list()).targets : allowedTargets;
  const target = targets.find(item => item.projectId === projectId);
  if (!target) throw Object.assign(Error('PROJECT_NOT_ALLOWLISTED'), { status: 403, code: 'PROJECT_NOT_ALLOWLISTED' });
  return target;
};
const sharedEnabled = options.shared_credentials_enabled === true;
if(sharedEnabled && (vaultRead || readToken || projectsToken || !allowedTargets.length))
  throw Error('KANBAN_SHARED_MODE_CONFLICT');
const autoIdentity = options.shared_reuse_vault_identity === true
  ? await reuseKanbanIdentity(path.join(DATA,'vault-read')) : null;
if(autoIdentity)process.stdout.write('KANBAN_VAULT_CLIENT_FINGERPRINT='+autoIdentity.fingerprint+'\n');
const sharedAccess = sharedEnabled
  ? autoIdentity?.access || await loadSharedProjectCredentials(path.join(DATA,'shared-credentials'))
  : null;
const github = createGitHubClient({
  token: readToken,
  cacheMs: 5 * 60_000,
  cacheFilePath: path.join(DATA, 'portfolio-snapshot.json')
});
const currentGitHub = async(allowEventRecovery=false)=>sharedAccess
  ? createGitHubClient({token:await sharedAccess.repository(),agentEventRecovery:allowEventRecovery,logImpl:()=>{}})
  : github;
const sharedCatalog = sharedAccess && options.shared_project_catalog_enabled === true
  ? createKanbanCatalog({fixed:allowedTargets,
    diagnose:(event,codes)=>process.stderr.write('KANBAN_CATALOG='+event+' codes='+codes.join(',')+'\n'),
    read:async()=>createGitHubClient({
      token:await sharedAccess.repository(),fetchImpl:catalogReadFetch(fetch),logImpl:()=>{}
    }).getRepositoryCatalog()})
  : null;
const getAuthorizedPortfolio = async projectId => {
  let targets = allowedTargets;
  if(sharedAccess && projectId){
    const {projectId:id,repository}=await targetFor(projectId);
    targets=[{projectId:id,repository}]; // display names are not authority
  }
  return (await currentGitHub()).getAuthorizedProjects(targets);
};
const resolveSharedScope = async projectId => {
  const p=(await getAuthorizedPortfolio(projectId)).projects.find(x=>x.id===projectId);
  if(p?.repositories?.length!==1||!p.repositories[0].nodeId)
    throw Object.assign(Error('PROJECT_NOT_AUTHORIZED'),{code:'PROJECT_NOT_AUTHORIZED'});
  const r=p.repositories[0];
  return {projectId,repository:r.fullName,repositoryId:r.nodeId};
};
const projectKanban = createProjectKanbanClient({
  projectsToken,
  issuesToken: readToken,
  ...(sharedAccess&&{getProjectsToken:sharedAccess.projects,getIssuesToken:sharedAccess.repository,cacheMs:0,requireCompleteDiscovery:true}),
  getPortfolio: getAuthorizedPortfolio,
  getAgentPortfolio: getAuthorizedPortfolio
});

const ledger = createLedger({ filePath: path.join(DATA, 'agent-events.ndjson') });
const readJson = async (req, maxBytes = 12_000) => {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > maxBytes) throw Object.assign(Error('REQUEST_TOO_LARGE'), { status: 413, code: 'REQUEST_TOO_LARGE' });
    chunks.push(chunk);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } catch {
    throw Object.assign(Error('INVALID_JSON'), { status: 400, code: 'INVALID_JSON' });
  }
};
const securityHeaders = extra => ({
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'",
  ...extra
});
function json(res, status, body, headers = {}) {
  res.writeHead(status, securityHeaders({ 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...headers }));
  res.end(JSON.stringify(body));
}
function text(res, status, body, headers = {}) {
  res.writeHead(status, securityHeaders({ 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', ...headers }));
  res.end(body);
}
const sendMcpJson = (res, status, body, headers = {}) => {
  if (credentialProof && res.req?.socket?.encrypted) credentialProof.observe(res.req, status);
  json(res, status, body, headers);
};
function sameOrigin(req) {
  const origin = req.headers.origin;
  const host = req.headers.host;
  if (typeof origin !== 'string' || typeof host !== 'string') return false;
  try { return new URL(origin).host === host; } catch { return false; }
}
function errorBody(error, fallback) {
  return { error: { code: error?.code || fallback, message: typeof error?.message === 'string' ? error.message.slice(0, 300) : 'Operação indisponível.' } };
}

let kanbanEventSync = null;
let agentEventPoller = null;
let eventSyncEnabled = false;
if (options.event_sync_enabled === true) {
  try {
    if ((!sharedAccess && (!readToken || !projectsToken)) || !allowedTargets.length) throw Error('EVENT_SYNC_CREDENTIALS_MISSING');
    const runEvent = action => sharedAccess ? sharedAccess.run(action) : action();
    const eventGitHub = createAgentEventGitHub(() => currentGitHub(true), runEvent);
    const eventDomain = projectKanban.agentDomain(
      createAgentJournal(path.join(DATA, 'kanban-event-sync-operations')),
      { getAgentPortfolioOverride: getAuthorizedPortfolio, repositoryScopedInventory: true }
    );
    kanbanEventSync = createAgentKanbanSync({
      allowedTargets,
      getAuthorizedProjects: eventGitHub.getAuthorizedProjects,
      domain: eventDomain,
      eventJournal: createAgentJournal(path.join(DATA, 'kanban-event-sync-journal')),
      owner: OWNER
    });
    const processor = createAgentEventProcessor({ ledger, kanbanEventSync });
    const intervalSeconds = Number(options.poll_interval_seconds || 60);
    const intervalMs = Math.min(Math.max(Number.isFinite(intervalSeconds) ? intervalSeconds : 60, 10), 3600) * 1000;
    agentEventPoller = createAgentEventPoller({
      github: eventGitHub,
      requireExistingCursor: !!sharedAccess,
      requireCompleteBatch: !!sharedAccess,
      targets: allowedTargets,
      processEvent: (payload, source) => runEvent(() => processor.process({ payload, source })),
      journal: createAgentJournal(path.join(DATA, 'agent-event-poll-journal')),
      intervalMs,
      log: record => process.stdout.write('[agent-event-poller] ' + JSON.stringify(record) + '\n')
    });
    eventSyncEnabled = true;
  } catch (error) {
    process.stderr.write('[central-kanban] event sync disabled: ' + (error?.code || error?.message || 'configuration') + '\n');
  }
}

const credentialAdmin = await configureCredentialAdmin({
  PORTAL_CREDENTIAL_ADMIN_ENABLED: options.credential_admin_enabled === true ? 'true' : 'false',
  PORTAL_CREDENTIAL_ADMIN_DIRECTORY: path.join(DATA, 'credential-admin')
}).catch(error => {
  process.stderr.write('[central-kanban] credential admin unavailable: ' + (error?.code || 'configuration') + '\n');
  return null;
});

const mcpEnabled = options.kanban_mcp_enabled === true;
const g6Enabled = options.kanban_g6_mcp_enabled === true;
const mcpTlsRequested = options.kanban_mcp_tls_enabled === true;
const credentialProof = createCredentialProof();
let kanbanMcp = null;
let mcpComposition = null;

if (mcpEnabled || g6Enabled) {
  try {
    if (mcpEnabled && (!readToken || !projectsToken || !allowedTargets.length)) throw Error('KANBAN_MCP_CREDENTIALS_MISSING');
    const legacyDomain = mcpEnabled
      ? projectKanban.agentDomain(
          createAgentJournal(path.join(DATA, 'kanban-agent-journal')),
          { getAgentPortfolioOverride: getAuthorizedPortfolio, repositoryScopedInventory: true }
        )
      : null;
    const legacyLoadGrants = legacyDomain
      ? async () => parseKanbanGrants(typeof options.kanban_mcp_grants_json === 'string' ? options.kanban_mcp_grants_json : JSON.stringify(options.kanban_mcp_grants_json || { version: 1, grants: [] }))
      : null;
    let g6Adapter = null;
    if (g6Enabled) {
      if (!mcpTlsRequested || !credentialAdmin || options.kanban_mcp_managed_grants !== true || options.kanban_mcp_direct_enabled === true) throw Error('KANBAN_G6_REQUIRES_MTLS_MANAGED_GRANTS');
      g6Adapter = await createKanbanG6McpHandler({
        directory: path.join(DATA, 'g6-credentials'),
        journalDirectory: path.join(DATA, 'g6-journal'),
        credentialAdmin,
        readJson,
        sendJson: sendMcpJson,
        fetchImpl: fetch,
        now: Date.now
      });
    }
    mcpComposition = createKanbanMcpComposition({ legacyDomain, legacyLoadGrants, g6Adapter });
    kanbanMcp = createKanbanMcpHandler({
      domain: mcpComposition.domain,
      loadGrants: mcpComposition.loadGrants,
      readJson,
      sendJson: sendMcpJson
    });
  } catch (error) {
    process.stderr.write('[central-kanban] MCP disabled: ' + (error?.code || error?.message || 'configuration') + '\n');
    kanbanMcp = null;
    mcpComposition = null;
  }
}

let tlsMcp = null;
if (mcpTlsRequested && kanbanMcp) {
  try {
    if (!credentialAdmin) throw Error('CREDENTIAL_ADMIN_REQUIRED');
    const directory = path.join(DATA, 'credential-admin');
    const [cert, key, proofCA] = await Promise.all([
      readPrivate(path.join(directory, 'mcp-server.pem'), 65536),
      readPrivate(path.join(directory, 'mcp-server-key.pem'), 65536),
      readPrivate(path.join(directory, 'proof-ca.pem'), 65536)
    ]);
    const proofFingerprint = (await readPrivate(path.join(directory, 'proof-fingerprint'), 128)).toString('ascii').trim();
    if (!/^[a-f0-9]{64}$/.test(proofFingerprint)) throw Error('MCP_PROOF_CERT_INVALID');
    let proofOptions = { ca: proofCA, requestCert: true, rejectUnauthorized: false };
    let directFingerprint = null;
    const directMode = options.kanban_mcp_direct_enabled === true;
    if (directMode) {
      const directCA = await readPrivate(path.join(directory, 'direct-consumer-ca.pem'), 65536);
      directFingerprint = (await readPrivate(path.join(directory, 'direct-consumer-fingerprint'), 128)).toString('ascii').trim();
      if (!/^[a-f0-9]{64}$/.test(directFingerprint) || directFingerprint === proofFingerprint) throw Error('DIRECT_CONSUMER_CERT_INVALID');
      proofOptions = { ca: [proofCA, directCA], requestCert: true, rejectUnauthorized: true };
    }
    tlsMcp = https.createServer({ cert, key, minVersion: 'TLSv1.2', ...proofOptions }, async (req, res) => {
      if (req.url === '/v1/credential-proof') {
        const raw = req.socket.getPeerCertificate()?.raw;
        if (req.method !== 'POST' || req.headers.origin !== undefined || !req.socket.authorized || !raw ||
            createHash('sha256').update(raw).digest('hex') !== proofFingerprint) {
          json(res, 403, { error: 'PROOF_FORBIDDEN' });
          return;
        }
        try {
          const value = await credentialProof.verify(await readJson(req, 4096), () => mcpComposition.loadGrants());
          json(res, value ? 200 : 409, value || { error: 'PROOF_NOT_OBSERVED' });
        } catch {
          json(res, 503, { error: 'PROOF_UNAVAILABLE' });
        }
        return;
      }
      const peer = req.socket.remoteAddress || '';
      const raw = directFingerprint ? req.socket.getPeerCertificate()?.raw : null;
      const directPeer = Boolean(directFingerprint && req.socket.authorized && raw &&
        createHash('sha256').update(raw).digest('hex') === directFingerprint);
      if (req.url !== '/internal/kanban-mcp' || req.headers['x-ingress-path'] !== undefined ||
          (directFingerprint ? !directPeer : !isKanbanMcpPeer(peer, {
            allowN8n: options.kanban_mcp_allow_n8n === true,
            n8nPeer: typeof options.n8n_internal_peer === 'string' ? options.n8n_internal_peer : ''
          }))) {
        text(res, 404, 'Not found');
        return;
      }
      await kanbanMcp(req, res);
    });
    tlsMcp.on('error', () => process.stderr.write('[central-kanban] MCP TLS listener unavailable\n'));
    tlsMcp.listen(8444, HOST);
  } catch (error) {
    process.stderr.write('[central-kanban] MCP TLS unavailable: ' + (error?.code || error?.message || 'configuration') + '\n');
    tlsMcp = null;
  }
}

const sharedDomain = sharedAccess ? projectKanban.agentDomain(createAgentJournal(path.join(DATA,'kanban-agent-journal')),
  {getAgentPortfolioOverride:getAuthorizedPortfolio,repositoryScopedInventory:true}) : null;
if (options.shared_mcp_enabled === true) {
  try {
    if (tlsMcp || mcpEnabled || g6Enabled || !sharedAccess) throw Error('SHARED_MCP_INCOMPATIBLE_MODE');
    const domain = sharedDomain;
    const transport = sharedCatalog && (options.shared_catalog_gateway_cert || options.shared_catalog_universal_cert)
      ? await prepareCatalogMcp(DATA,options.shared_catalog_gateway_cert,agentOperations,options.shared_catalog_universal_cert)
      : null;
    if(transport)process.stdout.write('KANBAN_CATALOG_PEERS '+JSON.stringify(transport.peerStatus)+'\n');
    if(transport)process.stdout.write('KANBAN_CATALOG_PUBLIC_CERT sha256='+transport.publicProof.fingerprint+
      ' cert_der_base64='+transport.publicProof.der+'\n');
    const server = await createSharedMcpServer({directory:path.join(DATA,'mcp-shared'),targets:allowedTargets,
      transport,
      domain,runWithCredentials:sharedAccess.run,sendJson:json,readJson,
      ...(sharedCatalog&&{catalog:{
        resolve:resolveSharedScope,
        list:async()=>sharedCatalog.list()
      }})
    });
    server.on('error', () => process.stderr.write('[central-kanban] shared MCP listener unavailable\n'));
    server.listen(8444,HOST);
    tlsMcp=server;
  } catch (error) {
    if(error?.peerStatus)process.stderr.write('KANBAN_CATALOG_PEERS '+JSON.stringify(error.peerStatus)+'\n');
    process.stderr.write('[central-kanban] shared MCP configuration unavailable\n');
  }
}

const MIME = new Map([
  ['.html', 'text/html; charset=utf-8'],
  ['.js', 'text/javascript; charset=utf-8'],
  ['.mjs', 'text/javascript; charset=utf-8'],
  ['.css', 'text/css; charset=utf-8'],
  ['.svg', 'image/svg+xml'],
  ['.png', 'image/png'],
  ['.ico', 'image/x-icon'],
  ['.woff2', 'font/woff2'],
  ['.json', 'application/json; charset=utf-8']
]);

async function serveStatic(pathname, req, res) {
  let relative;
  try { relative = pathname === '/' ? 'index.html' : decodeURIComponent(pathname.slice(1)); }
  catch { text(res, 400, 'Bad request'); return; }
  if (!relative || relative.split('/').includes('..') || relative.includes('\\')) {
    text(res, 404, 'Not found');
    return;
  }
  let file = path.resolve(DIST, relative);
  if (!file.startsWith(DIST + path.sep)) {
    text(res, 404, 'Not found');
    return;
  }
  let info;
  try { info = await stat(file); }
  catch {
    file = path.join(DIST, 'index.html');
    try { info = await stat(file); } catch { text(res, 503, 'Interface unavailable'); return; }
  }
  if (!info.isFile()) { text(res, 404, 'Not found'); return; }
  const body = await readFile(file);
  const type = MIME.get(path.extname(file).toLowerCase()) || 'application/octet-stream';
  res.writeHead(200, securityHeaders({ 'Content-Type': type, 'Cache-Control': 'no-store', 'Content-Length': body.length }));
  if (req.method === 'HEAD') res.end();
  else res.end(body);
}

const handleRequest = async (req, res) => {
  let requestUrl;
  try { requestUrl = new URL(req.url || '/', 'http://localhost'); }
  catch { text(res, 400, 'Bad request'); return; }
  const rawPath = requestUrl.pathname;
  const peer = req.socket.remoteAddress || '';

  if (rawPath === '/healthz' && isLoopbackPeer(peer)) { text(res, 200, 'ok'); return; }
  if (rawPath === '/internal/kanban-mcp') {
    if (mcpTlsRequested || !kanbanMcp || !isKanbanMcpPeer(peer) ||
        req.headers['x-ingress-path'] !== undefined || req.headers.origin !== undefined || requestUrl.search) {
      text(res, 404, 'Not found');
      return;
    }
    await kanbanMcp(req, res);
    return;
  }

  let pathname = rawPath;
  if (process.env.CENTRAL_KANBAN_INGRESS_MODE !== 'false') {
    if (!isIngressPeer(peer)) { text(res, 403, 'Ingress access only'); return; }
    const basePath = getIngressBasePath(req.headers['x-ingress-path']);
    if (!basePath) { text(res, 403, 'Valid Home Assistant Ingress session required'); return; }
    pathname = stripIngressPath(rawPath, basePath);
    if (pathname === null) { text(res, 404, 'Not found'); return; }
    if (rawPath === basePath) {
      res.writeHead(308, securityHeaders({ Location: basePath + '/', 'Cache-Control': 'no-store' }));
      res.end();
      return;
    }
    if (req.method !== 'GET' && req.method !== 'HEAD' && !(req.method === 'POST' && isAllowedPostPath(pathname))) {
      text(res, 405, 'Method not allowed', { Allow: 'GET, HEAD, POST' });
      return;
    }
  } else if (!isLoopbackPeer(peer)) {
    text(res, 403, 'Loopback access only');
    return;
  }

  if (vaultRead && !allowedVaultReadMethod(req.method)) {
    json(res, 405, {error:{code:'KANBAN_VAULT_READ_ONLY',message:'A conexão pelo cofre está em modo somente leitura.'}});
    return;
  }
  if (pathname.startsWith('/api/') && req.method !== 'GET' &&
      !(req.method === 'POST' && isAllowedPostPath(pathname))) {
    json(res, 405, { error: { code: 'METHOD_NOT_ALLOWED', message: 'Método não permitido.' } });
    return;
  }

  // Same trusted peer/session checks as the standalone app. No alternate
  // listener, token transport, or unauthenticated embedding convention.
  if (pathname === '/embedded/health' && req.method === 'GET') {
    json(res, 200, embeddedHealth); return;
  }
  if (pathname === '/embedded/' && (req.method === 'GET' || req.method === 'HEAD')) {
    try {
      const html = embeddedDocument(await readFile(path.join(DIST, 'index.html'), 'utf8'));
      res.writeHead(200, securityHeaders({'Content-Type':'text/html; charset=utf-8',
        'Cache-Control':'no-store','Content-Length':Buffer.byteLength(html)}));
      res.end(req.method === 'HEAD' ? undefined : html);
    } catch { text(res, 503, 'Interface unavailable'); }
    return;
  }

  if (pathname === '/api/health' || pathname === '/api/v1/health') {
    json(res, 200, {
      service: 'central-kanban',
      contract_version: '1.0',
      status: 'ok',
      capabilities: {
        ...(vaultRead && {vault_read_configured: true}),
        github_projects: Boolean(projectsToken || sharedAccess),
        repository_read: Boolean(readToken || sharedAccess),
        event_sync: eventSyncEnabled,
        mcp: Boolean(kanbanMcp),
        mcp_tls: Boolean(tlsMcp)
      },
      target_count: allowedTargets.length,
      observed_at: new Date().toISOString()
    });
    return;
  }

  if (pathname === '/api/v1/projects' && req.method === 'GET') {
    const refresh = requestUrl.searchParams.get('refresh')==='1';
    const projects = vaultRead ? await vaultRead.listTargets(refresh)
      : sharedCatalog ? await sharedCatalog.list({refresh}) : {targets:allowedTargets};
    json(res, 200, { contractVersion: '1.0', ...projects,
      catalogEnabled:Boolean(sharedCatalog || vaultRead && options.vault_read_use_project_catalog),
      readOnly:Boolean(vaultRead) });
    return;
  }

  if (pathname === '/api/v1/agent-events' && req.method === 'GET') {
    try {
      const projectId = requestUrl.searchParams.get('project') || '';
      if (projectId) await targetFor(projectId);
      const limit = Math.min(Math.max(Number(requestUrl.searchParams.get('limit') || 50), 1), 500);
      json(res, 200, { ...await ledger.listEvents({ projectId: projectId || undefined, limit }) });
    } catch (error) {
      json(res, error.status || 400, errorBody(error, 'AGENT_EVENTS_UNAVAILABLE'));
    }
    return;
  }

  if (pathname === '/api/v1/kanban/diagnostic' && req.method === 'POST') {
    if (!sameOrigin(req)) { json(res, 403, errorBody({ code: 'ORIGIN_NOT_ALLOWED', message: 'Origem não autorizada.' }, 'ORIGIN_NOT_ALLOWED')); return; }
    try {
      const input = await readJson(req, 10000);
      await targetFor(input?.projectId || '');
      json(res, 200, await projectKanban.diagnoseProjectLink({ projectId: input.projectId }));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_DIAGNOSTIC_FAILED')); }
    return;
  }

  if (pathname === '/api/v1/kanban/ensure' && req.method === 'POST') {
    if (!sameOrigin(req)) { json(res, 403, errorBody({ code: 'ORIGIN_NOT_ALLOWED', message: 'Origem não autorizada.' }, 'ORIGIN_NOT_ALLOWED')); return; }
    try {
      const input = await readJson(req, 10000);
      await targetFor(input?.projectId || '');
      const setup=await projectKanban.ensureBoard({projectId:input.projectId,refresh:input.refresh===true});
      json(res,200,{...setup,provisionAvailable:Boolean(sharedCatalog&&setup.action==='not_found')});
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_SETUP_FAILED')); }
    return;
  }

  if(pathname==='/api/v1/kanban/provision'&&req.method==='POST'){
    if(!sameOrigin(req)||!sharedCatalog||!sharedDomain){
      json(res,403,{error:{code:'KANBAN_PROVISION_NOT_AUTHORIZED',message:'Criação automática indisponível.'}});return;
    }
    try{
      const input=await readJson(req,512);
      if(!input||Object.keys(input).join(',')!=='projectId'||typeof input.projectId!=='string')
        throw Object.assign(Error('Projeto inválido.'),{status:400,code:'INVALID_PROJECT'});
      const target=await resolveSharedScope(input.projectId);
      const operationId='ensure-'+createHash('sha256').update(target.repositoryId).digest('hex');
      const result=await sharedDomain.dispatch({...target,actor:OWNER,expiresAt:Date.now()+120000,
        operations:['ensure_board']},'ensure_board',{operationId});
      if(['confirmed','already_present'].includes(result.status)){
        json(res,200,{verified:true,boardId:result.boardId});return;
      }
      json(res,409,{error:{code:result.reason||'KANBAN_PROVISION_UNCONFIRMED',
        message:'A criação ou associação não foi confirmada pelo GitHub. Atualize o quadro antes de tentar novamente.'}});
    }catch(error){json(res,error.status||502,errorBody(error,'KANBAN_PROVISION_FAILED'));}
    return;
  }

  if (pathname === '/api/v1/kanban' && req.method === 'GET') {
    try {
      const projectId = requestUrl.searchParams.get('project') || '';
      if (!vaultRead) await targetFor(projectId);
      if (!vaultRead && requestUrl.searchParams.get('refresh') === '1') projectKanban.invalidateCache();
      json(res, 200, await (vaultRead || projectKanban).getBoard({
        projectId,
        boardId: requestUrl.searchParams.get('board') || null
      }));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_UNAVAILABLE')); }
    return;
  }

  if (pathname === '/api/v1/kanban/card' && req.method === 'GET') {
    if (vaultRead) {
      json(res, 403, {error:{code:'KANBAN_VAULT_BOARD_ONLY',message:'Este vínculo permite somente consultar o quadro.'}});
      return;
    }
    try {
      const projectId = requestUrl.searchParams.get('project') || '';
      await targetFor(projectId);
      json(res, 200, await projectKanban.getCard({
        projectId,
        boardId: requestUrl.searchParams.get('board') || '',
        itemId: requestUrl.searchParams.get('item') || ''
      }));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_CARD_UNAVAILABLE')); }
    return;
  }

  if (pathname === '/api/v1/kanban/move' && req.method === 'POST') {
    if (!sameOrigin(req)) { json(res, 403, errorBody({ code: 'ORIGIN_NOT_ALLOWED', message: 'Origem não autorizada.' }, 'ORIGIN_NOT_ALLOWED')); return; }
    try {
      const input = await readJson(req, 30000);
      await targetFor(input?.projectId || '');
      json(res, 200, await projectKanban.moveCard(input));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_MOVE_FAILED')); }
    return;
  }

  if (pathname === '/api/v1/kanban/columns' && req.method === 'POST') {
    if (!sameOrigin(req)) { json(res, 403, errorBody({ code: 'ORIGIN_NOT_ALLOWED', message: 'Origem não autorizada.' }, 'ORIGIN_NOT_ALLOWED')); return; }
    try {
      const input = await readJson(req, 30000);
      await targetFor(input?.projectId || '');
      json(res, 200, await projectKanban.updateColumns(input));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_COLUMNS_UPDATE_FAILED')); }
    return;
  }

  if (pathname === '/api/v1/kanban/reorder' && req.method === 'POST') {
    if (!sameOrigin(req)) { json(res, 403, errorBody({ code: 'ORIGIN_NOT_ALLOWED', message: 'Origem não autorizada.' }, 'ORIGIN_NOT_ALLOWED')); return; }
    try {
      const input = await readJson(req, 30000);
      await targetFor(input?.projectId || '');
      json(res, 200, await projectKanban.reorderCard(input));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_REORDER_FAILED')); }
    return;
  }

  if (pathname === '/api/v1/kanban/cards' && req.method === 'POST') {
    if (!sameOrigin(req)) { json(res, 403, errorBody({ code: 'ORIGIN_NOT_ALLOWED', message: 'Origem não autorizada.' }, 'ORIGIN_NOT_ALLOWED')); return; }
    try {
      const input = await readJson(req, 30000);
      await targetFor(input?.projectId || '');
      json(res, 201, await projectKanban.createCard(input));
    } catch (error) { json(res, error.status || 502, errorBody(error, 'KANBAN_CARD_CREATE_FAILED')); }
    return;
  }

  if (pathname.startsWith('/api/')) {
    json(res, 404, { error: { code: 'API_NOT_FOUND', message: 'Endpoint não encontrado.' } });
    return;
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    text(res, 405, 'Method not allowed', { Allow: 'GET, HEAD' });
    return;
  }
  await serveStatic(pathname, req, res).catch(() => text(res, 500, 'Internal server error'));
};
const server=http.createServer((req,res)=>{
 const action=()=>handleRequest(req,res);
 (sharedAccess?sharedAccess.run(action):action()).catch(()=>{
  if(res.headersSent)res.destroy();
  else text(res,500,'Internal server error');
 });
});

server.on('error', error => process.stderr.write('[central-kanban] http server error: ' + (error?.code || 'unknown') + '\n'));
server.listen(PORT, HOST, () => process.stdout.write('[central-kanban] started on ' + HOST + ':' + PORT + ' targets=' + allowedTargets.length + '\n'));
if (agentEventPoller) agentEventPoller.start();

async function shutdown() {
  agentEventPoller?.stop();
  await new Promise(resolve => server.close(resolve));
  if (tlsMcp) await new Promise(resolve => tlsMcp.close(resolve));
}
process.once('SIGTERM', () => { void shutdown().finally(() => process.exit(0)); });
process.once('SIGINT', () => { void shutdown().finally(() => process.exit(0)); });
