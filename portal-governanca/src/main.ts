import {mountCredentialOperations} from "./credential-operations";
import {runCredentialOperation} from "./api/client";
import '@mmcromero/ds-tokens/css';
import '@mmcromero/ds-components/styles.css';
import '@mmcromero/ds-components';
import {
  getPortfolio,
  getProjectOpenIssues,
  getRepositoryCatalog,
  getRepositorySnapshot,
  registerProject,
  quickRegisterProject,
  unregisterProject,
  getSupervisorInventory,
  getN8nOverview,
  getPortalRecords,
  getProjectPortfolioSummaries,
  getBuildEvidence,
  appendPortalRecord,
  getAgentEvents,
  getMissions,
  createMission,
  getProjectTimeline,
  collectProjectTimeline,
  endProjectTimeline,
  cancelProjectTimeline,
  type ProjectTimelineResponse,
  type ProjectOpenIssues,
  getSystemStatus,
  getCredentialCatalog,
  saveCredential,
  storeCredential,
  setCredentialStatus as updateCredentialStatusApi,
  storeKanbanCredential,
  type CredentialCatalog,
  type CredentialRecord,
  type CredentialInput,
  type CredentialStatus,
  type PortalLedger,
  type PortalRecord,
  type BuildEvidence,
  type PortfolioSnapshot,
  type RepoSnapshot,
  type Project,
  type RepositoryCatalog,
  type RepositoryCatalogItem,
  type SupervisorInventory,
  type N8nOverview,
  type AgentEvent,
  type AgentEventsResponse,
  type MissionsResponse,
  type SystemStatus
} from './api/client';
import { credentialCatalogPage, type CredentialFilter } from './credential-catalog';
import { applyExternalProfileOperation } from './api/client';
import { mountExternalProfiles } from './external-profiles';
import { mountKanbanCredentialIntake } from './kanban-credential-intake';
import { getProjectAge } from './project-age';
import { getProjectStatus, productStatusLabels, deliveryPhaseLabels, type ProjectLifecycleStatus, type DeliveryPhase } from './project-status';
import { buildClaudeProjectChatUrl, buildMuseProjectChatUrl, buildProjectChatUrl } from './project-chat-link';
import { orderRegisteredRepositories } from './repository-catalog-order';
import { applyRepositoryActionToCatalog, applyRepositoryCatalogToPortfolioSnapshot } from './repository-catalog-state';
import { recordsForArea, recordSourceLabel } from './record-views';
import { projectResourcesFor } from './data/project-resources';
import { parsePortalHash, buildPortalHash, projectIdsMatch, runnerProjectId, type PortalView, type ProjectSection } from './project-navigation';
import { mountTools } from './tools-view';
import { mountForjaMonitor } from './forja-monitor';
import './styles.css';

type View = PortalView;

const nav: { id: View; label: string }[] = [
  { id: 'overview', label: 'Visão geral' },
  { id: 'projects', label: 'Portfólio' },
  { id: 'missions', label: 'Missões' },
  { id: 'executions', label: 'Execuções' },
  { id: 'agents', label: 'Centro de comando' },
  { id: 'automations', label: 'Automações' },
  { id: 'environments', label: 'Ambientes' },
  { id: 'credentials', label: 'Credenciais' },
  { id: 'tools', label: 'Ferramentas' }
];

const app = document.querySelector<HTMLDivElement>('#app');
app?.addEventListener('load', event => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement) || !image.matches('[data-project-logo]') || !image.naturalWidth) return;
  const brand = image.parentElement;
  if (!brand) return;
  brand.classList.add('has-project-image');
}, true);
if (!app) throw new Error('Elemento #app não encontrado.');

const initialRoute = parsePortalHash(window.location.hash);
let view: View = initialRoute.view;
let selectedToolId:string|null=initialRoute.toolId??null;
let toolsMount:{id:string|null,dispose:()=>void}|null=null;
let projectKanbanMount:{key:string,dispose:()=>void}|null=null;
let forjaMonitorDispose:(()=>void)|null=null;
let forjaMonitorKey:string|null=null;
let contextProjectId: string | null = initialRoute.projectId;
let projectSection: ProjectSection = initialRoute.section;
let selected: Project | null = null;
let snapshot: PortfolioSnapshot | null = null;
let loading = false;
let lastError: string | null = null;
let lastErrorCode: string | null = null;
let lastChecked: string | null = null;

let catalog: RepositoryCatalog | null = null;
let catalogLoading = false;
let catalogError: string | null = null;
let registering = false;
let registerMessage: string | null = null;
let registerError: string | null = null;
const repositoryActionsInFlight = new Set<string>();
const repositoryHydrationRevision = new Map<string,number>();
let repositoryActionMessage: string | null = null;
let repositoryActionError: string | null = null;

let supervisorSnapshot: SupervisorInventory | null = null;
let supervisorLoading = false;
let supervisorError: string | null = null;

let n8nSnapshot: N8nOverview | null = null;
let n8nLoading = false;
let n8nError: string | null = null;

let ledgerSnapshot: PortalLedger | null = null;
let ledgerLoading = false;
let ledgerRequestVersion = 0;
let ledgerError: string | null = null;
let ledgerSaving = false;
let ledgerMessage: string | null = null;
let buildEvidenceSnapshot: BuildEvidence | null = null;
let buildEvidenceLoading = false;
let buildEvidenceError: string | null = null;

let agentSnapshot: AgentEventsResponse | null = null;
let agentLoading = false;
let agentRequestVersion = 0;
let agentError: string | null = null;

let missionsSnapshot: MissionsResponse | null = null;
let missionsLoading = false;
let missionsRequestVersion = 0;
let missionsError: string | null = null;
let missionSubmitting = false;
let missionDraft = "";
let missionMessage: string | null = null;
let missionError: string | null = null;

let timelineSnapshot: ProjectTimelineResponse | null = null;
let timelineProjectId: string | null = null;
let timelineLoading = false;
let timelineError: string | null = null;
let timelineServerOffset = 0;
const projectTimelineCards = new Map<string, ProjectTimelineResponse>();
let projectTimelineCardsLoading = false;
let projectCardSummariesLoaded = false;
let projectStatusRecords: PortalRecord[] = [];

let statusSnapshot: SystemStatus | null = null;
let statusLoading = false;

let credentialsSnapshot: CredentialCatalog | null = null;
let credentialsLoading = false;
let credentialsRequestVersion = 0;
let credentialsError: string | null = null;
let credentialsMessage: string | null = null;
let credentialsSaving = false;
let credentialsDraft: CredentialRecord | null = null;
let credentialsFormOpen = false;
let credentialsFilter: CredentialFilter = { q: '', status: '', type: '' };

const projects = () => snapshot?.projects ?? [];

function syncRoute() {
  const hash = buildPortalHash({ view, projectId: view === 'register' ? null : contextProjectId, section: projectSection, toolId: selectedToolId });
  if (window.location.hash !== hash) window.history.pushState(null, '', window.location.pathname + window.location.search + hash);
}

function activeProject(): Project | null {
  return selected || (contextProjectId ? projects().find(p => p.id === contextProjectId) || null : null);
}

function projectContextSelector(): string {
  const missing = contextProjectId && !projects().some(p => p.id === contextProjectId) ? '<option value="' + esc(contextProjectId) + '" selected disabled>Projeto não encontrado · ' + esc(contextProjectId) + '</option>' : '';
  const options = ['<option value="">Todos os projetos</option>', missing, ...projects().map(p =>
    '<option value="' + esc(p.id) + '" ' + (contextProjectId === p.id ? 'selected' : '') + '>' + esc(p.name) + '</option>'
  )].join('');
  return '<div class="project-context"><select aria-label="Contexto universal de projeto" data-project-context>' + options + '</select></div>';
}

function restoreRouteFromHash() {
  if (window.location.hash === '#main-content') return;
  const route = parsePortalHash(window.location.hash);
  view = route.view;
  selectedToolId=route.toolId??null;
  contextProjectId = route.projectId;
  projectSection = route.section;
  selected = contextProjectId ? projects().find(p => p.id === contextProjectId) || null : null;
  render();
  if ((view === 'register' || (view === 'projects' && !selected)) && !catalog && !catalogLoading) void loadCatalog();
  if (selected && view === 'projects') void loadTimeline(selected.id);
  if (['homologation', 'evidence', 'decisions'].includes(projectSection) && selected) void loadRecords(selected.id);
  if (view === 'agents') void loadAgentEvents(contextProjectId || undefined);
  if (view === 'missions') void loadMissions(contextProjectId || undefined);
  if (view === 'credentials') void loadCredentials();
  if (view === 'environments' || (view === 'projects' && projectSection === 'environments')) void loadSupervisor(false);
  if (view === 'automations' || (view === 'projects' && projectSection === 'resources')) void loadN8n(false);
  if (view === 'projects' && selected?.id === 'portal-governanca' && projectSection === 'homologation' && !buildEvidenceSnapshot) void loadBuildEvidence();
}


const esc = (s: string) =>
  s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] ?? c));
const date = (v?: string | null) =>
  v ? new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(v)) : 'Não informado';

function isStale(isoDate?: string | null, maxHours = 1): boolean {
  if (!isoDate) return true;
  const diffMs = Date.now() - new Date(isoDate).getTime();
  return diffMs > maxHours * 3600 * 1000;
}

function repoFor(name: string): RepoSnapshot | null {
  for (const p of projects()) for (const r of p.repositories) if (r.fullName === name) return r.snapshot ?? null;
  return null;
}

function label(status?: string) {
  return (
    ({
      ok: 'Consultado',
      partial: 'Parcial',
      unavailable: 'Indisponível',
      not_found_or_no_access: 'Não encontrado / sem acesso',
      not_queried: 'Não consultado'
    } as Record<string, string>)[status || ''] || 'Não verificado'
  );
}

function variant(status?: string) {
  return status === 'ok'
    ? 'success'
    : status === 'partial'
    ? 'warning'
    : ['unavailable', 'not_found_or_no_access'].includes(status || '')
    ? 'error'
    : 'neutral';
}

function eventBadge(type: string): { variant: string; label: string } {
  switch (type) {
    case 'inicio':
      return { variant: 'info', label: 'Início' };
    case 'atualizacao':
      return { variant: 'warning', label: 'Atualização' };
    case 'conclusao':
      return { variant: 'success', label: 'Conclusão' };
    case 'impedimento':
      return { variant: 'error', label: 'Impedimento' };
    case 'bastao':
      return { variant: 'neutral', label: 'Passagem de bastão' };
    default:
      return { variant: 'neutral', label: type };
  }
}

function repoMarkup(ref: { fullName: string; role: string; path?: string }) {
  const d = repoFor(ref.fullName);
  if (!d)
    return (
      '<div class="repo-row"><div><strong>' +
      esc(ref.fullName) +
      '</strong><small>' +
      esc(ref.role) +
      (ref.path ? ' · ' + esc(ref.path) : '') +
      '</small></div><ds-badge variant="warning">Aguardando consulta</ds-badge></div>'
    );
  const c = d.latestCommit,
    r = d.latestWorkflowRun,
    rel = d.latestRelease;
  const branches = (d.branches || [])
    .slice(0, 6)
    .map(b => '<span><b>' + esc(b.name) + '</b> ' + esc((b.sha || '').slice(0, 7)) + '</span>')
    .join('');
  const issues = (d.openIssues || [])
    .slice(0, 5)
    .map(i => '<li><a href="' + esc(i.url) + '" target="_blank" rel="noopener noreferrer">#' + i.number + ' ' + esc(i.title) + '</a></li>')
    .join('');
  const pulls = (d.openPulls || [])
    .slice(0, 5)
    .map(p => '<li><a href="' + esc(p.url) + '" target="_blank" rel="noopener noreferrer">#' + p.number + ' ' + esc(p.title) + '</a>' + (p.draft ? ' · rascunho' : '') + '</li>')
    .join('');
  return (
    '<article class="repo-card"><div class="repo-top"><div><a href="' +
    esc(d.htmlUrl || 'https://github.com/' + ref.fullName) +
    '" target="_blank" rel="noopener noreferrer">' +
    esc(ref.fullName) +
    '</a><small>' +
    esc(ref.role) +
    (ref.path ? ' · ' + esc(ref.path) : '') +
    '</small></div><ds-badge variant="' +
    variant(d.status) +
    '">' +
    label(d.status) +
    '</ds-badge></div>' +
    '<div class="repo-facts"><span>Branch padrão: <b>' +
    esc(d.defaultBranch || '—') +
    '</b></span><span>Branches listadas: <b>' +
    (d.branches?.length ?? '—') +
    (d.branchesTruncated ? '+' : '') +
    '</b></span><span>Issues listadas: <b>' +
    (d.openIssues?.length ?? '—') +
    (d.openIssuesTruncated ? '+' : '') +
    '</b></span><span>PRs listados: <b>' +
    (d.openPulls?.length ?? '—') +
    (d.openPullsTruncated ? '+' : '') +
    '</b></span></div>' +
    '<div class="repo-facts"><span>Último commit: <b>' +
    (c ? esc(c.sha.slice(0, 7)) : '—') +
    '</b></span><span>Workflow: <b>' +
    (r ? esc(r.conclusion || r.status) : d.workflowRunState === 'empty' ? 'Nenhuma execução' : 'Não verificado') +
    '</b></span><span>Release estável: <b>' +
    (rel ? '<a href="' + esc(rel.url) + '" target="_blank" rel="noopener noreferrer">' + esc(rel.tag) + '</a>' : d.releaseState === 'empty' ? 'Nenhuma release' : 'Não verificada') +
    '</b></span></div>' +
    (c ? '<p class="repo-detail"><a href="' + esc(c.url) + '" target="_blank" rel="noopener noreferrer">' + esc(c.message) + '</a> · ' + date(c.date) + '</p>' : '') +
    (r ? '<p class="repo-detail">Última execução: <a href="' + esc(r.url) + '" target="_blank" rel="noopener noreferrer">' + esc(r.name || 'Workflow') + '</a> · ' + esc(r.status) + ' / ' + esc(r.conclusion || 'sem conclusão') + ' · ' + date(r.updatedAt) + '</p>' : '') +
    (branches ? '<details class="repo-details"><summary>Branches e SHAs</summary><div class="repo-facts">' + branches + '</div></details>' : '') +
    (issues ? '<details class="repo-details"><summary>Issues abertas (até 5 exibidas)</summary><ul>' + issues + '</ul></details>' : '') +
    (pulls ? '<details class="repo-details"><summary>Pull requests abertos (até 5 exibidos)</summary><ul>' + pulls + '</ul></details>' : '') +
    (d.errors?.length ? '<p class="repo-error">' + d.errors.map(e => esc(e.message)).join(' · ') + '</p>' : '') +
    '</article>'
  );
}

async function loadProjectCardSummaries(force = false) {
  if (projectTimelineCardsLoading || (projectCardSummariesLoaded && !force)) return;
  projectTimelineCardsLoading = true;
  render();
  try {
    const data = await getProjectPortfolioSummaries();
    for (const [projectId, events] of Object.entries(data.eventsByProject)) {
      if (!events.length) continue;
      projectTimelineCards.set(projectId, {
        events, total: events.length, integrity: data.integrity, lastHash: data.lastHash,
        serverNow: data.serverNow, timeZone: data.timeZone
      });
    }
    projectStatusRecords = [...(data.lifecycleRecords ?? []), ...data.records];
    if (data.serverNow) timelineServerOffset = Date.parse(data.serverNow) - Date.now();
    projectCardSummariesLoaded = true;
  } catch {
    // Mantém o último resumo válido; a próxima atualização poderá tentar novamente.
  } finally {
    projectTimelineCardsLoading = false;
    render();
  }
}

function projectLogoMarkup(p: Project, large = false): string {
  const marks: Record<string, { initials: string; tone: string }> = {
    'portal-governanca': { initials: 'PG', tone: 'blue' }, avisaqui: { initials: 'AV', tone: 'orange' },
    'artesao-digital': { initials: 'AD', tone: 'navy' }, 'factory-runner': { initials: 'FR', tone: 'cyan' },
    'design-system': { initials: 'DS', tone: 'violet' }, 'central-editorial': { initials: 'CE', tone: 'rose' }
  };
  const fallback = p.name.trim().split(/[ ]+/).slice(0, 2).map(part => part[0] || '').join('').toUpperCase();
  const mark = marks[p.id] || { initials: fallback || 'PR', tone: 'neutral' };
  const image = !large && /^[a-z0-9][a-z0-9_-]{0,119}$/i.test(p.id)
    ? '<img data-project-logo src="api/v1/portfolio/logos/' + encodeURIComponent(p.id) + '.png" alt="" aria-hidden="true" width="240" height="112" loading="lazy" decoding="async">'
    : '';
  return '<span class="project-logo ' + (large ? 'project-logo-lg ' : '') + 'tone-' + mark.tone + '" aria-hidden="true"><span>' + esc(mark.initials) + '</span>' + image + '</span>';
}

