export type KanbanColumn = { id: string; name: string; color: string };
export type KanbanItem = { id: string; kind: "issue" | "pull_request" | "draft"; number: number | null; title: string; url: string | null; state: string | null; columnId: string | null; updatedAt: string | null };
export type KanbanBoardSummary = { id: string; number: number; title: string; url: string; repositories: string[] };
export type KanbanBoard = { projectId: string; board: { id: string; number: number; title: string; url: string }; columns: KanbanColumn[]; items: KanbanItem[] };
export type ProjectKanbanResponse = { projectId: string; boards: KanbanBoardSummary[]; board: KanbanBoard | null; association?: "indeterminate"; setup?: KanbanSetupResponse };
export type KanbanSetupResponse = { action: "already_linked" | "needs_link" | "not_found" | "multiple" | "indeterminate"; projectId: string; boardId: string | null; boardNumber?: number | null; boardTitle?: string | null; boardUrl?: string; repositoryFullName?: string | null; repositoryProjectsUrl?: string | null; provisionAvailable?: boolean; warning?: string };
export type KanbanCardDetail = { id: string; kind: "issue" | "pull_request" | "draft"; number: number | null; title: string; url: string | null; state: string | null; column: string; labels: string[]; assignees: string[]; body: string; bodyError: string };
export type KanbanAssociation = "confirmed" | "absent" | "indeterminate";
export type KanbanDiagnosticResponse = { projectId: string; checkedAt: string; viewerLogin: string | null; repository: { fullName: string; accessible: boolean; isPrivate: boolean | null; nodeIdMatches: boolean | null }; projects: { readable: boolean; count: number; complete: boolean }; association: KanbanAssociation; matchingBoards: { id: string; association: KanbanAssociation; repositoriesComplete: boolean; number: number | null; title: string; url: string; repositories: string[]; linked: boolean }[]; errors: { stage: string; boardId?: string; boardNumber?: number; code: string | null; message: string; path: string | null; requestId: string | null }[]; conclusion: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" };
  if (init?.body) headers["Content-Type"] = "application/json";
  const response = await fetch(new URL(path, document.baseURI), { ...init, headers, cache: "no-store" });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data?.error?.message || "HTTP " + response.status), { code: data?.error?.code || "KANBAN_REQUEST_FAILED", status: response.status });
  return data as T;
}

export function getProjectKanban(projectId: string, boardId?: string | null, refresh = false, signal?: AbortSignal): Promise<ProjectKanbanResponse> {
  const query = new URLSearchParams({ project: projectId });
  if (boardId) query.set("board", boardId);
  if (refresh) query.set("refresh", "1");
  return request("api/v1/kanban?" + query.toString(), {signal});
}

export function ensureProjectKanban(projectId: string, refresh = false, signal?: AbortSignal): Promise<KanbanSetupResponse> {
  return request("api/v1/kanban/ensure", { method: "POST", body: JSON.stringify({ projectId, refresh }), signal });
}
export function provisionProjectKanban(projectId: string, signal?: AbortSignal): Promise<{ verified: boolean }> {
  return request("api/v1/kanban/provision", { method: "POST", body: JSON.stringify({ projectId }), signal });
}
export async function loadProjectKanban(projectId: string, boardId: string | null, refresh: boolean, readOnly: boolean, signal?: AbortSignal) {
  if (readOnly) {
    const result = await getProjectKanban(projectId, boardId, refresh, signal);
    return { setup: result.setup ?? null, result };
  }
  const setup = await ensureProjectKanban(projectId, refresh, signal);
  signal?.throwIfAborted();
  const result = await getProjectKanban(projectId, setup.action === "indeterminate" ? null : boardId, false, signal);
  return { setup, result };
}

export function diagnoseProjectKanban(projectId: string, signal?: AbortSignal): Promise<KanbanDiagnosticResponse> {
  return request("api/v1/kanban/diagnostic", { method: "POST", body: JSON.stringify({ projectId }), signal });
}

export function getProjectKanbanCard(projectId: string, boardId: string, itemId: string, signal?: AbortSignal): Promise<KanbanCardDetail> {
  const query = new URLSearchParams({ project: projectId, board: boardId, item: itemId });
  return request("api/v1/kanban/card?" + query.toString(), {signal});
}

export function moveProjectKanbanCard(input: { projectId: string; boardId: string; itemId: string; toColumnId: string; expectedColumnId: string | null }): Promise<{ verified: boolean }> {
  return request("api/v1/kanban/move", { method: "POST", body: JSON.stringify(input) });
}

export function reorderProjectKanbanCard(input: { projectId: string; boardId: string; itemId: string; afterItemId: string | null; expectedColumnId: string | null }): Promise<{ verified: boolean }> {
  return request("api/v1/kanban/reorder", { method: "POST", body: JSON.stringify(input) });
}

export type KanbanColumnDraft = { id: string | null; name: string; color: string };

export function updateProjectKanbanColumns(input: { projectId: string; boardId: string; columns: KanbanColumnDraft[] }): Promise<{ verified: boolean; columns: KanbanColumn[] }> {
  return request("api/v1/kanban/columns", { method: "POST", body: JSON.stringify(input) });
}

export function createProjectKanbanCard(input: { projectId: string; boardId: string; title: string; body: string; toColumnId: string }): Promise<{ itemId: string; verified: boolean; warning: string }> {
  return request("api/v1/kanban/cards", { method: "POST", body: JSON.stringify(input) });
}
