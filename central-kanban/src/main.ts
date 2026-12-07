import { mountProjectKanban } from "./project-kanban";
import "./app.css";

type Target = { projectId: string; repository: string; name?: string };
type ContextMessage = {
  type: "portal-tool-context";
  contractVersion: "1.0";
  toolId: "central-kanban";
  projectId: string;
  repository: string;
};

const root: HTMLElement = (() => {
  const element = document.querySelector<HTMLElement>("#app");
  if (!element) throw new Error("APP_ROOT_MISSING");
  return element;
})();

let targets: Target[] = [];
let activeTarget: Target | null = null;
let contextPending: ContextMessage | null = null;
const embedded = window.parent !== window && document.body.dataset.portalEmbedded === "1";
let disposeBoard: (() => void) | null = null;
let contextLifetime: AbortController | null = null;

function disposeContext(): void {
  disposeBoard?.();
  disposeBoard = null;
  contextLifetime?.abort();
  contextLifetime = null;
  activeTarget = null;
}

function escapeHtml(value: string): string {
  const entities: Record<string, string> = {
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  };
  return value.replace(/[&<>"']/g, character => entities[character] || character);
}

function safeEventText(value: unknown, max: number): string {
  if (typeof value !== "string") return "";
  return value.slice(0, max)
    .replace(/-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?-----END [^-]*PRIVATE KEY-----/gi, "[CHAVE REDIGIDA]")
    .replace(/Bearer\s+[A-Za-z0-9._-]{16,}/gi, "Bearer [SEGREDO REDIGIDO]")
    .replace(/\bgh[pousr]_[A-Za-z0-9]{20,}\b/g, "[TOKEN REDIGIDO]")
    .replace(/\bgithub_pat_[A-Za-z0-9_]{20,}\b/g, "[TOKEN REDIGIDO]")
    .replace(/\bsk-[A-Za-z0-9]{20,}\b/g, "[TOKEN REDIGIDO]")
    .replace(/\bxox[baprs]-[A-Za-z0-9-]{10,}\b/g, "[TOKEN REDIGIDO]")
    .replace(/\bAKIA[0-9A-Z]{16}\b/g, "[CHAVE REDIGIDA]");
}

function showMessage(title: string, message: string, error = false): void {
  disposeContext();
  root.innerHTML = '<main class="app-shell"><header class="app-header"><div><p class="eyebrow">FÁBRICA DE IDEIAS</p><h1>Central Kanban</h1></div></header><section class="app-message' +
    (error ? ' is-error' : '') + '"><strong>' + escapeHtml(title) + '</strong><p>' + escapeHtml(message) + '</p></section></main>';
}

async function publishEventSnapshot(projectId: string, signal: AbortSignal): Promise<void> {
  if (!embedded || readOnly) return;
  const repositories = targets.filter(item => item.projectId === projectId).map(item => item.repository);
  if (!repositories.length) return;
  try {
    const url = new URL("api/v1/agent-events", document.baseURI);
    url.searchParams.set("project", projectId);
    url.searchParams.set("limit", "100");
    const response = await fetch(url, { cache: "no-store", signal });
    if (!response.ok) return;
    const payload = await response.json();
    const allowed = new Set(repositories);
    const events = Array.isArray(payload?.events) ? payload.events
      .filter((event: any) => event && typeof event === "object" && allowed.has(event.repository))
      .map((event: any) => ({
        id: typeof event.id === "string" ? event.id : null,
        type: "agent_event",
        title: safeEventText(event.title, 160),
        summary: safeEventText(event.summary, 1000),
        projectId,
        repository: event.repository,
        responsible: safeEventText(event.responsible, 80),
        origin: "AgentProtocol",
        sourceUrl: typeof event.sourceUrl === "string" ? event.sourceUrl : null,
        sourceCommentId: Number.isSafeInteger(event.sourceCommentId) ? event.sourceCommentId : null,
        sourceCommentCreatedAt: typeof event.sourceCommentCreatedAt === "string" ? event.sourceCommentCreatedAt : null,
        eventId: typeof event.eventId === "string" ? event.eventId : "",
        eventType: typeof event.eventType === "string" ? event.eventType : "",
        agentId: typeof event.agentId === "string" ? event.agentId.slice(0, 80) : "",
        taskId: typeof event.taskId === "string" ? event.taskId.slice(0, 120) : "",
        nextAction: safeEventText(event.nextAction, 300),
        deliverables: Array.isArray(event.deliverables) ? event.deliverables.slice(0, 20).map((value: unknown) => safeEventText(String(value), 200)) : [],
        kanbanSync: event.kanbanSync && typeof event.kanbanSync === "object" ? {
          status: String(event.kanbanSync.status || "").slice(0, 40),
          reason: typeof event.kanbanSync.reason === "string" ? event.kanbanSync.reason.slice(0, 80) : null,
          boardId: typeof event.kanbanSync.boardId === "string" ? event.kanbanSync.boardId.slice(0, 200) : null,
          itemId: typeof event.kanbanSync.itemId === "string" ? event.kanbanSync.itemId.slice(0, 200) : null,
          columnId: typeof event.kanbanSync.columnId === "string" ? event.kanbanSync.columnId.slice(0, 200) : null,
          operationId: typeof event.kanbanSync.operationId === "string" ? event.kanbanSync.operationId.slice(0, 100) : null
        } : null,
        createdAt: typeof event.createdAt === "string" ? event.createdAt : null
      })) : [];
    if (signal.aborted || activeTarget?.projectId !== projectId) return;
    window.parent.postMessage({
      type: "central-kanban-agent-events",
      contractVersion: "1.0",
      toolId: "central-kanban",
      projectId,
      repositories,
      events
    }, window.location.origin);
  } catch {
    // O histórico do Portal permanece disponível mesmo se a leitura do app falhar.
  }
}

let readOnly = false;
let catalogEnabled = false;
let catalogUnavailable = false;
function catalogMarkup(): string {
  if (!catalogEnabled || embedded) return "";
  return '<button type="button" id="refresh-projects">Atualizar projetos</button>' +
    (catalogUnavailable ? '<p role="status">A lista do GitHub está incompleta. Só os projetos confirmados aparecem.</p>' : '');
}
function bindCatalogRefresh(): void {
  root.querySelector<HTMLButtonElement>("#refresh-projects")?.addEventListener("click", () => void loadTargets(true));
}

function mountTarget(target: Target): void {
  if (activeTarget === target) return;
  disposeContext();
  activeTarget = target;
  contextLifetime = new AbortController();
  root.innerHTML = '<main class="app-shell"><header class="app-header"><div><p class="eyebrow">FÁBRICA DE IDEIAS</p><h1>Central Kanban</h1><p class="app-subtitle">' +
    escapeHtml(target.repository) + '</p></div>' + (embedded ? '' : '<label class="project-picker"><span>Projeto</span><select id="project-picker">' +
    targets.map(item => '<option value="' + escapeHtml(item.projectId) + '"' +
      (item.projectId === target.projectId ? ' selected' : '') + '>' +
      escapeHtml(item.name || item.projectId) + ' · ' + escapeHtml(item.repository) + '</option>').join('') +
    '</select></label>') + catalogMarkup() + '</header><section id="kanban-root"></section></main>';
  bindCatalogRefresh();
  const picker = root.querySelector<HTMLSelectElement>("#project-picker");
  picker?.addEventListener("change", () => {
    const selected = targets.find(item => item.projectId === picker.value);
    if (selected) {
      const url = new URL(window.location.href);
      url.searchParams.set("projectId", selected.projectId);
      url.searchParams.set("repository", selected.repository);
      window.history.replaceState({}, "", url);
      mountTarget(selected);
    }
  });
  const boardRoot = root.querySelector<HTMLElement>("#kanban-root");
  if (boardRoot) disposeBoard = mountProjectKanban(boardRoot, target.projectId, readOnly);
  void publishEventSnapshot(target.projectId, contextLifetime.signal);
}

function applyContext(projectId: string, repository: string): boolean {
  const target = targets.find(item => item.projectId === projectId && item.repository === repository);
  if (!target) {
    showMessage("Projeto não autorizado", "O contexto recebido não corresponde a um projeto cadastrado na allowlist da Central Kanban.", true);
    return false;
  }
  mountTarget(target);
  return true;
}

async function loadTargets(refresh = false): Promise<void> {
  const before=activeTarget;
  showMessage("Carregando Central Kanban", "Consultando os projetos autorizados.");
  try {
    const url = new URL("api/v1/projects", document.baseURI);
    if (refresh) url.searchParams.set("refresh","1");
    const response = await fetch(url, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok || !Array.isArray(payload?.targets)) throw new Error("PROJECTS_UNAVAILABLE");
    readOnly = payload.readOnly === true;
    catalogEnabled = payload.catalogEnabled === true;
    catalogUnavailable = payload.catalogUnavailable === true;
    targets = payload.targets.filter((item: unknown): item is Target =>
      Boolean(item && typeof item === "object" &&
        typeof (item as Target).projectId === "string" &&
        typeof (item as Target).repository === "string"));
    if (!targets.length) {
      showMessage("Nenhum projeto configurado", "Configure pelo Supervisor a lista de projetos autorizados da Central Kanban.", true);
      return;
    }
    if (contextPending) {
      applyContext(contextPending.projectId, contextPending.repository);
      return;
    }
    if (embedded) {
      showMessage("Aguardando projeto do Portal", "Use o seletor do Portal para abrir um projeto.");
      return;
    }
    if (before && applyContext(before.projectId, before.repository)) return;
    const query = new URLSearchParams(window.location.search);
    const projectId = query.get("projectId") || query.get("project") || "";
    const repository = query.get("repository") || "";
    if (projectId && repository) {
      applyContext(projectId, repository);
      return;
    }
    if (targets.length === 1) {
      mountTarget(targets[0]);
      return;
    }
    showMessage("Selecione um projeto", "Escolha o projeto que deseja abrir.");
    root.innerHTML = '<main class="app-shell"><header class="app-header"><div><p class="eyebrow">FÁBRICA DE IDEIAS</p><h1>Central Kanban</h1><p class="app-subtitle">Selecione um projeto autorizado para continuar.</p></div></header><section class="app-message"><label class="project-picker project-picker-large"><span>Projeto</span><select id="initial-project"><option value="">Selecione…</option>' +
      targets.map(item => '<option value="' + escapeHtml(item.projectId) + '">' + escapeHtml(item.name || item.projectId) + ' · ' + escapeHtml(item.repository) + '</option>').join('') +
      '</select></label>' + catalogMarkup() + '</section></main>';
    bindCatalogRefresh();
    root.querySelector<HTMLSelectElement>("#initial-project")?.addEventListener("change", event => {
      const project = (event.currentTarget as HTMLSelectElement).value;
      const target = targets.find(item => item.projectId === project);
      if (target) mountTarget(target);
    });
  } catch {
    showMessage("Não foi possível carregar os projetos", "Confira a configuração da Central Kanban e tente novamente.", true);
  }
}

window.addEventListener("message", event => {
  if (!embedded || event.source !== window.parent || event.origin !== window.location.origin) return;
  const data = event.data as Partial<ContextMessage> | null;
  if (!data || data.type !== "portal-tool-context" || data.contractVersion !== "1.0" ||
      data.toolId !== "central-kanban" || typeof data.projectId !== "string" ||
      typeof data.repository !== "string") return;
  const context = data as ContextMessage;
  contextPending = context;
  if (targets.length) applyContext(context.projectId, context.repository);
});

if (embedded) {
  window.parent.postMessage({
    type: "portal-tool-ready",
    contractVersion: "1.0",
    toolId: "central-kanban"
  }, window.location.origin);
}
void loadTargets();