function projectChatUrl(p: Project, lifecycle: ReturnType<typeof getProjectStatus>, ageLabel: string, issueLookup: ProjectOpenIssues): string {
  const relevantRepositories = p.repositories.slice(0, 12);
  const byRepository = new Map(issueLookup.repositories.map(item => [item.fullName, item] as const));
  const expectedRepositories = [...new Set(relevantRepositories.map(item => item.fullName))];
  if (
    issueLookup.projectId !== p.id ||
    !Number.isFinite(Date.parse(issueLookup.checkedAt)) ||
    issueLookup.repositories.length !== expectedRepositories.length ||
    byRepository.size !== expectedRepositories.length ||
    expectedRepositories.some(fullName => !byRepository.has(fullName)) ||
    issueLookup.repositories.some(item =>
      !Number.isSafeInteger(item.totalOpenIssues) ||
      item.totalOpenIssues < 0 ||
      item.totalOpenIssues < item.issues.length ||
      typeof item.truncated !== 'boolean' ||
      item.truncated !== (item.totalOpenIssues > item.issues.length) ||
      item.state !== (item.totalOpenIssues > 0 ? 'available' : 'empty') ||
      item.issues.some(issue =>
        !Number.isSafeInteger(issue.number) ||
        issue.state !== 'open' ||
        typeof issue.title !== 'string' ||
        typeof issue.url !== 'string' ||
        !Number.isFinite(Date.parse(issue.createdAt)) ||
        !Number.isFinite(Date.parse(issue.updatedAt)) ||
        typeof issue.summary !== 'string' ||
        !Array.isArray(issue.labels)
      )
    )
  ) {
    throw new Error('A consulta atual de Issues abertas não corresponde aos repositórios do projeto ou veio incompleta.');
  }
  const openIssues = issueLookup.repositories.flatMap(repository =>
    repository.issues.map(issue => ({ ...issue, repository: repository.fullName }))
  ).sort((a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt));
  const totalOpenIssues = issueLookup.repositories.reduce((sum, item) => sum + item.totalOpenIssues, 0);
  return buildProjectChatUrl({
    id: p.id, name: p.name, domain: p.domain, summary: p.summary,
    status: lifecycle.label, statusReason: lifecycle.reason + ' Fase atual: ' + lifecycle.phaseLabel + '. ' + lifecycle.phaseReason, age: ageLabel,
    issueCheckedAt: issueLookup.checkedAt,
    repositories: relevantRepositories,
    totalRepositories: p.repositories.length,
    openIssues,
    totalOpenIssues
  });
}

function setProjectChatFeedback(button: HTMLElement, message: string | null): void {
  const feedback = button.parentElement?.querySelector<HTMLElement>('[data-chat-feedback]');
  if (!feedback) return;
  feedback.textContent = message || '';
  feedback.hidden = !message;
}

function setProjectChatLoading(button: HTMLElement, isLoading: boolean): void {
  const label = button.querySelector<HTMLElement>('.project-chat-label');
  const arrow = button.querySelector<HTMLElement>('.project-chat-arrow');
  if (isLoading) button.setAttribute('loading', '');
  else button.removeAttribute('loading');
  if (label) label.textContent = isLoading ? 'Consultando Issues abertas…' : 'Iniciar conversa';
  if (arrow) arrow.hidden = isLoading;
  button.setAttribute(
    'aria-label',
    isLoading ? 'Consultando Issues abertas no GitHub' : button.dataset.chatAriaLabel || 'Iniciar conversa'
  );
}

function openProjectChatPreparationTab(): Window | null {
  const tab = window.open('about:blank', '_blank');
  if (!tab) return null;
  try {
    tab.opener = null;
    const doc = tab.document;
    doc.title = 'Preparando conversa';
    const style = doc.createElement('style');
    style.textContent = '@keyframes portal-chat-spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.portal-chat-spinner{animation:none;border-top-color:#075ee8}}';
    doc.head.append(style);
    const content = doc.createElement('main');
    content.setAttribute('role', 'status');
    content.setAttribute('aria-live', 'polite');
    content.style.cssText = 'min-height:100vh;display:flex;align-items:center;justify-content:center;gap:.75rem;padding:1.5rem;box-sizing:border-box;font:600 1rem system-ui,sans-serif;color:#172033;background:#f3f6fb;text-align:center';
    const spinner = doc.createElement('span');
    spinner.className = 'portal-chat-spinner';
    spinner.setAttribute('aria-hidden', 'true');
    spinner.style.cssText = 'width:1.2rem;height:1.2rem;border:3px solid #d5dfed;border-top-color:#075ee8;border-radius:50%;animation:portal-chat-spin .8s linear infinite;flex:none';
    const message = doc.createElement('span');
    message.textContent = 'Preparando conversa: consultando Issues abertas no GitHub…';
    content.append(spinner, message);
    doc.body.style.margin = '0';
    doc.body.replaceChildren(content);
    return tab;
  } catch {
    try { tab.close(); } catch {}
    return null;
  }
}

async function prepareProjectChat(button: HTMLElement, tab: Window, projectId: string): Promise<void> {
  try {
    const project = projects().find(item => item.id === projectId);
    if (!project) throw new Error('Projeto não encontrado no Portfólio atual. Atualize o Portal e tente novamente.');
    const issueLookup = await getProjectOpenIssues(projectId);
    if (tab.closed) {
      setProjectChatFeedback(button, 'A aba de preparação foi fechada antes de concluir a consulta. Clique novamente.');
      return;
    }
    const timeline = projectTimelineCards.get(project.id);
    const now = new Date(Date.now() + timelineServerOffset).toISOString();
    const age = getProjectAge(timeline?.events ?? [], now);
    const ageLabel = !timeline ? 'Histórico será carregado ao abrir o projeto' : age.days === null ? 'Início não identificado' : (age.confidence === 'estimated' ? 'Aproximadamente ' : '') + age.days.toLocaleString('pt-BR') + ' dias' + (age.ended ? ' até o encerramento' : ' de existência');
    const lifecycle = getProjectStatus(project.id, project.repositories.map(ref => repoFor(ref.fullName)).filter((repo): repo is RepoSnapshot => Boolean(repo)), projectStatusRecords, timeline?.events ?? [], now);
    const chatUrl = projectChatUrl(project, lifecycle, ageLabel, issueLookup);
    tab.location.replace(chatUrl);
  } catch (error) {
    try { if (!tab.closed) tab.close(); } catch {}
    const detail = error instanceof Error ? error.message : 'Falha desconhecida.';
    setProjectChatFeedback(button, 'Não foi possível consultar as Issues abertas no GitHub. Nenhuma conversa foi aberta. ' + detail);
  } finally {
    setProjectChatLoading(button, false);
  }
}

function startProjectChat(button: HTMLElement): void {
  if (button.hasAttribute('loading')) return;
  const projectId = button.dataset.projectId || '';
  if (!projectId) {
    setProjectChatFeedback(button, 'Projeto não identificado. Atualize o Portal e tente novamente.');
    return;
  }
  const tab = openProjectChatPreparationTab();
  if (!tab) {
    setProjectChatFeedback(button, 'O navegador bloqueou a nova aba. Permita pop-ups para o Portal e tente novamente.');
    return;
  }
  setProjectChatFeedback(button, null);
  setProjectChatLoading(button, true);
  void prepareProjectChat(button, tab, projectId);
}


const aiBrandIcons: Record<string, string> = {
  chatgpt: '<svg viewBox="0 0 24 24" fill="none" stroke="#10a37f" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6L5.6 18.4"/></svg>',
  claude: '<svg viewBox="0 0 24 24" fill="#d97757" aria-hidden="true"><path d="M12 2l2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z"/></svg>',
  muse: '<svg viewBox="0 0 24 24" fill="none" stroke="#7c3aed" stroke-width="2.4" aria-hidden="true"><path d="M4 20V6l8 8 8-8v14"/></svg>'
};

function claudeChatLinkMarkup(p: Project, extraClass = ''): string {
  const href = buildClaudeProjectChatUrl({ id: p.id, name: p.name, repositories: p.repositories });
  const label = extraClass ? 'Iniciar conversa com o Claude ↗' : aiBrandIcons.claude + '<span>Claude</span>';
  return '<a class="project-chat-link ai-chat-link' + extraClass + '" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" aria-label="Iniciar conversa com o Claude sobre ' + esc(p.name) + '">' + label + '</a>';
}

function museChatLinkMarkup(p: Project): string {
  const href = buildMuseProjectChatUrl({ id: p.id, name: p.name, repositories: p.repositories });
  return '<a class="project-chat-link ai-chat-link" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" aria-label="Iniciar conversa com o Muse sobre ' + esc(p.name) + '">' + aiBrandIcons.muse + '<span>Muse</span></a>';
}

function projectLifecycleFor(p: Project) {
  const timeline = projectTimelineCards.get(p.id);
  return getProjectStatus(p.id, p.repositories.map(ref => repoFor(ref.fullName)).filter((repo): repo is RepoSnapshot => Boolean(repo)),
    projectStatusRecords, timeline?.events ?? [], new Date(Date.now() + timelineServerOffset).toISOString());
}

function projectLifecycleBadges(lifecycle: ReturnType<typeof getProjectStatus>) {
  return '<div class="project-status-row" aria-label="Estado do produto e fase da entrega">' +
    '<div class="project-status-dimension" title="' + esc(lifecycle.reason) + '"><small>Produto</small><ds-badge variant="' + lifecycle.variant + '">' + esc(lifecycle.label) + '</ds-badge></div>' +
    '<div class="project-status-dimension" title="' + esc(lifecycle.phaseReason) + '"><small>Entrega atual</small><ds-badge variant="' + lifecycle.phaseVariant + '">' + esc(lifecycle.phaseLabel) + '</ds-badge></div></div>';
}
function projectLifecycleDetail(p: Project) {
  const lifecycle=projectLifecycleFor(p);
  return '<ds-card class="project-lifecycle-detail"><h3>Estado do produto e entrega atual</h3>' +
    projectLifecycleBadges(lifecycle) + '<p>' + esc(lifecycle.reason) + '</p>' +
    (lifecycle.evidenceAt ? '<small class="repo-detail">Evidência observada em ' + esc(date(lifecycle.evidenceAt)) +
      (lifecycle.version ? ' · Versão de referência ' + esc(lifecycle.version) : '') + '</small>' : '') +
    (lifecycle.sourceUrl ? '<p><a href="' + esc(lifecycle.sourceUrl) + '" target="_blank" rel="noopener noreferrer">Abrir fonte da evidência ↗</a></p>' : '') +
    (lifecycle.phaseReason !== lifecycle.reason ? '<p class="repo-detail">Entrega atual: ' + esc(lifecycle.phaseReason) + '</p>' : '') +
    (lifecycle.phaseEvidenceAt && lifecycle.phaseEvidenceAt !== lifecycle.evidenceAt ? '<small class="repo-detail">Fase observada em ' + esc(date(lifecycle.phaseEvidenceAt)) + '</small>' : '') +
    (lifecycle.phaseSourceUrl && lifecycle.phaseSourceUrl !== lifecycle.sourceUrl ? '<p><a href="' + esc(lifecycle.phaseSourceUrl) + '" target="_blank" rel="noopener noreferrer">Abrir evidência da entrega atual ↗</a></p>' : '') +
    '<p class="repo-detail">Commits, pull requests e workflows são atividades do repositório. Não alteram automaticamente o estado do produto.</p></ds-card>';
}

function projectLifecycleForm(p: Project) {
  const lifecycle=projectLifecycleFor(p);
  if (lifecycle.status==='cancelled'||lifecycle.status==='finished') return '<ds-card><p>Projeto encerrado ou cancelado por decisão registrada. O histórico terminal permanece preservado.</p></ds-card>';
  const statuses: ProjectLifecycleStatus[] = ['development','homologation','operation','paused','discontinued','unknown'];
  const phases: DeliveryPhase[] = ['development','testing','homologation','maintenance','paused','complete','unknown'];
  const option=(key:string,label:string,current:string)=>'<option value="'+key+'" '+(current===key?'selected':'')+'>'+esc(label)+'</option>';
  return '<ds-card><h3>Registrar estado e fase</h3><form class="registration-form" data-lifecycle-form>' +
    '<input name="projectId" type="hidden" value="'+esc(p.id)+'">' +
    '<p class="repo-detail">Decisão do proprietário baseada em evidência. Um produto pode estar em operação enquanto uma melhoria é desenvolvida ou testada. Operação exige evidência real do ambiente, não apenas um build.</p>' +
     '<label for="lifecycle-status">Estado do produto</label><select id="lifecycle-status" name="productStatus"><option value="">Manter estado atual</option>'+statuses.map(key=>option(key,productStatusLabels[key],'')).join('')+'</select>' +
     '<label for="lifecycle-phase">Fase da entrega atual</label><select id="lifecycle-phase" name="deliveryPhase"><option value="">Manter fase atual</option>'+phases.map(key=>option(key,deliveryPhaseLabels[key],'')).join('')+'</select>' +
    '<label for="lifecycle-summary">Justificativa e escopo comprovado</label><textarea id="lifecycle-summary" name="summary" rows="4" maxlength="2000" required placeholder="O que está comprovado e o que falta?"></textarea>' +
    '<label for="lifecycle-source">URL da fonte da evidência ou decisão (HTTPS)</label><input id="lifecycle-source" type="url" name="sourceUrl" maxlength="500" required placeholder="https://...">' +
    '<label for="lifecycle-observed">Data e hora da observação (horário local)</label><input id="lifecycle-observed" type="datetime-local" name="observedAt" required>' +
    '<label for="lifecycle-environment">Ambiente (obrigatório para operação)</label><input id="lifecycle-environment" name="environment" maxlength="80">' +
    '<label for="lifecycle-version">Versão ou referência (opcional)</label><input id="lifecycle-version" name="version" maxlength="64">' +
    '<label for="lifecycle-responsible">Responsável humano</label><input id="lifecycle-responsible" name="responsible" maxlength="80" required>' +
    '<div class="registration-actions"><button type="submit" class="primary-action" '+(ledgerSaving?'disabled':'')+'>'+(ledgerSaving?'Registrando…':'Registrar estado e fase')+'</button></div>' +
    '<small>A decisão anterior continuará preservada no histórico imutável.</small></form></ds-card>';
}

function projectCard(p: Project) {
  const timeline = projectTimelineCards.get(p.id);
  const now = new Date(Date.now() + timelineServerOffset).toISOString();
  const age = getProjectAge(timeline?.events ?? [], now);
  const lifecycle = getProjectStatus(p.id, p.repositories.map(ref => repoFor(ref.fullName)).filter((repo): repo is RepoSnapshot => Boolean(repo)), projectStatusRecords, timeline?.events ?? [], now);
  const ageMarkup = '<span class="project-age-inline">' + (!timeline ? (projectTimelineCardsLoading ? 'Carregando resumo…' : 'Abra o projeto para carregar o histórico') : age.days === null ? 'Idade não identificada' : (age.confidence === 'estimated' ? '≈ ' : '') + age.days.toLocaleString('pt-BR') + ' dias') + '</span>';
  const states = p.repositories.map(r => repoFor(r.fullName)?.status);
  const s = states.length && states.every(x => x === 'ok') ? 'ok' : states.some(x => x === 'ok' || x === 'partial') ? 'partial' : states.some(x => x === 'not_queried') || !snapshot ? 'not_queried' : 'unavailable';
  return ('<ds-card class="project-card"><div class="project-logo-area">' + projectLogoMarkup(p) + '<ds-badge class="project-consulted" variant="' + variant(s) + '">' + (snapshot ? label(s) : 'Aguardando consulta') + '</ds-badge></div><div class="project-card-body"><div class="project-title"><p class="eyebrow">' + esc(p.domain) + '</p><h3>' + esc(p.name) + '</h3></div><p class="project-summary">' + esc(p.summary) + '</p>' + projectLifecycleBadges(lifecycle) + '<div class="project-meta">' + ageMarkup + '<span class="project-repo-count">' + p.repositories.length + (p.repositories.length === 1 ? ' repositório' : ' repositórios') + '</span></div><div class="actions"><ds-button variant="primary" size="sm" class="project-open" data-project="' + p.id + '">Abrir projeto <span aria-hidden="true">↗</span></ds-button><ds-button variant="secondary" size="sm" class="project-chat-link ai-chat-link" data-project-chat data-project-id="' + esc(p.id) + '" data-chat-aria-label="Iniciar conversa no ChatGPT sobre ' + esc(p.name) + '" aria-label="Iniciar conversa no ChatGPT sobre ' + esc(p.name) + '">' + aiBrandIcons.chatgpt + '<span class="project-chat-label">ChatGPT</span></ds-button>' + claudeChatLinkMarkup(p) + museChatLinkMarkup(p) + (p.repositories[0] ? '<a class="project-github-link" href="' + esc(repoFor(p.repositories[0].fullName)?.htmlUrl || ('https://github.com/' + p.repositories[0].fullName)) + '" target="_blank" rel="noopener noreferrer">GitHub ↗</a>' : '') + '<span class="project-chat-feedback" data-chat-feedback role="status" aria-live="polite" hidden></span></div></div></ds-card>');
}
function timelineDate(value:string):string{return new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short",timeZone:"America/Sao_Paulo"}).format(new Date(value))+" BRT";}
function elapsedLabel(start:string,end:string):string{
 const ms=Math.max(0,Date.parse(end)-Date.parse(start));
 const days=Math.floor(ms/86400000),years=Math.floor(days/365.2425),months=Math.floor((days-years*365.2425)/30.436875),remaining=Math.floor(days-years*365.2425-months*30.436875);
 return [years?years+"a":null,months?months+"m":null,remaining+"d"].filter(Boolean).join(" ");
}
function projectTimelineMarkup(p:Project):string{
 const data=timelineProjectId===p.id?timelineSnapshot:null,events=data?.events||[];
 const visibleEvents=events.filter(e=>!["activity_day","collection_cursor","activity_coverage"].includes(e.category));
 const startCandidates=visibleEvents.filter(e=>["project_start","first_issue","first_pull_request"].includes(e.category)).sort((a,b)=>Date.parse(a.occurredAt)-Date.parse(b.occurredAt));
 const startEvent=startCandidates[0]||null;
 const latest=visibleEvents.at(-1)||null;
 const activeDays=events.filter(e=>e.category==="activity_day").reduce((sum,e)=>sum+(e.activeDays||0),0);
 const activeDaysEstimated=events.some(e=>e.category==="activity_coverage"&&e.confidence==="estimated");
 const terminal=visibleEvents.filter(e=>["project_end","project_cancelled"].includes(e.category)).sort((a,b)=>Date.parse(b.occurredAt)-Date.parse(a.occurredAt))[0]||null;
 const ended=terminal?.category==="project_end"?terminal:null;
 const cancelled=terminal?.category==="project_cancelled"?terminal:null;
 const now=new Date(Date.now()+timelineServerOffset).toISOString(),counterEnd=terminal?.occurredAt||now;
 const existence=startEvent?elapsedLabel(startEvent.occurredAt,counterEnd):"Não calculável";
 const lastActivity=events.filter(e=>e.category==="activity_day").at(-1)||visibleEvents.filter(e=>!["project_end","project_cancelled"].includes(e.category)).at(-1)||null;
 const activeSpan=startEvent&&lastActivity?elapsedLabel(startEvent.occurredAt,lastActivity.occurredAt):"Não calculável";
 const since=latest?elapsedLabel(latest.occurredAt,now):"Sem marcos";
 const confidence=(value:string)=>value==="confirmed"?"Confirmado":value==="estimated"?"Estimado":"Desconhecido";
 const confidenceVariant=(value:string)=>value==="confirmed"?"success":value==="estimated"?"warning":"neutral";
 const rows=visibleEvents.slice().sort((a,b)=>Date.parse(b.occurredAt)-Date.parse(a.occurredAt)).map(e=>'<article class="timeline-event"><div class="timeline-date">'+timelineDate(e.occurredAt)+'</div><div class="timeline-content"><div class="timeline-event-head"><strong>'+esc(e.title)+'</strong><ds-badge variant="'+confidenceVariant(e.confidence)+'">'+confidence(e.confidence)+'</ds-badge></div><p>'+esc(e.summary)+'</p><small>'+esc(e.sourceName)+' · '+esc(e.repository||'')+(e.sha?' · SHA '+esc(e.sha.slice(0,7)):'')+'</small>'+(e.sourceUrl?'<p><a href="'+esc(e.sourceUrl)+'" target="_blank" rel="noopener noreferrer">Abrir evidência</a></p>':'')+'</div></article>').join('');
 return '<section class="timeline-section"><div class="section-head"><div><h2>Histórico do projeto</h2><p>Marcos históricos coletados de fontes GitHub e preservados no ledger imutável.</p></div><div class="header-meta"><ds-badge variant="'+(data?.integrity==="valid"?"success":"neutral")+'">'+(data?.integrity==="valid"?"Integridade verificada":"Aguardando coleta")+'</ds-badge><button class="primary-action" data-timeline-refresh '+(timelineLoading?'disabled':'')+'>'+(timelineLoading?'Coletando…':'Atualizar histórico')+'</button>'+(ended?'<ds-badge variant="neutral">Projeto finalizado</ds-badge>':cancelled?'<ds-badge variant="error">Projeto cancelado</ds-badge>':'<button class="primary-action timeline-end-action" data-timeline-end '+(timelineLoading?'disabled':'')+'>Registrar encerramento</button><button class="primary-action timeline-cancel-action" data-timeline-cancel '+(timelineLoading?'disabled':'')+'>Registrar cancelamento</button>')+'</div></div>'+
 (timelineError?'<ds-alert variant="warning" title="Histórico indisponível">'+esc(timelineError)+'</ds-alert>':'')+
 '<div class="metrics timeline-metrics"><ds-card><div class="stat-content"><small>Início identificado</small><strong class="metric-date">'+(startEvent?timelineDate(startEvent.occurredAt):'Não confirmado')+'</strong><small>'+(startEvent?confidence(startEvent.confidence):'Sem evidência suficiente')+'</small></div></ds-card><ds-card><div class="stat-content"><small>Tempo de existência</small><strong class="metric-word">'+existence+'</strong><small>'+(ended?'Congelado no encerramento':'Contador atualizado automaticamente')+'</small></div></ds-card><ds-card><div class="stat-content"><small>Período com atividade registrada</small><strong class="metric-word">'+activeSpan+'</strong><small>Entre a primeira e a última evidência</small></div></ds-card><ds-card><div class="stat-content"><small>Dias com commits</small><strong class="metric-word">'+(activeDays?activeDays+' dias':'Não identificado')+'</strong><small>'+(activeDaysEstimated?'Cobertura parcial':'Dias distintos com atividade observada')+'</small></div></ds-card><ds-card><div class="stat-content"><small>Desde o último marco</small><strong class="metric-word">'+since+'</strong><small>'+(latest?timelineDate(latest.occurredAt):'Nenhuma atividade registrada')+'</small></div></ds-card></div>'+
 (visibleEvents.length?'<div class="timeline-list">'+rows+'</div>':'<ds-card><h3>Histórico ainda não coletado</h3><p>Atualize para investigar commits, Issues, Pull Requests, releases e datas de criação dos repositórios vinculados.</p></ds-card>')+
 '<small class="repo-detail">'+(data?.total||0)+' eventos preservados · '+(data?.collection?'Última coleta: '+timelineDate(data.collection.checkedAt):'Coleta ainda não executada')+'</small></section>';
}
async function loadTimeline(projectId:string,force=false){
  if(timelineLoading)return;
  timelineLoading=true;timelineProjectId=projectId;timelineSnapshot=null;timelineError=null;render();
  try{timelineSnapshot=await collectProjectTimeline(projectId,force);if(timelineSnapshot.serverNow)timelineServerOffset=Date.parse(timelineSnapshot.serverNow)-Date.now();}
  catch(e){timelineError=e instanceof Error?e.message:"Falha ao coletar histórico";try{timelineSnapshot=await getProjectTimeline(projectId);if(timelineSnapshot.serverNow)timelineServerOffset=Date.parse(timelineSnapshot.serverNow)-Date.now();}catch(readError){timelineError=readError instanceof Error?readError.message:timelineError;}}
  finally{if(timelineSnapshot)projectTimelineCards.set(projectId,timelineSnapshot);timelineLoading=false;render();}
}

function projectResourcesPanel(p: Project): string {
  const curated = projectResourcesFor(p.id);
  const curatedMarkup = curated.map(resource => '<article class="repo-card"><div class="repo-top"><strong>' + esc(resource.label) + '</strong><ds-badge variant="' + (resource.status === 'last_observed_active' ? 'warning' : resource.status === 'historical' ? 'neutral' : 'info') + '">' + (resource.status === 'last_observed_active' ? 'Última observação: ativo' : resource.status === 'historical' ? 'Histórico' : resource.status === 'candidate' ? 'Candidato' : 'Não verificado') + '</ds-badge></div><p>' + esc(resource.description) + '</p><div class="repo-facts"><span>Tipo: <b>' + esc(resource.kind) + '</b></span><span>Observado em: <b>' + esc(resource.observedAt) + '</b></span><span>Confiança: <b>' + esc(resource.confidence.replaceAll('_',' ')) + '</b></span></div><small class="repo-detail">Fonte: ' + esc(resource.source) + '</small>' + (resource.sourceUrl ? '<p><a href="' + esc(resource.sourceUrl) + '" target="_blank" rel="noopener noreferrer">Abrir evidência de origem ↗</a></p>' : '') + '<div class="resource-links">' + resource.links.map(link => '<a href="' + esc(link.url) + '" target="_blank" rel="noopener noreferrer">' + esc(link.label) + ' ↗</a>').join('') + '</div></article>').join('');
  const repositoryBlocks = p.repositories.map(ref => {
    const repo = repoFor(ref.fullName);
    if (!repo?.htmlUrl) return '<article class="repo-card"><strong>' + esc(ref.fullName) + '</strong><p class="repo-detail">URL canônica não retornada pela consulta; recurso não verificado.</p></article>';
    const base = repo.htmlUrl.replace(/\/$/, '');
    const links = [['Repositório',repo.htmlUrl],['Issues',base+'/issues'],['Pull requests',base+'/pulls'],['Actions',base+'/actions'],['Releases',base+'/releases']];
    return '<article class="repo-card"><div class="repo-top"><strong>' + esc(ref.fullName) + '</strong><ds-badge variant="' + variant(repo.status) + '">' + esc(label(repo.status)) + '</ds-badge></div><div class="resource-links">' + links.map(([name,url]) => '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(name) + ' ↗</a>').join('') + '</div><p class="repo-detail">Fonte: GitHub API · ' + date(snapshot?.checkedAt) + '</p></article>';
  }).join('');
  const apps = (supervisorSnapshot?.apps || []).filter(app => projectIdsMatch(app.projectId, p.id));
  const workflows = (n8nSnapshot?.workflows || []).filter(workflow => projectIdsMatch(workflow.projectId, p.id));
  const inventoriesPending = supervisorLoading || n8nLoading || !supervisorSnapshot || !n8nSnapshot;
  const serviceBlocks = [
    apps.length ? '<div class="section-head"><h3>Home Assistant / Supervisor</h3></div><div class="repo-list">' + apps.map(app => '<article class="repo-row"><div><strong>' + esc(app.name) + '</strong><small>' + esc(app.slug) + ' · ' + esc(app.version || 'versão não informada') + '</small></div><ds-badge variant="' + (app.state === 'started' ? 'success' : 'warning') + '">' + esc(app.state) + '</ds-badge></article>').join('') + '</div>' : '',
    workflows.length ? '<div class="section-head"><h3>Workflows n8n</h3></div><div class="repo-list">' + workflows.map(w => '<article class="repo-row"><div><strong>' + esc(w.name) + '</strong><small>ID ' + esc(w.id) + '</small></div><ds-badge variant="' + (w.active === true ? 'success' : 'neutral') + '">' + (w.active === true ? 'Ativo' : w.active === false ? 'Inativo' : 'Não verificado') + '</ds-badge></article>').join('') + '</div>' : ''
  ].join('');
  return '<section><div class="section-head"><div><h3>Recursos e integrações identificados</h3><p>Links e referências acompanhados de fonte, data de observação e grau de confiança.</p></div></div>' + (curatedMarkup ? '<div class="repo-list">' + curatedMarkup + '</div>' : '') + '<div class="section-head"><h3>GitHub</h3></div><div class="repo-list">' + (repositoryBlocks || '<ds-card><p>Nenhum repositório identificado.</p></ds-card>') + '</div>' + serviceBlocks + ((!apps.length && !workflows.length) ? '<ds-card><p>' + (inventoriesPending ? 'Consultando inventários de Supervisor e n8n; recursos ainda não verificados não serão declarados ausentes.' : 'Não há integrações de Supervisor ou n8n confirmadas para este projeto. Outros recursos serão incluídos quando houver evidência verificável.') + '</p></ds-card>' : '') + '<ds-card><div class="repo-top"><strong>GitHub Codespaces</strong><ds-badge variant="info">Lista geral</ds-badge></div><p>O atalho abre a lista global de Codespaces da conta. O vínculo automático de cada Codespace ao repositório ainda depende de permissão de leitura específica na API do GitHub.</p><div class="resource-links"><a href="https://github.com/codespaces" target="_blank" rel="noopener noreferrer">Abrir Codespaces ↗</a></div></ds-card></section>';
}

function projectDetail(p: Project) {
  const sections: {id:ProjectSection;label:string}[] = [
    {id:'overview',label:'Visão geral'}, {id:'development',label:'Desenvolvimento'}, {id:'kanban',label:'Kanban'},
    {id:'homologation',label:'Homologações'}, {id:'evidence',label:'Evidências'},
    {id:'decisions',label:'Decisões e histórico'}, {id:'resources',label:'Recursos e integrações'},
    {id:'agents',label:'Agentes'}, {id:'environments',label:'Ambientes'}, {id:'executions',label:'Execuções'}
  ];
  const section = projectSection === 'homologation' ? recordsPage('homologation',p.id)
    : projectSection === 'evidence' ? recordsPage('evidence',p.id)
    : projectSection === 'decisions' ? projectLifecycleDetail(p) + projectLifecycleForm(p) + recordsPage('decision',p.id)
    : projectSection === 'agents' ? agentsPage(p.id)
    : projectSection === 'environments' ? environments(p.id)
    : projectSection === 'resources' ? projectResourcesPanel(p)
    : projectSection === 'development' ? '<section><div class="section-head"><div><h3>Repositórios e desenvolvimento</h3><p>Branches, commits, Issues, Pull Requests, workflows e releases identificados.</p></div></div><div class="repo-list">' + (p.repositories.length ? p.repositories.map(repoMarkup).join('') : '<ds-card><p>Nenhum repositório vinculado a este projeto.</p></ds-card>') + '</div></section>'
    : projectSection === 'executions' ? '<div data-forja-monitor></div>'
    : projectSection === 'kanban' ? '<div class="tools-page project-kanban-host" data-project-kanban></div>'
    : '<section>' + projectLifecycleDetail(p) + projectTimelineMarkup(p) + '<div class="section-head"><div><h3>Repositórios vinculados</h3><p>' + p.repositories.length + ' repositório(s) identificados.</p></div></div><div class="repo-list">' + p.repositories.map(repoMarkup).join('') + '</div></section>';
  const primaryRepo = p.repositories[0]?.fullName;
  const primaryUrl = primaryRepo ? (repoFor(primaryRepo)?.htmlUrl || 'https://github.com/' + primaryRepo) : null;
  return '<section><button class="back" data-back>← Voltar ao portfólio</button><div class="intro project-intro"><div class="project-intro-main">' + projectLogoMarkup(p,true) + '<div class="project-intro-copy"><p class="eyebrow">' + esc(p.domain) + '</p><div class="project-intro-title-row"><h2>' + esc(p.name) + '</h2><ds-button variant="primary" size="lg" class="project-chat-action" data-project-chat data-project-id="' + esc(p.id) + '" data-chat-aria-label="Iniciar conversa no ChatGPT sobre ' + esc(p.name) + '" aria-label="Iniciar conversa no ChatGPT sobre ' + esc(p.name) + '">' + uiIcon('bot') + '<span class="project-chat-label">Iniciar conversa</span><span class="project-chat-arrow" aria-hidden="true">↗</span></ds-button><span class="project-chat-feedback" data-chat-feedback role="status" aria-live="polite" hidden></span>' + claudeChatLinkMarkup(p, ' claude-chat-header') + '</div><p>' + esc(p.summary) + '</p></div></div><div class="header-meta"><ds-badge variant="info">Projeto selecionado</ds-badge>' + (primaryUrl ? '<a href="' + esc(primaryUrl) + '" target="_blank" rel="noopener noreferrer">Abrir GitHub ↗</a>' : '') + '</div></div><nav class="project-tabs" aria-label="Áreas do projeto">' + sections.map(item => '<button type="button" data-project-section="' + item.id + '" ' + (projectSection === item.id ? 'aria-current="page"' : '') + '>' + item.label + '</button>').join('') + '</nav><div class="project-section-content">' + section + '</div></section>';
}
function integrationsPanel() {
  const gh = statusSnapshot?.github;
  const ha = statusSnapshot?.homeAssistant;
  const n8 = statusSnapshot?.n8n;
  const ag = statusSnapshot?.agentProtocol;
  const card = (icon: string, title: string, value: string, detail: string, tone = "") =>
    '<ds-card class="integration-card"><div class="integration-icon ' + tone + '">' + uiIcon(icon) + '</div><div class="integration-copy"><strong>' + title + '</strong><span class="state">' + uiIcon('check') + ' ' + value + '</span><small>' + detail + '</small></div></ds-card>';
  return (
    '<div class="section-head integration-section-head"><div><h2>' + uiIcon('branch','section-icon') + ' Estado das Integrações</h2><p>Monitoramento unificado dos canais da Fábrica de Ideias.</p></div></div>' +
    '<div class="integration-grid">' +
    card('github','GitHub REST API',gh?.configured ? 'Conectado' : 'Não configurado',snapshot ? date(snapshot.checkedAt) : 'Sem consulta') +
    card('layers','Supervisor Bridge',ha?.bridgeConfigured ? 'Ativo' : 'Offline',supervisorSnapshot ? supervisorSnapshot.total + ' add-ons' : 'Sem inventário') +
    card('n8n','n8n API',n8?.configured ? 'Configurado' : 'Pendente',n8nSnapshot?.status === 'ok' ? n8nSnapshot.workflowCount + ' workflows' : 'Read-only','n8n-icon') +
    card('bot','Protocolo de Agentes',ag?.status === 'active' ? 'Ativo' : 'Aguardando',(ag?.totalEvents ?? agentSnapshot?.total ?? 0) + ' eventos registrados') +
    '</div>'
  );
}

function overview() {
  const currentProjects = projects();
  const all = [...new Set(currentProjects.flatMap(p => p.repositories.map(r => r.fullName)))];
  const ok = all.filter(n => repoFor(n)?.status === 'ok').length,
    partial = all.filter(n => repoFor(n)?.status === 'partial').length;
  const bad = all.filter(n => ['unavailable', 'not_found_or_no_access'].includes(repoFor(n)?.status || '')).length;

  return (
    '<section><div class="intro"><div><h2>Centro de Comando da Governança</h2><p>Visão executiva e acompanhamento automatizado do ecossistema Fábrica de Ideias.</p></div><ds-badge variant="' +
    (lastError ? 'warning' : snapshot ? 'success' : 'warning') +
    '">' +
    (lastError ? (snapshot ? 'Dados anteriores · falha ao atualizar' : 'Falha de consulta') : snapshot ? 'Consulta realizada' : 'Aguardando conexão') +
    '</ds-badge></div>' +
    (lastError ? '<ds-alert variant="warning" title="Integração GitHub">' + esc(lastError) + '</ds-alert>' : '') +
    integrationsPanel() +
    '<div class="section-head"><div><h2>Execuções da Forja</h2><p>Monitoramento em modo simulado.</p></div><ds-button variant="secondary" data-view="executions">Abrir execuções</ds-button></div>' +
    '<div class="metrics"><ds-card><div class="metric-content"><small>Projetos no escopo</small><strong>' +
    currentProjects.length +
    '</strong><small>Descoberta automática</small></div></ds-card><ds-card><div class="metric-content"><small>Repositórios consultados</small><strong>' +
    (snapshot ? ok + '/' + all.length : '—') +
    '</strong><small>' +
    partial +
    ' parciais · ' +
    bad +
    ' indisponíveis</small></div></ds-card><ds-card><div class="metric-content"><small>Última consulta</small><strong class="metric-date">' +
    (snapshot ? date(snapshot.checkedAt) : '—') +
    '</strong><small>' +
    (snapshot?.cache === 'HIT' ? 'Cache de 60 segundos' : 'Consulta à API GitHub') +
    '</small></div></ds-card><ds-card><div class="metric-content"><small>Modo de acesso</small><strong class="metric-word">Cadastro restrito</strong><small>Somente marcador de projeto</small></div></ds-card></div>' +
    '<div class="section-head"><div><h2>Projetos acompanhados</h2><p>Estado do Git separado de publicação, instalação e homologação em runtime.</p></div><ds-button variant="secondary" size="sm" data-view="projects">Ver todos</ds-button></div><div class="projects">' +
    (currentProjects.length ? currentProjects.map(projectCard).join('') : '<ds-card><h3>Nenhum projeto identificado</h3><p>Adicione <code>.portal-governanca.json</code> à raiz de um repositório ou use Cadastrar projeto.</p></ds-card>') +
    '</div>' +
    '<p class="repo-detail">Descoberta: ' +
    (snapshot?.discovery.scannedRepositories ?? 0) +
    ' repositórios examinados; arquivo de identificação ' +
    esc(snapshot?.discovery.file || '.portal-governanca.json') +
    '.</p>' +
    (snapshot?.discovery.warnings.length
      ? '<ds-alert variant="warning" title="Avisos na descoberta">' +
        snapshot.discovery.warnings.map(w => esc(w.repository + ': ' + w.message)).join('<br>') +
        '</ds-alert>'
      : '') +
    '</section>'
  );
}


function missionStatusInfo(status: string): { label: string; variant: string } {
  const values: Record<string, { label: string; variant: string }> = {
    received: { label: 'Recebida', variant: 'neutral' },
    dispatched: { label: 'Enviada ao Runner', variant: 'info' },
    planning: { label: 'Planejando', variant: 'warning' },
    planned: { label: 'Plano gerado', variant: 'success' },
    partial: { label: 'Plano pronto · testes pendentes', variant: 'warning' },
    blocked: { label: 'Impedida', variant: 'error' },
    cancelled: { label: 'Cancelada', variant: 'neutral' },
    dispatch_blocked: { label: 'Despacho bloqueado', variant: 'error' }
  };
  return values[status] || { label: 'Não verificado', variant: 'neutral' };
}

function missionsPage(projectId: string | null = contextProjectId) {
  const allMissions = missionsSnapshot?.missions ?? [];
  const missions = projectId ? allMissions.filter(m => projectIdsMatch(m.projectId, projectId)) : allMissions;
  const projectOptions = projects().map(p => { const runnerId = runnerProjectId(p.id); return runnerId ? '<option value="' + esc(runnerId) + '" ' + (projectId && projectIdsMatch(p.id, projectId) ? 'selected' : '') + '>' + esc(p.name) + ' · ' + esc(p.repositories[0]?.fullName || 'sem repositório') + '</option>' : ''; }).join('');
  const unsupportedContext = projectId && !runnerProjectId(projectId) ? '<ds-alert variant="info" title="Executor ainda não habilitado">O projeto selecionado não possui um perfil de despacho compatível no Runner. Escolha um dos projetos habilitados no formulário.</ds-alert>' : '';
  const rows = missions.map(m => {
    const status = missionStatusInfo(m.missionStatus || 'received');
    const planDetail = m.planStatus
      ? '<p class="repo-detail"><b>Plano:</b> ' + esc(m.planStatus) + ' · Selecionados: ' + esc(String(m.selectedCount ?? 0)) + ' · Reutilizados: ' + esc(String(m.reusedCount ?? 0)) + ' · Omitidos: ' + esc(String(m.omittedCount ?? 0)) + '</p>' +
        '<p class="repo-detail">Testes executados: <b>não</b> · Autorização verificada: <b>não</b> · Próxima ação: ' + esc(m.nextRunnerAction || 'nenhuma') + '</p>' +
        '<p class="repo-detail">Recibo SHA-256: <code>' + esc((m.receiptDigest || '').slice(0, 16)) + '…</code></p>'
      : '';
    const dispatchDetail = (m.executionId
      ? '<p class="repo-detail"><b>Job Runner:</b> <code>' + esc(m.executionId) + '</code> · Estado: ' + esc(m.runnerStatus || 'Não verificado') + '</p>'
      : m.dispatchError
      ? '<p class="repo-detail"><b>Despacho bloqueado:</b> ' + esc(m.dispatchError) + '. O Portal tentará novamente quando a conexão estiver disponível.</p>'
      : '<p class="repo-detail"><b>Despacho:</b> aguardando conexão com o Runner.</p>') + planDetail;
    return (
      '<article class="repo-card"><div class="repo-top"><div><strong>' +
      esc(m.title) +
      '</strong><small>' + date(m.createdAt) + ' · ID <code>' + esc(m.id) + '</code></small></div>' +
      '<ds-badge variant="' + status.variant + '">' + esc(status.label) + '</ds-badge></div>' +
      '<p>' + esc(m.summary) + '</p>' +
      (m.repository ? '<p class="repo-detail">Projeto: <b>' + esc(m.projectId || '') + '</b> · Repositório: <b>' + esc(m.repository) + '</b></p>' : '') +
      dispatchDetail +
      '<details class="repo-details"><summary>Ver prompt cadastrado</summary><pre class="mission-prompt">' + esc(m.prompt) + '</pre></details></article>'
    );
  }).join('');
  return (
    '<section>' + unsupportedContext + '<div class="intro"><div><h2>Cadastrar missão</h2><p>O Portal preserva o prompt integral; o Runner recebe apenas o primeiro trecho (até 900 caracteres) e o hash para planejamento read-only. Nenhum código ou teste do projeto será executado.</p></div>' +
    '<div class="header-meta"><ds-badge variant="info">Planejamento read-only</ds-badge><ds-button variant="secondary" size="sm" data-mission-refresh ' + (missionsLoading ? 'disabled' : '') + '>' + (missionsLoading ? 'Consultando…' : 'Atualizar') + '</ds-button></div></div>' +
    (missionsError ? '<ds-alert variant="warning" title="Falha ao consultar missões">' + esc(missionsError) + '</ds-alert>' : '') +
    (missionMessage ? '<ds-alert variant="' + (missionMessage.includes('despacho está bloqueado') ? 'warning' : 'success') + '" title="Missão registrada">' + esc(missionMessage) + '</ds-alert>' : '') +
    (missionError ? '<ds-alert variant="warning" title="Não foi possível cadastrar">' + esc(missionError) + '</ds-alert>' : '') +
    '<ds-card><form class="registration-form" data-mission-form>' +
    '<label for="mission-project">Projeto compatível com o Runner HA</label>' +
    '<select id="mission-project" name="projectId" required><option value="">Selecione o projeto</option>' + projectOptions + '</select><p class="repo-detail">Apenas projetos com executor de missões habilitado aparecem nesta lista.</p>' +
    '<label for="mission-prompt">Prompt de ativação</label>' +
    '<textarea id="mission-prompt" name="prompt" rows="12" maxlength="8000" minlength="30" required placeholder="Cole aqui o prompt completo gerado pelo agente.">' + esc(missionDraft) + '</textarea>' +
    '<small>Máximo de 8.000 caracteres. Não inclua senhas, tokens ou chaves de acesso.</small>' +
    '<div class="registration-actions"><button type="submit" class="primary-action" ' + (missionSubmitting ? 'disabled' : '') + '>' + (missionSubmitting ? 'Enviando…' : 'Cadastrar e despachar') + '</button></div>' +
    '</form></ds-card>' +
    '<div class="section-head"><div><h2>Missões cadastradas</h2><p>' + (missionsSnapshot?.total ?? 0) + ' solicitações persistidas.</p></div></div>' +
    (rows ? '<div class="repo-list">' + rows + '</div>' : '<ds-card><p>Nenhuma missão cadastrada.</p></ds-card>') +
    '</section>'
  );
}

function agentsPage(projectId: string | null = contextProjectId) {
  const allEvents = agentSnapshot?.events ?? [];
  const events = projectId ? allEvents.filter(e => projectIdsMatch(e.projectId, projectId)) : allEvents;
  const total = projectId ? events.length : (agentSnapshot?.total ?? 0);
  const lastUp = agentSnapshot?.lastUpdated;
  const stale = isStale(lastUp);

  const eventRows = events.map(e => {
    const b = eventBadge(e.eventType);
    const delivs = (e.deliverables || []).map(d => '<code>' + esc(d) + '</code>').join(' · ');
    return (
      '<article class="repo-card"><div class="repo-top"><div><strong>' +
      esc(e.title) +
      '</strong><small>' +
      date(e.createdAt) +
      ' · Agente: <b>' +
      esc(e.agentId) +
      '</b> · Tarefa: <b>' +
      esc(e.taskId) +
      '</b> · Projeto: <b>' +
      esc(e.projectId || 'Geral') +
      '</b></small></div><ds-badge variant="' +
      b.variant +
      '">' +
      esc(b.label) +
      '</ds-badge></div>' +
      '<p>' +
      esc(e.summary) +
      '</p>' +
      (delivs ? '<div class="repo-facts"><span>Entregas: ' + delivs + '</span></div>' : '') +
      (e.nextAction ? '<p class="repo-detail"><b>Próxima ação:</b> ' + esc(e.nextAction) + '</p>' : '') +
      '<small class="repo-detail">Event ID: <code>' +
      esc(e.eventId) +
      '</code> · Hash: <code>' +
      esc(e.hash?.slice(0, 16) || '—') +
      '…</code></small></article>'
    );
  });

  return (
    '<section><div class="intro"><div><h2>Centro de Comando — Atividade dos Agentes</h2><p>Relato automatizado do ciclo de vida dos agentes autônomos sem intermediação manual.</p></div>' +
    '<div class="header-meta"><ds-badge variant="' +
    (events.length ? (stale ? 'warning' : 'success') : 'neutral') +
    '">' +
    (events.length ? (stale ? 'Dados obsoletos (> 1h)' : 'Em tempo real') : 'Aguardando dados') +
    '</ds-badge><ds-button variant="secondary" size="sm" data-agent-refresh ' +
    (agentLoading ? 'disabled' : '') +
    '>' +
    (agentLoading ? 'Consultando…' : 'Atualizar eventos') +
    '</ds-button></div></div>' +
    (agentError ? '<ds-alert variant="warning" title="Falha ao consultar eventos">' + esc(agentError) + '</ds-alert>' : '') +
    '<div class="metrics">' +
    '<ds-card><div class="stat-content"><small>Total de eventos</small><strong>' +
    total +
    '</strong><small>No ledger append-only</small></div></ds-card>' +
    '<ds-card><div class="stat-content"><small>Último evento</small><strong class="metric-date">' +
    (lastUp ? date(lastUp) : 'Nenhum') +
    '</strong><small>' +
    (stale && lastUp ? 'Sem atividade recente' : 'Ativo recentemente') +
    '</small></div></ds-card>' +
    '<ds-card><div class="stat-content"><small>Protocolo</small><strong class="metric-word">v1.0 Oficial</strong><small>Idempotência via UUID</small></div></ds-card>' +
    '<ds-card><div class="stat-content"><small>Ingestão</small><strong class="metric-word">GitHub + n8n</strong><small>Webhook assíncrono</small></div></ds-card>' +
    '</div>' +
    '<div class="section-head"><div><h2>Eventos recentes dos agentes</h2><p>' +
    events.length +
    ' eventos exibidos ordenados por data decrescente.</p></div></div>' +
    (events.length
      ? '<div class="repo-list">' + eventRows.join('') + '</div>'
      : '<ds-card><h3>Aguardando dados dos agentes</h3><p>Nenhum evento registrado ainda via protocolo. Os agentes reportam automaticamente através de comentários em Issues com a tag <code>&lt;!-- AGENT_PROTOCOL_EVENT --&gt;</code> ou via webhook n8n.</p></ds-card>') +
    '</section>'
  );
}

function syncPortfolioProjectionFromCatalog() {
  if (!snapshot || !catalog) return;
  const updated = applyRepositoryCatalogToPortfolioSnapshot(snapshot, catalog);
  if (!updated) return;
  snapshot = updated;
  selected = contextProjectId ? updated.projects.find(project => project.id === contextProjectId) || null : null;
}

function renderPortfolioProjectCardsOnly() {
  if (view !== 'projects' || activeProject()) return;
  const grid = app?.querySelector<HTMLElement>('main[data-ds-region="main"] .projects');
  if (!grid) return;
  grid.innerHTML = projects().length ? projects().map(projectCard).join('') : '<ds-card><h3>Nenhum projeto identificado</h3><p>Adicione .portal-governanca.json à raiz de um repositório ou use Cadastrar projeto.</p></ds-card>';
  bindProjectCardEvents(grid);
}
async function hydratePortfolioRepository(fullName: string, revision: number) {
  try {
    const details = await getRepositorySnapshot(fullName);
    if (repositoryHydrationRevision.get(fullName) !== revision || details.fullName !== fullName || !snapshot) return;
    if (!catalog?.repositories.some(repo => repo.fullName === fullName && repo.markerStatus === 'registered')) return;
    snapshot = {...snapshot, projects: snapshot.projects.map(project => ({...project, repositories: project.repositories.map(repo => {
      if (repo.fullName !== fullName || (repo.snapshot?.status === 'ok' && details.status !== 'ok')) return repo;
      return {...repo, snapshot: details};
    })}))};
    selected = contextProjectId ? projects().find(project => project.id === contextProjectId) || null : null;
    renderPortfolioProjectCardsOnly();
    if (view === 'overview') render();
  } catch {
    // O cadastro foi confirmado; ausência de evidência não se transforma em falha de escrita.
    // Uma nova abertura do portfólio tenta consultar as referências sem snapshot automaticamente.
  }
}
function schedulePortfolioHydration(fullName: string, registered: boolean) {
  const revision = (repositoryHydrationRevision.get(fullName) ?? 0) + 1;
  repositoryHydrationRevision.set(fullName, revision);
  renderPortfolioProjectCardsOnly();
  if (registered) void hydratePortfolioRepository(fullName, revision);
}
function renderCatalogView() {
  if (view === 'projects' && !selected && renderPortfolioRepositoryCatalogOnly()) return;
  render();
}

async function loadCatalog(force = false) {
  if (catalogLoading || repositoryActionsInFlight.size > 0) return;
  catalogLoading = true;
  catalogError = null;
  renderCatalogView();
  try {
    catalog = await getRepositoryCatalog(force);
    syncPortfolioProjectionFromCatalog();
    renderPortfolioProjectCardsOnly();
    for(const project of projects())for(const repo of project.repositories)if(repo.snapshot?.status === "not_queried")schedulePortfolioHydration(repo.fullName,true);
  } catch (error) {
    catalogError = error instanceof Error ? error.message : 'Falha ao consultar repositórios.';
    // A última lista válida permanece visível durante e após falhas.
  } finally {
    catalogLoading = false;
    renderCatalogView();
  }
}

function portfolioRepositoryCatalog() {
  const repos = catalog?.repositories ?? [];
  const orderedRepos = orderRegisteredRepositories(repos);
  const registeredRepos = orderedRepos.filter(r => r.markerStatus === 'registered');
  const availableRepos = orderedRepos.filter(r => (r.markerStatus === 'available' || r.markerStatus === 'disabled') && !r.archived);
  const otherRepos = orderedRepos.filter(r => r.markerStatus !== 'registered' && !((r.markerStatus === 'available' || r.markerStatus === 'disabled') && !r.archived));
  const rowMarkup = (r: RepositoryCatalogItem) => {
    const busy = repositoryActionsInFlight.has(r.fullName);
    const canAct = Boolean(catalog?.canRegister) && !busy && !catalogLoading;
    const action = r.markerStatus === 'registered' && !r.archived
      ? '<button type="button" class="repo-action" data-repository-action="unregister" data-repository="' + esc(r.fullName) + '" ' + (!canAct ? 'disabled' : '') + '>' + (busy ? 'Descadastrando…' : 'Descadastrar') + '</button>'
      : (r.markerStatus === 'available' || r.markerStatus === 'disabled') && !r.archived
      ? '<button type="button" class="repo-action primary" data-repository-action="register" data-repository="' + esc(r.fullName) + '" ' + (!canAct ? 'disabled' : '') + '>' + (busy ? 'Cadastrando…' : r.markerStatus === 'disabled' ? 'Cadastrar novamente' : 'Cadastrar') + '</button>'
      : '';
    return '<div class="repo-row"><div><strong>' + esc(r.fullName) + '</strong><small>Branch padrão: ' + esc(r.defaultBranch) + '</small></div><ds-badge variant="' +
      (r.markerStatus === 'registered' ? 'success' : r.markerStatus === 'available' && !r.archived ? 'info' : 'warning') + '">' +
      (r.markerStatus === 'registered' ? 'Cadastrado' : r.markerStatus === 'available' && !r.archived ? 'Disponível' : r.markerStatus === 'disabled' ? 'Desativado' : r.markerStatus === 'invalid' ? 'Inválido' : r.archived ? 'Arquivado' : 'Indisponível') +
      '</ds-badge>' + action + '</div>';
  };
  const groups = [
    registeredRepos.length ? '<div class="repo-group"><h3>Já cadastrados</h3><div class="repo-list">' + registeredRepos.map(rowMarkup).join('') + '</div></div>' : '',
    availableRepos.length ? '<div class="repo-group"><h3>Ainda não cadastrados</h3><div class="repo-list">' + availableRepos.map(rowMarkup).join('') + '</div></div>' : '',
    otherRepos.length ? '<div class="repo-group"><h3>Outros estados</h3><div class="repo-list">' + otherRepos.map(rowMarkup).join('') + '</div></div>' : ''
  ].join('');
  return '<section class="portfolio-repositories"><div class="section-head"><div><h2>Repositórios do GitHub</h2><p>' +
    (catalog ? repos.length + ' repositórios encontrados no owner mmcromero.' : 'Consulte todos os repositórios e veja quais já pertencem ao portfólio.') +
    '</p></div><ds-button variant="secondary" size="sm" data-catalog-refresh ' + (catalogLoading || repositoryActionsInFlight.size > 0 ? 'disabled' : '') + '>' +
    (catalogLoading ? 'Atualizando…' : 'Atualizar lista') + '</ds-button></div>' +
    (catalogError ? '<ds-alert variant="warning" title="Consulta ao GitHub">' + esc(catalogError) + '</ds-alert>' : '') +
    (repositoryActionMessage ? '<ds-alert variant="success" title="Portfólio atualizado">' + esc(repositoryActionMessage) + '</ds-alert>' : '') +
    (repositoryActionError ? '<ds-alert variant="warning" title="Não foi possível alterar o cadastro">' + esc(repositoryActionError) + '</ds-alert>' : '') +
    (!catalog?.canRegister ? '<p class="repo-detail">Ações de cadastro indisponíveis: configure a credencial GitHub de escrita separada.</p>' : '') +
    (catalogLoading && !catalog ? '<p>Consultando repositórios do GitHub…</p>' : groups || '<ds-card><p>Nenhum repositório disponível para exibição.</p></ds-card>') +
    '</section>';
}

function registrationPage() {
  const repos = catalog?.repositories ?? [];
  const orderedRepos = orderRegisteredRepositories(repos);
  const registeredRepos = orderedRepos.filter(r => r.markerStatus === 'registered');
  const availableRepos = orderedRepos.filter(r => r.markerStatus === 'available' && !r.archived);
  const otherRepos = orderedRepos.filter(r => r.markerStatus !== 'registered' && !(r.markerStatus === 'available' && !r.archived));
  const optionMarkup = (r: RepositoryCatalogItem) =>
    '<option value="' +
    esc(r.fullName) +
    '" ' +
    (r.markerStatus !== 'available' || r.archived ? 'disabled' : '') +
    '>' +
    esc(r.fullName) +
    ' — ' +
    (r.markerStatus === 'available' && !r.archived
      ? 'Disponível'
      : r.markerStatus === 'registered'
      ? 'Já cadastrado'
      : r.markerStatus === 'disabled'
      ? 'Marcador desativado'
      : r.markerStatus === 'invalid'
      ? 'Marcador inválido'
      : r.archived
      ? 'Arquivado'
      : 'Indisponível') +
    '</option>';
  const options = [
    registeredRepos.length ? '<optgroup label="Já cadastrados">' + registeredRepos.map(optionMarkup).join('') + '</optgroup>' : '',
    availableRepos.length ? '<optgroup label="Ainda não cadastrados">' + availableRepos.map(optionMarkup).join('') + '</optgroup>' : '',
    otherRepos.length ? '<optgroup label="Outros estados">' + otherRepos.map(optionMarkup).join('') + '</optgroup>' : ''
  ].join('');
  const rowMarkup = (r: RepositoryCatalogItem) =>
    '<div class="repo-row"><div><strong>' +
    esc(r.fullName) +
    '</strong><small>Branch padrão: ' +
    esc(r.defaultBranch) +
    '</small></div><ds-badge variant="' +
    (r.markerStatus === 'registered' ? 'success' : r.markerStatus === 'available' && !r.archived ? 'info' : 'warning') +
    '">' +
    (r.markerStatus === 'registered'
      ? 'Cadastrado'
      : r.markerStatus === 'available' && !r.archived
      ? 'Disponível'
      : r.markerStatus === 'disabled'
      ? 'Desativado'
      : r.markerStatus === 'invalid'
      ? 'Inválido'
      : r.archived
      ? 'Arquivado'
      : 'Indisponível') +
    '</ds-badge></div>';
  const list = [
    registeredRepos.length ? '<div class="repo-group"><h3>Já cadastrados</h3><div class="repo-list">' + registeredRepos.map(rowMarkup).join('') + '</div></div>' : '',
    availableRepos.length ? '<div class="repo-group"><h3>Ainda não cadastrados</h3><div class="repo-list">' + availableRepos.map(rowMarkup).join('') + '</div></div>' : '',
    otherRepos.length ? '<div class="repo-group"><h3>Outros estados</h3><div class="repo-list">' + otherRepos.map(rowMarkup).join('') + '</div></div>' : ''
  ].join('');
  return (
    '<section><div class="intro"><div><h2>Cadastrar projeto</h2><p>Escolha um repositório e crie nele o marcador que habilita a descoberta automática.</p></div><ds-badge variant="info">Escrita controlada</ds-badge></div>' +
    (catalogError ? '<ds-alert variant="warning" title="Consulta ao GitHub">' + esc(catalogError) + '</ds-alert>' : '') +
    (registerMessage ? '<ds-alert variant="success" title="Cadastro concluído">' + esc(registerMessage) + '</ds-alert>' : '') +
    (registerError ? '<ds-alert variant="warning" title="Não foi possível cadastrar">' + esc(registerError) + '</ds-alert>' : '') +
    (!catalog?.canRegister ? '<ds-alert variant="warning" title="Cadastro ainda não habilitado">A credencial GitHub de escrita separada não está configurada. A consulta continua somente leitura; nenhuma permissão foi ampliada automaticamente.</ds-alert>' : '') +
    '<ds-card><form class="registration-form" data-register-form>' +
    '<label for="register-repository">Repositório GitHub</label><select id="register-repository" name="repositoryFullName" required><option value="">Selecione um repositório</option>' +
    options +
    '</select>' +
    '<label for="register-id">Identificador do projeto</label><input id="register-id" name="id" required maxlength="64" pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="exemplo: portal-governanca">' +
    '<small>Use letras minúsculas, números e hífens. O mesmo ID agrupa vários repositórios.</small>' +
    '<label for="register-name">Nome do projeto</label><input id="register-name" name="name" required maxlength="120" placeholder="Nome que aparecerá no Portal">' +
    '<label for="register-domain">Área / domínio</label><input id="register-domain" name="domain" required maxlength="120" placeholder="Ex.: Produto, Infraestrutura, Governança">' +
    '<label for="register-description">Descrição curta</label><textarea id="register-description" name="description" required maxlength="120" rows="3" placeholder="Explique em uma frase o que é este projeto"></textarea>' +
    '<div class="registration-actions"><button type="submit" class="primary-action" ' +
    (!catalog?.canRegister || registering || !availableRepos.length ? 'disabled' : '') +
    '>' +
    (registering ? 'Criando marcador…' : 'Criar marcador no GitHub') +
    '</button></div>' +
    '<p class="repo-detail">O arquivo será criado na raiz da branch padrão. Se já existir um marcador, o Portal não o sobrescreverá.</p></form></ds-card>' +
    '<div class="section-head"><div><h2>Repositórios encontrados</h2><p>' +
    repos.length +
    ' repositórios acessíveis no owner mmcromero.</p></div><ds-button variant="secondary" size="sm" data-catalog-refresh ' +
    (catalogLoading || repositoryActionsInFlight.size > 0 ? 'disabled' : '') +
    '>' + (catalogLoading ? 'Atualizando…' : 'Atualizar lista') + '</ds-button></div>' +
    (catalogLoading && !catalog ? '<p>Consultando GitHub…</p>' : list ? list : '<ds-card><p>Nenhum repositório disponível para exibição.</p></ds-card>') +
    '</section>'
  );
}

function bindRepositoryCatalogEvents(root: ParentNode) {
  root.querySelectorAll<HTMLButtonElement>('[data-repository-action]').forEach(button => {
    button.addEventListener('click', () => {
      const action = button.dataset.repositoryAction;
      const repository = button.dataset.repository;
      if ((action === 'register' || action === 'unregister') && repository) void runRepositoryAction(action, repository);
    });
  });
  root.querySelector<HTMLElement>('[data-catalog-refresh]')?.addEventListener('click', () => {
    void loadCatalog(true);
  });
  const form = root.querySelector<HTMLFormElement>('[data-register-form]');
  form?.addEventListener('submit', event => {
    event.preventDefault();
    const data = new FormData(form);
    void submitRegistration({
      repositoryFullName: String(data.get('repositoryFullName') || ''),
      project: {
        id: String(data.get('id') || ''),
        name: String(data.get('name') || ''),
        domain: String(data.get('domain') || ''),
        description: String(data.get('description') || '')
      }
    });
  });
}

function renderPortfolioRepositoryCatalogOnly(): boolean {
  const main = app?.querySelector<HTMLElement>('main[data-ds-region="main"]');
  const current = main?.querySelector<HTMLElement>('.portfolio-repositories');
  if (!main || !current) return false;
  const holder = document.createElement('div');
  holder.innerHTML = portfolioRepositoryCatalog();
  const next = holder.firstElementChild;
  if (!(next instanceof HTMLElement)) return false;
  current.replaceWith(next);
  bindRepositoryCatalogEvents(next);
  return true;
}

async function runRepositoryAction(action: "register" | "unregister", repositoryFullName: string) {
  if (repositoryActionsInFlight.has(repositoryFullName)) return;
  repositoryActionsInFlight.add(repositoryFullName);
  repositoryActionMessage = null;
  repositoryActionError = null;
  renderPortfolioRepositoryCatalogOnly();
  try {
    const result = action === "register"
      ? await quickRegisterProject(repositoryFullName)
      : await unregisterProject(repositoryFullName);
    repositoryActionMessage = action === "unregister"
      ? repositoryFullName + ' foi descadastrado. O marcador foi preservado com enabled=false.'
      : repositoryFullName + (result.action === "reactivated" ? ' foi reativado no portfólio.' : ' foi cadastrado no portfólio com os dados do GitHub.');
    catalog = applyRepositoryActionToCatalog(catalog, result);
    syncPortfolioProjectionFromCatalog();
    schedulePortfolioHydration(repositoryFullName, action === "register");
  } catch (error) {
    repositoryActionError = error instanceof Error ? error.message : 'Falha desconhecida ao alterar o cadastro.';
  } finally {
    repositoryActionsInFlight.delete(repositoryFullName);
    renderPortfolioRepositoryCatalogOnly();
  }
}

async function submitRegistration(input: { repositoryFullName: string; project: { id: string; name: string; domain: string; description: string } }) {
  if (registering) return;
  registering = true;
  registerMessage = null;
  registerError = null;
  render();
  try {
    const result = await registerProject(input);
    registerMessage = result.repository + ' cadastrado na branch ' + result.branch + '. O marcador ' + result.marker + ' foi criado.';
    catalog = applyRepositoryActionToCatalog(catalog, result);
    syncPortfolioProjectionFromCatalog();
    schedulePortfolioHydration(result.repository, true);
  } catch (error) {
    registerError = error instanceof Error ? error.message : 'Falha desconhecida ao cadastrar.';
  } finally {
    registering = false;
    render();
  }
}

function environments(projectId: string | null = contextProjectId) {
  const allApps = supervisorSnapshot?.apps ?? [];
  const apps = projectId ? allApps.filter(a => projectIdsMatch(a.projectId, projectId)) : allApps;
  const mapped = apps.filter(a => a.projectId),
    updates = apps.filter(a => a.updateAvailable === true),
    stopped = apps.filter(a => a.state !== 'started');
  const rows = apps
    .map(
      a =>
        '<article class="repo-card"><div class="repo-top"><div><strong>' +
        esc(a.name) +
        '</strong><small>' +
        esc(a.slug) +
        (a.projectName ? ' · ' + esc(a.projectName) : ' · Não vinculado ao portfólio') +
        '</small></div><ds-badge variant="' +
        (a.state === 'started' ? 'success' : a.state === 'stopped' ? 'warning' : 'error') +
        '">' +
        esc(a.state) +
        '</ds-badge></div><div class="repo-facts"><span>Instalada: <b>' +
        esc(a.version || '—') +
        '</b></span><span>Disponível: <b>' +
        esc(a.versionLatest || '—') +
        '</b></span><span>Atualização: <b>' +
        (a.updateAvailable === true ? 'Disponível' : a.updateAvailable === false ? 'Não' : 'Não verificada') +
        '</b></span><span>Proteção: <b>' +
        (a.protected === true ? 'Ativa' : a.protected === false ? 'Desativada' : '—') +
        '</b></span></div></article>'
    )
    .join('');
  const emptyMessage = projectId ? 'Nenhum app do Home Assistant está vinculado a este projeto.' : 'O Supervisor não retornou add-ons para este ambiente.';
  return (
    '<section><div class="intro"><div><h2>Ambientes Home Assistant</h2><p>Inventário consultado diretamente no Supervisor, sem executar ações nos add-ons.</p></div><ds-button variant="secondary" size="sm" data-ha-refresh ' +
    (supervisorLoading ? 'disabled' : '') +
    '>' +
    (supervisorLoading ? 'Consultando…' : 'Atualizar inventário') +
    '</ds-button></div>' +
    (supervisorError ? '<ds-alert variant="warning" title="Supervisor indisponível">' + esc(supervisorError) + '</ds-alert>' : '') +
    (supervisorSnapshot
      ? '<div class="metrics"><ds-card><div class="metric-content"><small>Apps listados</small><strong>' +
        supervisorSnapshot.total +
        '</strong><small>Instalados + operações pendentes</small></div></ds-card><ds-card><div class="metric-content"><small>Vinculados a projetos</small><strong>' +
        mapped.length +
        '</strong><small>' +
        (supervisorSnapshot.total - mapped.length) +
        ' sem vínculo</small></div></ds-card><ds-card><div class="metric-content"><small>Atualizações disponíveis</small><strong>' +
        updates.length +
        '</strong><small>Sem executar atualização</small></div></ds-card><ds-card><div class="metric-content"><small>Fora de started</small><strong>' +
        stopped.length +
        '</strong><small>Estado diferente de started</small></div></ds-card></div><p class="repo-detail">Fonte: ' +
        esc(supervisorSnapshot.source) +
        ' · Consulta: ' +
        date(supervisorSnapshot.checkedAt) +
        ' · Cache: ' +
        supervisorSnapshot.cache +
        '</p><div class="repo-list">' +
        (rows || '<ds-card><p>' + emptyMessage + '</p></ds-card>') +
        '</div>'
      : '<ds-card><p>O inventário ainda não foi consultado. Use “Atualizar inventário” para buscar os add-ons instalados.</p></ds-card>') +
    '</section>'
  );
}

async function loadSupervisor(force = false) {
  if (supervisorLoading) return;
  supervisorLoading = true;
  supervisorError = null;
  render();
  try {
    supervisorSnapshot = await getSupervisorInventory(force);
  } catch (error) {
    supervisorError = error instanceof Error ? error.message : 'Falha ao consultar Supervisor';
  } finally {
    supervisorLoading = false;
    render();
  }
}

function automations(projectId: string | null = contextProjectId) {
  const allWorkflows = n8nSnapshot?.workflows ?? [];
  const workflows = projectId ? allWorkflows.filter(w => projectIdsMatch(w.projectId, projectId)) : allWorkflows;
  const allExecutions = n8nSnapshot?.executions ?? [];
  const scopedWorkflowIds = new Set(workflows.map(w => w.id));
  const executions = projectId ? allExecutions.filter(e => scopedWorkflowIds.has(e.workflowId)) : allExecutions;
  const rows = workflows
    .map(
      w =>
        '<article class="repo-card"><div class="repo-top"><div><strong>' +
        esc(w.name) +
        '</strong><small>ID ' +
        esc(w.id) +
        (w.projectId ? ' · Projeto n8n ' + esc(w.projectId) : ' · Projeto não identificado') +
        '</small></div><ds-badge variant="' +
        (w.active === true ? 'success' : w.active === false ? 'neutral' : 'warning') +
        '">' +
        (w.active === true ? 'Ativo' : w.active === false ? 'Inativo' : 'Não verificado') +
        '</ds-badge></div><div class="repo-facts"><span>Atualizado: <b>' +
        date(w.updatedAt) +
        '</b></span><span>Tags: <b>' +
        esc(w.tags.join(', ') || '—') +
        '</b></span></div></article>'
    )
    .join('');
  const executionRows = executions
    .map(
      e =>
        '<article class="repo-row"><div><strong>' +
        esc(e.workflowName || 'Workflow ' + e.workflowId) +
        '</strong><small>Execução #' +
        esc(e.id) +
        ' · ' +
        esc(e.mode) +
        ' · ' +
        date(e.startedAt) +
        '</small></div><ds-badge variant="' +
        (e.status === 'success' ? 'success' : ['error', 'crashed'].includes(e.status) ? 'error' : ['running', 'waiting', 'new'].includes(e.status) ? 'warning' : 'neutral') +
        '">' +
        esc(e.status) +
        '</ds-badge></article>'
    )
    .join('');
  if (n8nError)
    return (
      '<section><div class="intro"><div><h2>Automações n8n</h2><p>Consulta somente leitura de workflows e execuções.</p></div><ds-button variant="secondary" size="sm" data-n8n-refresh>Consultar novamente</ds-button></div><ds-alert variant="warning" title="Falha na consulta n8n">' +
      esc(n8nError) +
      '</ds-alert></section>'
    );
  if (!n8nSnapshot || n8nSnapshot.status === 'not_configured')
    return (
      '<section><div class="intro"><div><h2>Automações n8n</h2><p>Consulta somente leitura de workflows e execuções.</p></div><ds-badge variant="warning">Não configurado</ds-badge></div><ds-card><h3>Integração n8n ainda não configurada</h3><p>O conector usa URL base e chave de API em opções protegidas do add-on. Nenhuma credencial é solicitada ao navegador.</p></ds-card></section>'
    );
  if (n8nSnapshot.status === 'unavailable')
    return (
      '<section><div class="intro"><div><h2>Automações n8n</h2><p>Consulta somente leitura de workflows e execuções.</p></div><ds-button variant="secondary" size="sm" data-n8n-refresh>Consultar novamente</ds-button></div><ds-alert variant="warning" title="n8n indisponível">' +
      esc(n8nSnapshot.error?.message || 'A consulta não pôde ser concluída.') +
      '</ds-alert></section>'
    );
  return (
    '<section><div class="intro"><div><h2>Automações n8n</h2><p>Dados obtidos pela API pública do n8n; nenhuma execução ou alteração é disparada.</p></div><ds-button variant="secondary" size="sm" data-n8n-refresh ' +
    (n8nLoading ? 'disabled' : '') +
    '>' +
    (n8nLoading ? 'Consultando…' : 'Atualizar inventário') +
    '</ds-button></div>' +
    '<div class="metrics"><ds-card><div class="metric-content"><small>Workflows</small><strong>' +
    n8nSnapshot.workflowCount +
    '</strong><small>Consultados</small></div></ds-card><ds-card><div class="metric-content"><small>Ativos</small><strong>' +
    n8nSnapshot.activeCount +
    '</strong><small>Sem ativar ou desativar</small></div></ds-card><ds-card><div class="metric-content"><small>Inativos</small><strong>' +
    n8nSnapshot.inactiveCount +
    '</strong><small>Sem alterar estado</small></div></ds-card><ds-card><div class="metric-content"><small>Falhas recentes</small><strong>' +
    n8nSnapshot.failedExecutions +
    '</strong><small>Nas execuções listadas</small></div></ds-card></div>' +
    '<p class="repo-detail">Fonte: ' +
    esc(n8nSnapshot.source) +
    ' · Consulta: ' +
    date(n8nSnapshot.checkedAt) +
    ' · Cache: ' +
    (n8nSnapshot.cache || '—') +
    '</p>' +
    '<div class="section-head"><div><h2>Workflows</h2><p>' +
    workflows.length +
    ' listados' +
    (n8nSnapshot.truncated?.workflows ? ' · resultado parcial (limite de páginas)' : '') +
    '</p></div></div>' +
    (rows ? '<div class="repo-list">' + rows + '</div>' : '<ds-card><p>Nenhum workflow retornado.</p></ds-card>') +
    '<div class="section-head"><div><h2>Execuções recentes</h2><p>' +
    executions.length +
    ' registros, sem carregar dados internos das execuções' +
    (n8nSnapshot.truncated?.executions ? ' · resultado parcial (limite de páginas)' : '') +
    '</p></div></div>' +
    (executionRows ? '<div class="repo-list">' + executionRows + '</div>' : '<ds-card><p>Nenhuma execução retornada.</p></ds-card>') +
    '</section>'
  );
}

async function loadN8n(force = false) {
  if (n8nLoading) return;
  n8nLoading = true;
  n8nError = null;
  render();
  try {
    n8nSnapshot = await getN8nOverview(force);
    if (n8nSnapshot.status === 'unavailable') n8nError = n8nSnapshot.error?.message || 'n8n indisponível';
  } catch (error) {
    n8nError = error instanceof Error ? error.message : 'Falha ao consultar n8n';
  } finally {
    n8nLoading = false;
    render();
  }
}

async function loadRecords(projectId?: string) {
  const requestVersion = ++ledgerRequestVersion;
  ledgerLoading = true;
  ledgerError = null;
  render();
  try {
    const result = await getPortalRecords(projectId);
    if (requestVersion === ledgerRequestVersion) ledgerSnapshot = result;
  } catch (e) {
    if (requestVersion === ledgerRequestVersion) ledgerError = e instanceof Error ? e.message : 'Falha ao consultar histórico';
  } finally {
    if (requestVersion === ledgerRequestVersion) {
      ledgerLoading = false;
      render();
    }
  }
}

async function loadCredentials() {
  const requestVersion = ++credentialsRequestVersion;
  credentialsLoading = true;
  credentialsError = null;
  if (!credentialsFormOpen) render();
  try {
    const result = await getCredentialCatalog(contextProjectId || undefined);
    if (requestVersion === credentialsRequestVersion) credentialsSnapshot = result;
  } catch (error) {
    if (requestVersion === credentialsRequestVersion) {
      credentialsError = error instanceof Error ? error.message : 'Falha ao consultar o catálogo de credenciais';
      if (credentialsSnapshot) credentialsSnapshot = {...credentialsSnapshot,kanbanManualVaultEnabled:false,kanbanVaultItems:[]};
    }
  } finally {
    if (requestVersion === credentialsRequestVersion) {
      credentialsLoading = false;
      if (!credentialsFormOpen) render();
    }
  }
}

async function saveCredentialForm(form: HTMLFormElement) {
  if (credentialsSaving) return;
  const data = new FormData(form);
  const consumers = String(data.get('consumers') || '').split(/\r?\n/).map(value => value.trim()).filter(Boolean);
  const input: CredentialInput = {
    id: String(data.get('id') || ''),
    name: String(data.get('name') || ''),
    type: String(data.get('type') || 'password') as CredentialInput['type'],
    credentialFormat: String(data.get('credentialFormat') || ''),
    provider: String(data.get('provider') || ''),
    service: String(data.get('service') || ''),
    purpose: String(data.get('purpose') || ''),
    account: String(data.get('account') || ''),
    scope: String(data.get('scope') || ''),
    projectIds: data.getAll('projectIds').map(value => String(value)).filter(Boolean),
    consumers,
    environment: String(data.get('environment') || ''),
    configLocation: String(data.get('configLocation') || ''),
    vaultItemName: String(data.get('vaultItemName') || credentialsDraft?.vaultItemName || ''),
    vaultItemId: String(data.get('vaultItemId') || credentialsDraft?.vaultItemId || ''),
    expiresAt: String(data.get('expiresAt') || ''),
    status: String(data.get('status') || 'active') as CredentialStatus,
    responsible: String(data.get('responsible') || ''),
    rotationMethod: String(data.get('rotationMethod') || ''),
    revokeUrl: String(data.get('revokeUrl') || ''),
    notes: String(data.get('notes') || '')
  };
  const secretInput = form.querySelector<HTMLInputElement>('[name="secret"]');
  let secret = String(data.get('secret') || '');
  const timestamp = new Date().toISOString();
  credentialsDraft = {
    ...input,
    id: input.id || '',
    createdAt: credentialsDraft?.createdAt || timestamp,
    updatedAt: timestamp
  } as CredentialRecord;
  credentialsSaving = true;
  credentialsFormOpen = true;
  credentialsError = null;
  credentialsMessage = null;
  render();
  try {
    if (secret) {
      const result = await storeCredential(input, secret);
      credentialsMessage = 'Credencial cadastrada e segredo armazenado no OpenBao (versão ' + result.vault.version + '). O valor não será exibido.';
    } else {
      const result = await saveCredential(input);
      credentialsMessage = result.action === 'created'
        ? 'Metadados cadastrados. O segredo ainda não foi armazenado no OpenBao.'
        : 'Metadados da credencial atualizados.';
    }
    credentialsDraft = null;
    credentialsFormOpen = false;
    try {
      credentialsSnapshot = await getCredentialCatalog(contextProjectId || undefined);
    } catch {
      credentialsError = 'Metadados salvos, mas a atualização da lista falhou. Use Atualizar catálogo.';
    }
  } catch (error) {
    credentialsError = error instanceof Error ? error.message : 'Falha ao salvar metadados da credencial';
  } finally {
    secret = '';
    if (secretInput) secretInput.value = '';
    credentialsSaving = false;
    render();
  }
}

async function changeCredentialStatus(id: string, status: CredentialStatus) {
  credentialsLoading = true;
  credentialsError = null;
  credentialsMessage = null;
  if (!credentialsFormOpen) render();
  try {
    await updateCredentialStatusApi(id, status);
    credentialsMessage = 'Situação atualizada somente no catálogo. Nenhuma ação de rotação ou revogação foi executada no provedor.';
    try {
      credentialsSnapshot = await getCredentialCatalog(contextProjectId || undefined);
    } catch {
      credentialsError = 'Situação salva, mas a atualização da lista falhou. Use Atualizar catálogo.';
    }
  } catch (error) {
    credentialsError = error instanceof Error ? error.message : 'Falha ao atualizar a situação da credencial';
  } finally {
    credentialsLoading = false;
    if (!credentialsFormOpen) render();
  }
}

async function loadBuildEvidence() {
  if (buildEvidenceLoading) return;
  buildEvidenceLoading = true;
  buildEvidenceError = null;
  render();
  try {
    buildEvidenceSnapshot = await getBuildEvidence();
  } catch (e) {
    buildEvidenceError = e instanceof Error ? e.message : 'Evidência automática do build indisponível';
  } finally {
    buildEvidenceLoading = false;
    render();
  }
}

async function loadMissions(projectId?: string) {
  const requestVersion = ++missionsRequestVersion;
  missionsLoading = true;
  missionsError = null;
  render();
  try {
    const result = await getMissions(projectId);
    if (requestVersion === missionsRequestVersion) missionsSnapshot = result;
  } catch (e) {
    if (requestVersion === missionsRequestVersion) missionsError = e instanceof Error ? e.message : 'Falha ao consultar missões';
  } finally {
    if (requestVersion === missionsRequestVersion) {
      missionsLoading = false;
      render();
    }
  }
}

async function submitMission(form: HTMLFormElement) {
  if (missionSubmitting) return;
  const data = new FormData(form);
  missionDraft = String(data.get('prompt') || '');
  missionSubmitting = true;
  missionMessage = null;
  missionError = null;
  missionsError = null;
  render();
  try {
    const projectId = String(data.get('projectId') || '');
    const repository = projectId === 'avisaqui'
      ? 'mmcromero/pager-virtual'
      : projectId === 'artesao_digital'
      ? 'mmcromero/fabricacao_e_orcamentos'
      : '';
    const result = await createMission({ prompt: missionDraft, projectId, repository });
    missionDraft = "";
    missionMessage = result.dispatch.status === 'dispatched'
      ? 'Missão ' + result.mission.id.slice(0, 8) + ' enviada ao Runner para planejamento read-only. Job ' + (result.dispatch.executionId || '').slice(0, 8) + '.'
      : 'Missão ' + result.mission.id.slice(0, 8) + ' registrada, mas o despacho está bloqueado: ' + (result.dispatch.code || 'runner_dispatch_failed') + '.';
  } catch (e) {
    missionError = e instanceof Error ? e.message : 'Falha ao cadastrar missão';
  } finally {
    missionSubmitting = false;
    render();
  }
  if (missionMessage) {
    try {
      missionsSnapshot = await getMissions();
    } catch (e) {
      missionsError = e instanceof Error ? e.message : 'Missão recebida, mas não foi possível atualizar a lista.';
    }
    render();
  }
}

async function loadAgentEvents(projectId?: string) {
  const requestVersion = ++agentRequestVersion;
  agentLoading = true;
  agentError = null;
  render();
  try {
    const result = await getAgentEvents({ project: projectId, limit: 100 });
    if (requestVersion === agentRequestVersion) agentSnapshot = result;
    if (requestVersion === agentRequestVersion && result.centralHistoryUnavailable) agentError = 'Histórico da Central Kanban indisponível. Mostrando os eventos do Portal.';
  } catch (e) {
    if (requestVersion === agentRequestVersion) agentError = e instanceof Error ? e.message : 'Falha ao consultar eventos de agentes';
  } finally {
    if (requestVersion === agentRequestVersion) {
      agentLoading = false;
      render();
    }
  }
}

async function loadSystemStatus() {
  if (statusLoading) return;
  statusLoading = true;
  try {
    statusSnapshot = await getSystemStatus();
  } catch {
    // Silently fall back to cached state
  } finally {
    statusLoading = false;
    render();
  }
}

async function saveLifecycle(form: HTMLFormElement) {
  if (ledgerSaving) return;
  const d = new FormData(form);
  const observed = new Date(String(d.get('observedAt') || ''));
  ledgerSaving=true; ledgerError=null; ledgerMessage=null; render();
  try {
    if (!Number.isFinite(observed.getTime())) throw new Error('Informe a data da evidência.');
    const projectId=String(d.get('projectId') || '');
    const saved=await appendPortalRecord({type:'project_lifecycle',title:'Estado do produto e fase da entrega',
      projectId,productStatus:String(d.get('productStatus') || ''),deliveryPhase:String(d.get('deliveryPhase') || ''),
      summary:String(d.get('summary') || ''),sourceUrl:String(d.get('sourceUrl') || ''),observedAt:observed.toISOString(),
      environment:String(d.get('environment') || ''),version:String(d.get('version') || ''),responsible:String(d.get('responsible') || '')});
    projectStatusRecords=[saved.record,...projectStatusRecords];
    ledgerMessage='Estado e fase registrados no histórico com integridade SHA-256.';
    await loadRecords(projectId);
    await loadProjectCardSummaries(true);
  } catch(e) { ledgerError=e instanceof Error ? e.message : 'Falha ao registrar estado e fase'; }
  finally {ledgerSaving=false;render();}
}

async function saveRecord(form: HTMLFormElement) {
  if (ledgerSaving) return;
  ledgerSaving = true;
  ledgerMessage = null;
  ledgerError = null;
  render();
  const d = new FormData(form),
    type = String(d.get('type') || '') as 'homologation' | 'evidence' | 'decision';
  try {
    await appendPortalRecord({
      type,
      title: String(d.get('title') || ''),
      summary: String(d.get('summary') || ''),
      status: String(d.get('status') || ''),
      projectId: String(d.get('projectId') || ''),
      repository: String(d.get('repository') || ''),
      sha: String(d.get('sha') || ''),
      version: String(d.get('version') || ''),
      environment: String(d.get('environment') || ''),
      responsible: String(d.get('responsible') || ''),
      origin: 'Portal',
      evidenceKind: String(d.get('evidenceKind') || 'synthetic'),
      sourceUrl: String(d.get('sourceUrl') || '')
    });
    ledgerMessage = 'Registro acrescentado ao histórico com integridade SHA-256.';
    ledgerSnapshot = await getPortalRecords();
  } catch (e) {
    ledgerError = e instanceof Error ? e.message : 'Falha ao salvar registro';
  } finally {
    ledgerSaving = false;
    render();
  }
}

function buildEvidencePanel() {
  if (buildEvidenceLoading) return '<ds-card><p>Consultando o relatório gerado no build ARM64…</p></ds-card>';
  if (buildEvidenceError) return '<ds-card><ds-alert variant="warning" title="Evidência automática indisponível">' + esc(buildEvidenceError) + '</ds-alert><ds-button variant="secondary" size="sm" data-build-evidence-refresh>Consultar novamente</ds-button></ds-card>';
  const evidence = buildEvidenceSnapshot;
  if (!evidence) return '<ds-card><p>O relatório do build ainda não foi consultado.</p><ds-button variant="secondary" size="sm" data-build-evidence-refresh>Consultar build</ds-button></ds-card>';
  return '<ds-card><div class="intro"><div><h3>Build e testes automatizados</h3><p>Relatório produzido dentro do build multi-stage no Supervisor ARM64</p></div><ds-badge variant="success">PASS · ARM64</ds-badge></div>' +
    '<div class="repo-facts"><span>Suíte Vitest: <b>' + evidence.tests.passed + '/' + evidence.tests.total + ' aprovados</b></span><span>Falhas: <b>' + evidence.tests.failed + '</b></span><span>Pendentes: <b>' + evidence.tests.pending + '</b></span><span>Suítes: <b>' + evidence.tests.passedSuites + '/' + evidence.tests.totalSuites + '</b></span><span>Node: <b>' + esc(evidence.addon.nodeVersion) + '</b></span><span>Versão: <b>' + esc(evidence.addon.version) + '</b></span></div>' +
    '<p>Build: ' + esc(date(evidence.builtAt)) + ' · Design System, TypeScript e Vite: PASS</p>' +
    '<p class="repo-detail">Commit fonte: <code>' + esc(evidence.source.commit) + '</code><br>Design System: <code>' + esc(evidence.designSystem.commit) + '</code><br>Lockfile SHA-256: <code>' + esc(evidence.lockfile.sha256) + '</code></p>' +
    '<p class="repo-detail">Esta evidência comprova a execução da suíte e a compilação no build da imagem. Não substitui homologação visual, funcional ou operacional após a instalação.</p>' +
    '<ds-button variant="secondary" size="sm" data-build-evidence-refresh>Atualizar evidência</ds-button></ds-card>';
}

function recordsPage(type: 'homologation' | 'evidence' | 'decision', projectId: string | null = contextProjectId) {
  const title = type === 'homologation' ? 'Homologações' : type === 'evidence' ? 'Evidências' : 'Decisões e histórico';
  const areaRecords = recordsForArea(ledgerSnapshot?.records || [], type);
  const records = projectId ? areaRecords.filter(r => projectIdsMatch(r.projectId, projectId)) : areaRecords;
  const statusCounts = {
    pass: records.filter(r => r.status === 'PASS').length,
    fail: records.filter(r => r.status === 'FAIL').length,
    pending: records.filter(r => new Set<string>(['NAO_EXECUTADO', 'NAO_VERIFICADO', 'BLOQUEADO', 'INDISPONIVEL']).has(r.status || '')).length
  };
  const summary = type === 'homologation'
    ? '<div class="repo-facts"><span>PASS: <b>' + statusCounts.pass + '</b></span><span>Falhas: <b>' + statusCounts.fail + '</b></span><span>Pendentes / bloqueadas: <b>' + statusCounts.pending + '</b></span></div>'
    : '<div class="repo-facts"><span>Registros manuais: <b>' + records.filter(r => r.type === (type === 'evidence' ? 'evidence' : 'decision')).length + '</b></span><span>Eventos automáticos: <b>' + records.filter(r => new Set<string>(['agent_event', 'timeline_event', 'mission', 'mission_status']).has(r.type)).length + '</b></span></div>';
  const emptyMessage = type === 'homologation'
    ? 'Nenhuma homologação registrada. Resultados só aparecem após uma validação real ser registrada; publicação ou instalação isolada não significa PASS.'
    : type === 'evidence'
    ? 'Nenhuma evidência disponível ainda. Evidências manuais, eventos reais de agentes e marcos históricos aparecerão aqui conforme forem registrados nas fontes.'
    : 'Nenhuma decisão ou marco registrado ainda. Decisões humanas, missões e eventos de ciclo de vida aparecerão aqui sem duplicar o ledger.';

  const buildEvidence = type === 'homologation' && projectId === 'portal-governanca' ? buildEvidencePanel() : '';
  const statusOptions = ['PASS', 'FAIL', 'NAO_EXECUTADO', 'NAO_VERIFICADO', 'BLOQUEADO', 'INDISPONIVEL']
    .map(x => '<option value="' + x + '">' + x.replaceAll('_', ' ') + '</option>')
    .join('');

  const note =
    '<p class="repo-detail"><b>Nota de automação:</b> Atividades rotineiras dos agentes são registradas automaticamente via protocolo no Centro de Comando. Use este formulário para decisões humanas, homologações manuais, critérios de aceite e aprovações formais.</p>';

  const form =
    '<ds-card><form class="registration-form" data-ledger-form><input type="hidden" name="type" value="' +
    type +
    '">' +
    note +
    '<label for="record-title">Título</label><input id="record-title" name="title" maxlength="160" required placeholder="Ex.: Homologação da release candidate dev.27">' +
    '<label for="record-summary">Descrição / justificativa</label><textarea id="record-summary" name="summary" rows="3" maxlength="2000" required placeholder="Descreva os critérios, escopo e decisão humana realizada"></textarea>' +
    (type === 'homologation' ? '<label for="record-status">Estado</label><select id="record-status" name="status" required>' + statusOptions + '</select>' : '') +
    (type === 'evidence' ? '<label for="record-kind">Tipo de evidência</label><select id="record-kind" name="evidenceKind"><option value="real">Real / operacional</option><option value="synthetic">Sintética / automatizada</option></select>' : '') +
    (projectId ? '<input type="hidden" name="projectId" value="' + esc(projectId) + '"><p class="repo-detail">Registro vinculado automaticamente ao projeto ' + esc(projectId) + '.</p>' : '<label for="record-project">ID do projeto (opcional)</label><input id="record-project" name="projectId" maxlength="64" placeholder="Ex.: portal-governanca">') +
    '<label for="record-repo">Repositório (opcional)</label><input id="record-repo" name="repository" maxlength="160" placeholder="Ex.: mmcromero/portal-governanca">' +
    '<label for="record-sha">SHA (opcional)</label><input id="record-sha" name="sha" maxlength="64" pattern="[a-fA-F0-9]{7,64}" placeholder="Ex.: 8b23be1">' +
    '<label for="record-version">Versão (opcional)</label><input id="record-version" name="version" maxlength="64" placeholder="Ex.: 0.1.0-dev.27">' +
    '<label for="record-env">Ambiente</label><input id="record-env" name="environment" maxlength="80" placeholder="Ex.: Home Assistant ARM64, Raspberry Pi 4">' +
    '<label for="record-owner">Responsável humano</label><input id="record-owner" name="responsible" maxlength="80" placeholder="Ex.: Proprietário / QA">' +
    '<label for="record-url">Link da fonte (opcional)</label><input id="record-url" name="sourceUrl" type="url" maxlength="500" placeholder="https://...">' +
    '<div class="registration-actions"><button class="primary-action" type="submit" ' +
    (ledgerSaving ? 'disabled' : '') +
    '>' +
    (ledgerSaving ? 'Registrando…' : 'Registrar no histórico') +
    '</button></div><small>Registros são somente acréscimo. Não há edição ou exclusão pela interface.</small></form></ds-card>';

  const list = records
    .map(
      r =>
        '<article class="repo-card"><div class="repo-top"><div><strong>' +
        esc(r.title) +
        '</strong><small>' +
        date(r.occurredAt || r.createdAt) +
        ' · ' +
        esc(r.responsible || 'Responsável não informado') +
        ' · ' +
        (r.evidenceKind === 'real' ? 'Evidência real' : r.evidenceKind === 'synthetic' ? 'Evidência sintética' : esc(recordSourceLabel(r))) +
        '</small></div><ds-badge variant="' +
        (r.status === 'PASS' ? 'success' : r.status === 'FAIL' ? 'error' : 'neutral') +
        '">' +
        esc(r.type === 'project_lifecycle' ? [r.productStatus ? 'Produto: '+(productStatusLabels[r.productStatus as ProjectLifecycleStatus]||r.productStatus) : '',r.deliveryPhase ? 'Entrega: '+(deliveryPhaseLabels[r.deliveryPhase as DeliveryPhase]||r.deliveryPhase) : ''].filter(Boolean).join(' · ') : (r.status || r.type).replaceAll('_', ' ')) +
        '</ds-badge></div><p>' +
        esc(r.summary) +
        '</p><div class="repo-facts"><span>Projeto: <b>' +
        esc(r.projectId || '—') +
        '</b></span><span>Ambiente: <b>' +
        esc(r.environment || '—') +
        '</b></span><span>Versão: <b>' +
        esc(r.version || '—') +
        '</b></span><span>Fonte: <b>' +
        esc(r.sourceName || r.agentId || r.origin || '—') +
        '</b></span><span>SHA: <b>' +
        esc(r.sha || '—') +
        '</b></span></div><small class="repo-detail">Hash: <code>' +
        esc(r.hash.slice(0, 16)) +
        '…</code> · Anterior: <code>' +
        esc(r.previousHash.slice(0, 16)) +
        '…</code></small>' +
        (r.sourceUrl ? '<p><a href="' + esc(r.sourceUrl) + '" target="_blank" rel="noopener noreferrer">Abrir fonte</a></p>' : '') +
        '</article>'
    )
    .join('');

  return (
    '<section><div class="intro"><div><h2>' +
    title +
    '</h2><p>Registros persistentes em /data, com encadeamento SHA-256 e sem operações de edição/exclusão.</p></div><ds-badge variant="' +
    (ledgerSnapshot?.integrity === 'valid' ? 'success' : 'warning') +
    '">' +
    (ledgerSnapshot?.integrity === 'valid' ? 'Integridade verificada' : 'Aguardando verificação') +
    '</ds-badge></div>' +
    (ledgerError ? '<ds-alert variant="warning" title="Histórico">' + esc(ledgerError) + '</ds-alert>' : '') +
    (ledgerMessage ? '<ds-alert variant="success" title="Registro salvo">' + esc(ledgerMessage) + '</ds-alert>' : '') +
    summary +
    buildEvidence +
    form +
    '<div class="section-head"><div><h2>Registros</h2><p>' +
    records.length +
    ' exibidos · ' +
    (ledgerSnapshot?.total ?? 0) +
    ' no ledger · últimos 500 disponíveis</p></div><ds-button variant="secondary" size="sm" data-ledger-refresh>Atualizar</ds-button></div>' +
    (list ? '<div class="repo-list">' + list + '</div>' : '<ds-card><p>' + esc(emptyMessage) + '</p></ds-card>') +
    '</section>'
  );
}

function body() {
  if (view === 'tools') return '<section data-tools-root class="tools-page"></section>';
  if (view === 'overview') return overview();
  if (view === 'executions') return '<div data-forja-monitor></div>';
  if (view === 'agents') return agentsPage();
  if (view === 'missions') return missionsPage();
  if (view === 'credentials') return credentialCatalogPage({catalog:credentialsSnapshot,projects:projects(),contextProjectId,filter:credentialsFilter,draft:credentialsDraft,formOpen:credentialsFormOpen,loading:credentialsLoading,error:credentialsError,message:credentialsMessage,saving:credentialsSaving});
  const project = activeProject();
  if (view === 'projects' && project) return projectDetail(project);
  if (view === 'projects' && contextProjectId && !project) return '<section><ds-alert variant="warning" title="Projeto indisponível">O contexto ' + esc(contextProjectId) + ' não foi encontrado no portfólio consultado. O Portal preservou a referência e não selecionou outro projeto.</ds-alert><ds-button data-view="projects">Voltar ao portfólio</ds-button></section>';
  if (view === 'projects')
    return (
      '<section><div class="intro"><div><h2>Portfólio de projetos</h2><p>Entre em cada projeto para consultar desenvolvimento, homologações, evidências, decisões e recursos vinculados.</p></div><ds-button data-view="register">Cadastrar projeto</ds-button></div><div class="projects">' +
      (projects().length ? projects().map(projectCard).join('') : '<ds-card><h3>Nenhum projeto identificado</h3><p>Adicione .portal-governanca.json à raiz de um repositório ou use Cadastrar projeto.</p></ds-card>') +
      '</div>' + portfolioRepositoryCatalog() + '</section>'
    );
  if (view === 'register') return registrationPage();
  if (view === 'environments') return environments();
  if (view === 'automations') return automations();
  return '<section><div class="intro"><div><h2>Não encontrado</h2></div></div></section>';
}

function navIcon(id: View): string {
  const paths: Record<View,string> = {
    overview:'<path d="M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3Z"/>',
    projects:'<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H10l2 2h7.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5Z"/>',
    missions:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',
    executions:'<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    agents:'<rect x="4" y="7" width="16" height="13" rx="3"/><path d="M12 3v4M9 12h.01M15 12h.01M8 16h8"/>',
    automations:'<path d="m13 2-9 12h7l-1 8 10-13h-7Z"/>',
    environments:'<rect x="3" y="3" width="18" height="7" rx="1.5"/><rect x="3" y="14" width="18" height="7" rx="1.5"/><path d="M7 6.5h.01M7 17.5h.01"/>',
    credentials:'<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    tools:'<path d="M4 7h16v13H4zM8 7V4h8v3M4 12h16M10 12v3h4v-3"/>',
    register:'<path d="M12 5v14M5 12h14"/>'
  };
  return '<span class="nav-icon"><svg viewBox="0 0 24 24" aria-hidden="true">' + (paths[id] || paths.overview) + '</svg></span>';
}
function uiIcon(name: string, className = "ico-svg"): string {
  const paths: Record<string,string> = {
    github:'<path fill="currentColor" d="M12 .9a11.1 11.1 0 0 0-3.51 21.63c.55.1.76-.24.76-.54v-2.08c-3.1.67-3.75-1.32-3.75-1.32-.5-1.28-1.24-1.62-1.24-1.62-1.01-.69.08-.68.08-.68 1.12.08 1.71 1.15 1.71 1.15 1 .1.76 2.02 3.23 1.42.1-.72.39-1.21.7-1.49-2.48-.28-5.09-1.24-5.09-5.52 0-1.22.44-2.22 1.15-3-.12-.28-.5-1.42.11-2.96 0 0 .94-.3 3.05 1.14a10.6 10.6 0 0 1 5.55 0c2.11-1.44 3.05-1.14 3.05-1.14.61 1.54.23 2.68.11 2.96.72.78 1.15 1.78 1.15 3 0 4.29-2.61 5.23-5.1 5.51.4.35.75 1.03.75 2.08v3.08c0 .3.2.65.77.54A11.1 11.1 0 0 0 12 .9Z"/>',
    layers:'<path d="m12 2 10 5.5-10 5.5L2 7.5 12 2Z M2 12l10 5.5L22 12 M2 16.5 12 22l10-5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>',
    n8n:'<g fill="none" stroke="currentColor" stroke-width="1.8"><path d="M6 12 18 5M6 12l12 7"/></g><g fill="currentColor"><circle cx="5" cy="12" r="3"/><circle cx="19" cy="4.5" r="3"/><circle cx="19" cy="19.5" r="3"/></g>',
    bot:'<g fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="7" width="16" height="13" rx="3"/><path d="M12 3v4M9 12h.01M15 12h.01M8 16h8M2 11v5M22 11v5M9 20v2M15 20v2"/></g><circle cx="12" cy="3" r="1.5" fill="currentColor"/>',
    check:'<path d="m5 12 4.5 4.5L19 7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    refresh:'<path d="M20 7v5h-5M4 17v-5h5M5.5 9A7 7 0 0 1 18 6l2 2M4 16l2 2a7 7 0 0 0 12.5-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>',
    info:'<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 11v5m0-8h.01" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    folder:'<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H10l2 2h7.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>',
    branch:'<circle cx="6" cy="5" r="2" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="18" cy="19" r="2" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="6" cy="19" r="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M6 7v10m0-6c0-3 12-1 12-5v11" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
    calendar:'<rect x="3" y="5" width="18" height="16" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M7 3v4m10-4v4M3 10h18" fill="none" stroke="currentColor" stroke-width="1.8"/>',
    lock:'<rect x="4" y="10" width="16" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M8 10V7a4 4 0 0 1 8 0v3" fill="none" stroke="currentColor" stroke-width="1.8"/>'
  };
  return '<svg class="' + className + '" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + (paths[name] || paths.info) + '</svg>';
}
function syncInitialLoadingOverlay(shell: HTMLElement) {
  const initialLoading = loading && !snapshot && view !== 'tools';
  document.body.classList.toggle('portal-initial-loading', initialLoading);
  shell.inert = initialLoading;
  shell.setAttribute('aria-busy', initialLoading ? 'true' : 'false');

  const skipLink = app!.querySelector<HTMLAnchorElement>('.skip');
  if (skipLink) skipLink.inert = initialLoading;

  let overlay = app!.querySelector<HTMLElement>('.initial-loading-overlay');
  if (!initialLoading) {
    overlay?.remove();
    return;
  }
  if (overlay) return;

  overlay = document.createElement('div');
  overlay.className = 'initial-loading-overlay';
  overlay.setAttribute('role', 'status');
  overlay.setAttribute('aria-live', 'polite');
  overlay.setAttribute('aria-atomic', 'true');
  overlay.innerHTML = '<div class="initial-loading-panel"><span class="initial-loading-spinner" aria-hidden="true"></span><p class="initial-loading-message">Carregando informações do GitHub...</p></div>';
  app!.append(overlay);
}

function bindProjectCardEvents(root: ParentNode) {
  root.querySelectorAll<HTMLElement>('[data-project-chat]').forEach(button =>
    button.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      startProjectChat(button);
    })
  );
  root.querySelectorAll<HTMLElement>('[data-project]').forEach(b =>
    b.addEventListener('click', () => {
      selected = projects().find(p => p.id === b.dataset.project) || null;
      contextProjectId = selected?.id || null;
      projectSection = 'overview';
      view = 'projects';
      syncRoute();
      render();
      document.querySelector<HTMLElement>('#main-content')?.focus({preventScroll:true});
      if(selected)void loadTimeline(selected.id);
    })
  );
}

function render() {
  const projectFocused = view === 'projects' && !!activeProject();
  const status = lastError
    ? snapshot
      ? 'Atualização falhou · dados anteriores'
      : lastErrorCode === 'GITHUB_NOT_CONFIGURED'
      ? 'GitHub não configurado'
      : 'GitHub indisponível'
    : snapshot
    ? 'GitHub consultado'
    : 'GitHub não consultado';

  // O App Shell e as regiões globais são criados uma vez. Nas rotas seguintes,
  // somente main recebe o novo conteúdo; header, navegação e footer permanecem.
  if (!app!.querySelector('ds-app-shell')) {
    app!.innerHTML = '<a class="skip" href="#main-content">Pular para o conteúdo</a><ds-app-shell class="shell workspace"><header data-ds-region="header"></header><nav data-ds-region="navigation" aria-label="Seções principais" class="sidebar"><a class="brand" href="#overview"><img class="brand-mark" src="./brand-icon.png" alt="Fábrica de Ideias"><span><b>Governança</b><small>CENTRO DE COMANDO</small></span></a><p class="nav-label">Acompanhamento</p><div class="sidebar-links">' + nav.map(n => '<button data-view="' + n.id + '">' + navIcon(n.id) + '<span>' + n.label + '</span></button>').join('') + '</div><div class="side-foot"><ds-badge variant="info">GitHub integrado</ds-badge><p>Protocolo de agentes ativo</p></div></nav><main data-ds-region="main" id="main-content" tabindex="-1"></main><footer data-ds-region="footer">Portal de Governança · Centro de Comando e Portfólio <span>GitHub · Ingress · Supervisor · n8n · Protocolo de Agentes</span></footer></ds-app-shell>';
    const navOnce = app!.querySelector<HTMLElement>('nav[data-ds-region="navigation"]')!;
    navOnce.addEventListener('click', event => {
      const button = (event.target as Element).closest<HTMLButtonElement>('[data-view]');
      if (!button) return;
      view = button.dataset.view as View;
      if(view==='tools')selectedToolId=null;
      selected = view === 'projects' && contextProjectId ? projects().find(p => p.id === contextProjectId) || null : null;
      registerMessage = null;
      registerError = null;
      syncRoute();
      render();
      document.querySelector<HTMLElement>('#main-content')?.focus({preventScroll:true});
      if ((view === 'register' || (view === 'projects' && !selected)) && !catalog && !catalogLoading) void loadCatalog();
      if (view === 'environments' && !supervisorSnapshot && !supervisorLoading && !supervisorError) void loadSupervisor(false);
      if (view === 'automations' && !n8nSnapshot && !n8nLoading && !n8nError) void loadN8n(false);
      if (view === 'agents') void loadAgentEvents(contextProjectId || undefined);
      if (view === 'missions') void loadMissions(contextProjectId || undefined);
      if (view === 'credentials') void loadCredentials();
      if (view === 'projects' && selected) void loadTimeline(selected.id);
    });
  }

  const shell = app!.querySelector<HTMLElement>('ds-app-shell')!;
  const header = app!.querySelector<HTMLElement>('header[data-ds-region="header"]')!;
  const globalNav = app!.querySelector<HTMLElement>('nav[data-ds-region="navigation"]')!;
  const main = app!.querySelector<HTMLElement>('main[data-ds-region="main"]')!;
  syncInitialLoadingOverlay(shell);
  // Header, navegação e footer são regiões globais permanentes em todas as rotas.
  // A navegação nunca é ocultada; somente o conteúdo de main é substituído.
  globalNav.hidden = false;
  header.className = 'topbar';
  header.innerHTML = '<div class="page-title"><div class="kicker">ECOSSISTEMA MMCROMERO</div><h1>' +
    (projectFocused ? 'Central do Projeto' : view === 'register' ? 'Cadastrar projeto' : nav.find(n => n.id === view)?.label) +
    '</h1>' + projectContextSelector() + '</div><div class="top-actions">' +
    '<span class="connection"><span class="connection-dot"></span>' + esc(status) + '</span>' +
    '<button class="btn primary" type="button" data-refresh ' + (loading ? 'disabled' : '') + '>' +
    uiIcon('refresh') + (loading ? 'Consultando…' : 'Atualizar GitHub') + '</button></div>';
  const priorMonitor=main.querySelector<HTMLElement>("[data-forja-monitor]");
  const kanbanScope=view==="projects"&&selected&&projectSection==="kanban"
    ? {projectId:selected.id,repositories:selected.repositories.map(repo=>repo.fullName)} : null;
  const kanbanKey=kanbanScope?JSON.stringify(kanbanScope):null;
  const reuseKanban=Boolean(projectKanbanMount&&projectKanbanMount.key===kanbanKey);
  if(projectKanbanMount&&projectKanbanMount.key!==kanbanKey){
    projectKanbanMount.dispose();projectKanbanMount=null;
  }
  if(view==='tools'){
    if(!toolsMount||toolsMount.id!==selectedToolId){
      toolsMount?.dispose();
      main.innerHTML = body();
      const root=main.querySelector<HTMLElement>('[data-tools-root]')!;
      toolsMount={id:selectedToolId,dispose:mountTools(root,selectedToolId,id=>{
        selectedToolId=id;syncRoute();render();
      })};
    }
  }else{
    toolsMount?.dispose();toolsMount=null;
    if(!projectKanbanMount){
      main.innerHTML = body();
      const kanbanRoot=main.querySelector<HTMLElement>('[data-project-kanban]');
      if(kanbanRoot&&kanbanKey&&kanbanScope)projectKanbanMount={
        key:kanbanKey,dispose:mountTools(kanbanRoot,'central-kanban',()=>{},kanbanScope)
      };
    }
  }
  const monitorRoot=main.querySelector<HTMLElement>('[data-forja-monitor]');
  const monitorProject=view==='projects'?activeProject()?.id||null:null;
  const monitorKey=monitorRoot?view+":"+String(monitorProject):null;
  if(monitorRoot&&priorMonitor&&forjaMonitorKey===monitorKey&&forjaMonitorDispose)monitorRoot.replaceWith(priorMonitor);
  else{
    forjaMonitorDispose?.();forjaMonitorDispose=null;forjaMonitorKey=monitorKey;
    if(monitorRoot)forjaMonitorDispose=mountForjaMonitor(monitorRoot,monitorProject);
  }
  if (!reuseKanban) bindProjectCardEvents(main);
  if (!reuseKanban) main.querySelectorAll<HTMLElement>('[data-view]').forEach(button => {
    button.addEventListener('click', () => {
      view = button.dataset.view as View;
      selected = view === 'projects' && contextProjectId ? projects().find(p => p.id === contextProjectId) || null : null;
      if (view !== 'register') { registerMessage = null; registerError = null; }
      syncRoute();
      render();
      document.querySelector<HTMLElement>('#main-content')?.focus({preventScroll:true});
      if ((view === 'register' || (view === 'projects' && !selected)) && !catalog && !catalogLoading) void loadCatalog();
      if (view === 'projects' && selected) void loadTimeline(selected.id);
    });
  });
  globalNav.querySelectorAll<HTMLButtonElement>('[data-view]').forEach(button => {
    if (button.dataset.view === view) button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  });
  header.querySelector<HTMLElement>('[data-refresh]')?.addEventListener('click', () => void refresh(true));



  if (!reuseKanban) main.querySelectorAll<HTMLButtonElement>('[data-project-section]').forEach(b =>
    b.addEventListener('click', () => {
      const project = activeProject();
      if (!project) return;
      projectSection = b.dataset.projectSection as ProjectSection;
      syncRoute();
      render();
      if (['homologation','evidence','decisions'].includes(projectSection)) void loadRecords(project.id);
      if (projectSection === 'homologation' && project.id === 'portal-governanca' && !buildEvidenceSnapshot && !buildEvidenceLoading) void loadBuildEvidence();
      if (projectSection === 'agents') void loadAgentEvents(project.id);
      if (projectSection === 'environments') void loadSupervisor(false);
      if (projectSection === 'resources') { void loadSupervisor(false); void loadN8n(false); }
    })
  );

  header.querySelector<HTMLSelectElement>('[data-project-context]')?.addEventListener('change', event => {
    const value = (event.currentTarget as HTMLSelectElement).value || null;
    contextProjectId = value;
    selected = value ? projects().find(p => p.id === value) || null : null;
    if (value && ['overview','projects','register'].includes(view)) {
      const keepKanban = view === 'projects' && projectSection === 'kanban';
      view = 'projects'; projectSection = keepKanban ? 'kanban' : 'overview';
    }
    else if (!value && view === 'projects') projectSection = 'overview';
    syncRoute();
    render();
    if (selected) void loadTimeline(selected.id);
    if (view === 'projects' && selected) {
      if (['homologation','evidence','decisions'].includes(projectSection)) void loadRecords(selected.id);
      if (projectSection === 'agents') void loadAgentEvents(selected.id);
      if (projectSection === 'environments') void loadSupervisor(false);
      if (projectSection === 'resources') { void loadSupervisor(false); void loadN8n(false); }
      if (projectSection === 'homologation' && selected.id === 'portal-governanca' && !buildEvidenceSnapshot && !buildEvidenceLoading) void loadBuildEvidence();
    }
    if (view === 'missions') void loadMissions(contextProjectId || undefined);
    if (view === 'agents') void loadAgentEvents(contextProjectId || undefined);
    if (view === 'environments') void loadSupervisor(false);
    if (view === 'automations') void loadN8n(false);
    if (view === 'credentials') void loadCredentials();
  });

  if (!reuseKanban) main.querySelector<HTMLElement>('[data-back]')?.addEventListener('click', () => {
    selected = null;
    contextProjectId = null;
    projectSection = 'overview';
    syncRoute();
    render();
    document.querySelector<HTMLElement>('#main-content')?.focus({preventScroll:true});
  });

  header.querySelector<HTMLElement>('[data-refresh]')?.addEventListener('click', () => void refresh(true));
  main.querySelector<HTMLElement>('[data-ha-refresh]')?.addEventListener('click', () => void loadSupervisor(true));
  main.querySelector<HTMLElement>('[data-n8n-refresh]')?.addEventListener('click', () => void loadN8n(true));
  main.querySelector<HTMLElement>('[data-ledger-refresh]')?.addEventListener('click', () => void loadRecords());
  main.querySelector<HTMLElement>('[data-build-evidence-refresh]')?.addEventListener('click', () => void loadBuildEvidence());
  main.querySelector<HTMLElement>('[data-timeline-refresh]')?.addEventListener('click', () => { if(selected)void loadTimeline(selected.id,true); });
  main.querySelector<HTMLElement>('[data-timeline-cancel]')?.addEventListener('click', async () => {
    if(!selected||!window.confirm('Registrar o CANCELAMENTO deste projeto? A decisão será permanente no histórico e encerrará o contador de existência.'))return;
    timelineLoading=true;timelineError=null;render();
    try{timelineSnapshot=await cancelProjectTimeline(selected.id);projectTimelineCards.set(selected.id,timelineSnapshot);if(timelineSnapshot.serverNow)timelineServerOffset=Date.parse(timelineSnapshot.serverNow)-Date.now();}
    catch(error){timelineError=error instanceof Error?error.message:'Não foi possível registrar o cancelamento.';}
    finally{timelineLoading=false;render();}
  });
  main.querySelector<HTMLElement>('[data-timeline-end]')?.addEventListener('click', async () => {
    if(!selected||!window.confirm('Registrar o encerramento deste projeto? O evento será permanente no histórico e congelará o contador de existência.'))return;
    timelineLoading=true;timelineError=null;render();
    try{timelineSnapshot=await endProjectTimeline(selected.id);projectTimelineCards.set(selected.id,timelineSnapshot);if(timelineSnapshot.serverNow)timelineServerOffset=Date.parse(timelineSnapshot.serverNow)-Date.now();}
    catch(error){timelineError=error instanceof Error?error.message:'Não foi possível registrar o encerramento.';}
    finally{timelineLoading=false;render();}
  });
  main.querySelector<HTMLElement>('[data-agent-refresh]')?.addEventListener('click', () => void loadAgentEvents());
  main.querySelector<HTMLElement>('[data-mission-refresh]')?.addEventListener('click', () => void loadMissions());

  const missionForm = main.querySelector<HTMLFormElement>('[data-mission-form]');
  missionForm?.addEventListener('submit', event => {
    event.preventDefault();
    void submitMission(missionForm);
  });

  const lifecycleForm = main.querySelector<HTMLFormElement>('[data-lifecycle-form]');
  lifecycleForm?.addEventListener('submit', event => { event.preventDefault(); void saveLifecycle(lifecycleForm); });

  const ledgerForm = main.querySelector<HTMLFormElement>('[data-ledger-form]');
  ledgerForm?.addEventListener('submit', event => {
    event.preventDefault();
    void saveRecord(ledgerForm);
  });

  main.querySelector<HTMLElement>('[data-credential-refresh]')?.addEventListener('click', () => void loadCredentials());
  main.querySelector<HTMLElement>('[data-credential-new]')?.addEventListener('click', () => {
    credentialsDraft = null;
    credentialsFormOpen = true;
    render();
    main.querySelector<HTMLElement>('.credential-editor')?.scrollIntoView({behavior:'smooth',block:'start'});
  });
  main.querySelector<HTMLElement>('[data-credential-cancel]')?.addEventListener('click', () => {
    credentialsDraft = null;
    credentialsFormOpen = false;
    render();
  });
  main.querySelector<HTMLDetailsElement>('.credential-editor')?.addEventListener('toggle', event => {
    credentialsFormOpen = (event.currentTarget as HTMLDetailsElement).open;
  });
  const operationForm = main.querySelector<HTMLFormElement>('[data-credential-operation]');
  if (operationForm) mountCredentialOperations(operationForm, runCredentialOperation);
  const externalForm = main.querySelector<HTMLFormElement>('[data-external-profiles]');
  if (externalForm) mountExternalProfiles(externalForm, applyExternalProfileOperation);
  main.querySelectorAll<HTMLFormElement>('[data-kanban-credential-form]').forEach(form =>
    mountKanbanCredentialIntake(form, storeKanbanCredential, async (credentialId, receipt) => {
      const label = credentialId === 'github-pat-positive' ? 'PAT positivo' : 'PAT negativo';
      const result = receipt as {alreadyStored?:boolean;recoveredAfterAmbiguousResponse?:boolean};
      credentialsError = null;
      credentialsMessage = result.alreadyStored
        ? label + ' já estava armazenada no OpenBao. Nenhum valor novo foi enviado.'
        : result.recoveredAfterAmbiguousResponse
          ? label + ' armazenada no OpenBao após reconciliação; versão 1 confirmada.'
          : label + ' armazenada no OpenBao; versão 1 confirmada.';
      await loadCredentials();
    }, async (credentialId, error) => {
      const label = credentialId === 'github-pat-positive' ? 'PAT positivo' : 'PAT negativo';
      const {code,stage} = (error ?? {}) as {code?:string;stage?:string};
      const details = [code,stage && 'etapa ' + stage].filter(Boolean).join(' · ');
      credentialsMessage = null;
      await loadCredentials();
      const refreshError = credentialsError;
      const state = credentialsSnapshot?.kanbanVaultItems?.find(item => item.credentialId === credentialId)?.state;
      if (!refreshError && state === 'stored') {
        credentialsMessage = label + ' confirmado no OpenBao após a releitura. Nenhum reenvio é necessário.';
      } else {
        credentialsError = label + ': gravação não confirmada' + (details ? ' (' + details + ')' : '') + '. ' +
          (refreshError
            ? 'A releitura do catálogo falhou: ' + refreshError
            : credentialsSnapshot?.kanbanManualVaultEnabled && (state === 'empty' || state === undefined)
              ? 'Confira o cartão atualizado antes de uma nova tentativa.'
              : 'Atualize o catálogo para confirmar o estado do item.');
      }
      render();
    })
  );

  const credentialForm = main.querySelector<HTMLFormElement>('[data-credential-form]');
  credentialForm?.addEventListener('submit', event => {
    event.preventDefault();
    void saveCredentialForm(credentialForm);
  });
  main.querySelectorAll<HTMLButtonElement>('[data-credential-edit]').forEach(button => {
    button.addEventListener('click', () => {
      const item = credentialsSnapshot?.items.find(entry => entry.id === button.dataset.credentialEdit);
      if (!item) return;
      credentialsDraft = item;
      credentialsFormOpen = true;
      render();
      main.querySelector<HTMLElement>('.credential-editor')?.scrollIntoView({behavior:'smooth',block:'start'});
    });
  });
  main.querySelectorAll<HTMLButtonElement>('[data-credential-status]').forEach(button => {
    button.addEventListener('click', () => {
      const id = button.dataset.credentialId;
      const status = button.dataset.credentialStatus as CredentialStatus | undefined;
      if (id && status) void changeCredentialStatus(id,status);
    });
  });
  const credentialFilterForm = main.querySelector<HTMLFormElement>('[data-credential-filter]');
  credentialFilterForm?.addEventListener('submit', event => {
    event.preventDefault();
    const data = new FormData(credentialFilterForm);
    credentialsFilter = {q:String(data.get('q')||''),status:String(data.get('status')||''),type:String(data.get('type')||'')};
    if (!credentialsFormOpen) render();
  });

  bindRepositoryCatalogEvents(main);
}

async function refresh(force = false) {
  if (loading) return;
  loading = true;
  lastError = null;
  lastErrorCode = null;
  let refreshRecommended = false;
  render();
  try {
    snapshot = await getPortfolio(force);
    lastChecked = snapshot.checkedAt;
    refreshRecommended = !force && snapshot.refreshRecommended === true;
    selected = contextProjectId ? snapshot.projects.find(p => p.id === contextProjectId) || null : null;
  } catch (error) {
    lastError = error instanceof Error ? error.message : 'Falha desconhecida na consulta GitHub';
    lastErrorCode = (error as { code?: string })?.code || null;
  } finally {
    loading = false;
    selected = contextProjectId ? projects().find(p => p.id === contextProjectId) || null : null;
    render();
    if (snapshot) {
      if (view === 'projects' && !selected && !catalog && !catalogLoading) void loadCatalog();
      if (view === 'projects' && selected) {
        if (projectSection === 'overview') void loadTimeline(selected.id);
        if (['homologation','evidence','decisions'].includes(projectSection)) void loadRecords(selected.id);
        if (projectSection === 'homologation' && selected.id === 'portal-governanca' && !buildEvidenceSnapshot) void loadBuildEvidence();
        if (projectSection === 'agents') void loadAgentEvents(selected.id);
        if (projectSection === 'environments') void loadSupervisor(false);
        if (projectSection === 'resources') { void loadSupervisor(false); void loadN8n(false); }
      }
      if (view === 'missions') void loadMissions(contextProjectId || undefined);
      if (view === 'agents') void loadAgentEvents(contextProjectId || undefined);
      if (view === 'environments') void loadSupervisor(false);
      if (view === 'automations') void loadN8n(false);
      if (view === 'credentials') void loadCredentials();
      void loadProjectCardSummaries(force);
      if (refreshRecommended) void refresh(true);
    }
  }
}

// Inicialização
window.addEventListener('hashchange', restoreRouteFromHash);
window.addEventListener('popstate', restoreRouteFromHash);
render();
void refresh(false);
if (view === 'credentials') void loadCredentials();
void loadSystemStatus();
void loadAgentEvents();

// Polling suave de eventos de agentes a cada 60s
setInterval(() => {
  if (!agentLoading) void loadAgentEvents();
}, 60_000);

// Atualiza os contadores temporais sem nova consulta enquanto o detalhe está aberto.
setInterval(() => {
  if (view === 'projects' && selected && timelineSnapshot && timelineProjectId === selected.id && !timelineLoading) render();
  else if (view === 'projects' && !selected && projectTimelineCards.size) render();
}, 60_000);
