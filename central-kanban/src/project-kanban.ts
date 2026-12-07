import "./project-kanban.css";
import { lastItemIdInColumn, previousItemIdForDrop } from "./kanban-order";
import { createProjectKanbanCard, provisionProjectKanban, diagnoseProjectKanban, loadProjectKanban, getProjectKanbanCard, moveProjectKanbanCard, reorderProjectKanbanCard, updateProjectKanbanColumns, type KanbanBoard, type KanbanBoardSummary, type KanbanCardDetail, type KanbanDiagnosticResponse, type KanbanItem, type KanbanSetupResponse } from "./kanban-api";

type Dialog = "details" | "move" | "create" | "columns" | null;
type State = { lifecycle: AbortController; loadRequest: AbortController | null; detailRequest: AbortController | null; projectId: string; readOnly: boolean; root: HTMLElement | null; loaded: boolean; loading: boolean; busy: boolean; pendingItemId: string | null; error: string; message: string; setup: KanbanSetupResponse | null; boards: KanbanBoardSummary[]; board: KanbanBoard | null; selectedBoardId: string | null; search: string; dialog: Dialog; itemId: string | null; detail: KanbanCardDetail | null; detailLoading: boolean; columnsDraft: { id: string | null; name: string; color: string }[]; diagnosticLoading: boolean; diagnostic: KanbanDiagnosticResponse | null; diagnosticError: string };
const esc = (value: unknown) => String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] || c));
const kindLabel = (kind: KanbanItem["kind"]) => kind === "pull_request" ? "Pull request" : kind === "draft" ? "Rascunho" : "Issue";
const numberLabel = (item: KanbanItem) => item.number ? (item.kind === "pull_request" ? "PR #" : "#") + item.number : "Rascunho";
const stateLabel = (state: string | null) => !state ? "Sem estado" : state.toLowerCase() === "open" ? "Aberta" : state.toLowerCase() === "closed" ? "Fechada" : state;
function createState(projectId: string, readOnly: boolean): State { return { lifecycle: new AbortController(), loadRequest: null, detailRequest: null, projectId, readOnly, root: null, loaded: false, loading: false, busy: false, pendingItemId: null, error: "", message: "", setup: null, boards: [], board: null, selectedBoardId: null, search: "", dialog: null, itemId: null, detail: null, detailLoading: false, columnsDraft: [], diagnosticLoading: false, diagnostic: null, diagnosticError: "" }; }
function filteredItems(state: State): KanbanItem[] {
  const query = state.search.trim().toLocaleLowerCase("pt-BR");
  return (state.board?.items || []).filter(item => !query || (item.title + " " + (item.number || "") + " " + kindLabel(item.kind)).toLocaleLowerCase("pt-BR").includes(query));
}
function lanes(state: State): string {
  if (!state.board) return "";
  const groups = state.board.columns.map(column => ({ id: column.id, name: column.name, color: column.color.toLowerCase() }));
  if (state.board.items.some(item => !item.columnId)) groups.push({ id: "", name: "Sem status", color: "gray" });
  return groups.map(group => {
    const cards = filteredItems(state).filter(item => (item.columnId || "") === group.id);
    return '<section class="pk-lane" ' + (group.id ? 'data-drop-column="' + esc(group.id) + '"' : '') + ' style="--pk-lane-color:var(--pk-' + esc(group.color) + ',#98a2b3)"><header class="pk-lane-head"><h4>' + esc(group.name) + '</h4><span class="pk-count">' + cards.length + '</span></header><div class="pk-lane-stack">' +
      (cards.length ? cards.map(item => '<article class="pk-card ' + (state.pendingItemId === item.id ? "is-pending" : "") + '" draggable="' + (!state.busy && !state.readOnly) + '" data-kanban-item="' + esc(item.id) + '" data-column-id="' + esc(item.columnId || '') + '" aria-busy="' + (state.pendingItemId === item.id) + '"><div class="pk-card-meta"><span>' + esc(numberLabel(item)) + '</span><span class="pk-kind">' + esc(kindLabel(item.kind)) + '</span>' + (state.pendingItemId === item.id ? '<span class="pk-pending-label">Aguardando confirmação</span>' : '') + '</div><h5>' + esc(item.title) + '</h5><div class="pk-card-foot"><span class="pk-state ' + (item.state?.toLowerCase() === "closed" ? "is-closed" : "") + '">' + esc(stateLabel(item.state)) + '</span>' + (state.readOnly ? '' : '<div class="pk-card-actions"><button type="button" data-action="details" data-item="' + esc(item.id) + '" ' + (state.busy ? "disabled" : "") + '>Detalhes</button><button type="button" data-action="move" data-item="' + esc(item.id) + '" ' + (state.busy ? "disabled" : "") + '>Mover</button></div>') + '</div></article>').join("") : '<p class="pk-empty">' + (state.search ? "Nenhum card corresponde à busca." : "Nenhum card nesta coluna.") + '</p>') +
      '</div></section>';
  }).join("");
}
function dialogMarkup(state: State): string {
  const item = state.board?.items.find(entry => entry.id === state.itemId);
  if (state.dialog === "details") {
    const detail = state.detail;
    const meta = detail ? [detail.number ? numberLabel({ ...detail, columnId: null, updatedAt: null } as KanbanItem) : "Rascunho", kindLabel(detail.kind), "Coluna: " + detail.column, detail.state ? "Estado: " + stateLabel(detail.state) : ""].filter(Boolean) : [];
    return '<dialog class="pk-dialog pk-dialog-wide" data-dialog aria-labelledby="pk-detail-title"><div class="pk-dialog-head"><div><p class="pk-eyebrow">DETALHES DO CARD</p><h3 id="pk-detail-title">' + esc(detail?.title || "Carregando card…") + '</h3></div><button type="button" class="pk-close" data-action="close" aria-label="Fechar">×</button></div>' +
      (state.detailLoading ? '<p class="pk-help">Consultando conteúdo no GitHub…</p>' : detail ? '<div class="pk-meta">' + meta.map(value => '<span>' + esc(value) + '</span>').join("") + detail.labels.map(label => '<span>Etiqueta: ' + esc(label) + '</span>').join("") + detail.assignees.map(user => '<span>Responsável: ' + esc(user) + '</span>').join("") + '</div><div class="pk-detail-body">' + (detail.bodyError ? '<p class="pk-warning">' + esc(detail.bodyError) + '</p>' : '') + '<pre>' + esc(detail.body || (detail.bodyError ? "" : "(sem descrição)")) + '</pre></div><div class="pk-dialog-actions">' + (detail.url ? '<a class="pk-primary" href="' + esc(detail.url) + '" target="_blank" rel="noopener noreferrer">Abrir no GitHub ↗</a>' : '') + '<button type="button" data-action="close">Fechar</button></div>' : '<p class="pk-help">Não foi possível carregar o conteúdo.</p>') + '</dialog>';
  }
  if (state.dialog === "move") {
    const targetColumns = (state.board?.columns || []).filter(column => column.id !== item?.columnId);
    return '<dialog class="pk-dialog" data-dialog aria-labelledby="pk-move-title"><form data-form="move"><div class="pk-dialog-head"><div><p class="pk-eyebrow">ATUALIZAR STATUS</p><h3 id="pk-move-title">Mover card</h3></div><button type="button" class="pk-close" data-action="close" aria-label="Fechar">×</button></div><p class="pk-help">' + esc(item?.title || "Escolha a coluna de destino.") + '</p>' +
      (targetColumns.length ? '<label>Coluna de destino<select name="column" required>' + targetColumns.map(column => '<option value="' + esc(column.id) + '">' + esc(column.name) + '</option>').join("") + '</select></label>' : '<p class="pk-help">Não há outra coluna disponível para este card.</p>') +
      '<div class="pk-dialog-actions"><button type="button" data-action="close">Cancelar</button><button class="pk-primary" type="submit" ' + (state.busy || !targetColumns.length ? "disabled" : "") + '>Gravar no GitHub</button></div></form></dialog>';
  }
  if (state.dialog === "columns") {
    const colors = [{ id: "GRAY", label: "Cinza" }, { id: "BLUE", label: "Azul" }, { id: "GREEN", label: "Verde" }, { id: "YELLOW", label: "Amarelo" }, { id: "ORANGE", label: "Laranja" }, { id: "RED", label: "Vermelho" }, { id: "PINK", label: "Rosa" }, { id: "PURPLE", label: "Roxo" }];
    return '<dialog class="pk-dialog pk-dialog-wide" data-dialog aria-labelledby="pk-columns-title"><form data-form="columns"><div class="pk-dialog-head"><div><p class="pk-eyebrow">ESTRUTURA DO PROJECT V2</p><h3 id="pk-columns-title">Colunas do quadro</h3></div><button type="button" class="pk-close" data-action="close" aria-label="Fechar">×</button></div><p class="pk-help">A exclusão de uma coluna só é permitida quando ela não contém cards. A alteração será gravada no GitHub Projects.</p><div class="pk-columns-list">' + state.columnsDraft.map((column, index) => '<div class="pk-column-editor"><label>Nome<input data-column-name="' + index + '" maxlength="40" value="' + esc(column.name) + '" required></label><label>Cor<select data-column-color="' + index + '">' + colors.map(color => '<option value="' + color.id + '" ' + (column.color === color.id ? "selected" : "") + '>' + color.label + '</option>').join("") + '</select></label><button type="button" data-action="remove-column" data-index="' + index + '" aria-label="Remover coluna ' + esc(column.name) + '">Remover</button></div>').join("") + '</div><button type="button" class="pk-add-column" data-action="add-column">+ Adicionar coluna</button><div class="pk-dialog-actions"><button type="button" data-action="close">Cancelar</button><button class="pk-primary" type="submit" ' + (state.busy ? "disabled" : "") + '>Salvar colunas no GitHub</button></div></form></dialog>';
  }
  if (state.dialog === "create") return '<dialog class="pk-dialog" data-dialog aria-labelledby="pk-create-title"><form data-form="create"><div class="pk-dialog-head"><div><p class="pk-eyebrow">GITHUB PROJECTS V2</p><h3 id="pk-create-title">Novo card</h3></div><button type="button" class="pk-close" data-action="close" aria-label="Fechar">×</button></div><label>Coluna<select name="column" required>' + (state.board?.columns || []).map(column => '<option value="' + esc(column.id) + '">' + esc(column.name) + '</option>').join("") + '</select></label><label>Título<input name="title" maxlength="200" required></label><label>Descrição (opcional)<textarea name="body" maxlength="20000" rows="5"></textarea></label><p class="pk-help">Será criado um rascunho no Project V2, não uma Issue no repositório.</p><div class="pk-dialog-actions"><button type="button" data-action="close">Cancelar</button><button class="pk-primary" type="submit" ' + (state.busy ? "disabled" : "") + '>Criar card</button></div></form></dialog>';
  return "";
}
function diagnosticMarkup(state: State): string {
  if (state.diagnosticLoading) return '<section class="pk-diagnostic" role="status"><strong>Diagnóstico em andamento</strong><p>Consulta somente leitura ao GitHub; nenhum quadro será alterado.</p></section>';
  if (state.diagnosticError) return '<section class="pk-diagnostic pk-error" role="alert"><strong>Falha no diagnóstico</strong><p>' + esc(state.diagnosticError) + '</p></section>';
  const d = state.diagnostic;
  if (!d) return "";
  const associationLabels = { confirmed: "confirmada", absent: "ausência confirmada", indeterminate: "indeterminada" };
  const checks = [
    ["Identidade Projects", d.viewerLogin || "Não confirmada"],
    ["Repositório (token de leitura)", d.repository.fullName + ": " + (d.repository.accessible ? "visível" + (d.repository.isPrivate ? " (privado)" : "") : "não retornado") + (d.repository.nodeIdMatches === true ? "; ID confere" : d.repository.nodeIdMatches === false ? "; ID diverge" : "")],
    ["Projects V2", d.projects.readable ? d.projects.count + " quadro(s)" + (d.projects.complete ? "" : " (paginação incompleta)") : "não acessível"],
    ["Associação", associationLabels[d.association]]
  ];
  const rows = checks.map(([label,value]) => '<li><strong>' + esc(label) + ':</strong> ' + esc(value) + '</li>').join("");
  const boards = d.matchingBoards.length ? '<p>Quadros: ' + d.matchingBoards.map(board => esc(board.title) + (board.number ? ' (#' + board.number + ')' : '') + ' — ' + esc(associationLabels[board.association])).join("; ") + '</p>' : '<p>Nenhum quadro homônimo ou associado retornado.</p>';
  const errors = d.errors.length ? '<details><summary>Erros de consulta à API (' + d.errors.length + ')</summary><ul>' + d.errors.map(error => '<li><strong>' + esc(error.stage) + (error.boardNumber ? ' · quadro #' + error.boardNumber : '') + (error.code ? ' · ' + esc(error.code) : '') + ':</strong> ' + esc(error.message) + (error.path ? ' · ' + esc(error.path) : '') + '</li>').join("") + '</ul></details>' : "";
  return '<section class="pk-diagnostic" role="status"><strong>Diagnóstico somente leitura · ' + esc(new Date(d.checkedAt).toLocaleString("pt-BR")) + '</strong><ul>' + rows + '</ul><p>' + esc(d.conclusion) + '</p>' + boards + errors + '</section>';
}
function render(root: HTMLElement, state: State): void {
  if (state.lifecycle.signal.aborted) return;
  const selector = state.boards.length > 1 ? '<label class="pk-board-select"><span>Quadro</span><select data-board><option value="">Selecione</option>' + state.boards.map(board => '<option value="' + esc(board.id) + '" ' + (state.selectedBoardId === board.id ? "selected" : "") + '>' + esc(board.title) + ' · #' + board.number + '</option>').join("") + '</select></label>' : "";
  const toolbar = '<div class="pk-toolbar"><label class="pk-search"><span class="pk-sr-only">Pesquisar cards</span><input type="search" data-search placeholder="Pesquisar Issue ou card" value="' + esc(state.search) + '"></label>' + selector + (state.readOnly ? '<span>Somente leitura</span>' : '<button type="button" data-action="columns" ' + (!state.board || state.busy ? "disabled" : "") + '>Colunas</button>') + '<button type="button" data-action="refresh" ' + (state.loading || state.busy ? "disabled" : "") + '>Atualizar</button>' + (state.readOnly ? '' : '<button type="button" class="pk-primary" data-action="create" ' + (!state.board || state.busy ? "disabled" : "") + '>+ Novo card</button>') + '</div>';
  let content = "";
  const diagnosticButton = state.readOnly ? "" : '<button type="button" data-action="diagnostic"' + (state.diagnosticLoading ? " disabled" : "") + '>Diagnosticar acesso ao GitHub</button>';
  const setupNeedsLink = Boolean(state.setup && (state.setup.action === "needs_link") && state.setup.repositoryProjectsUrl);
  const linkPanel = setupNeedsLink ? '<div class="pk-panel pk-link-panel"><strong>' + "Quadro encontrado. Falta vinculá-lo ao repositório." + '</strong><p>O quadro <strong>' + esc(state.setup?.boardTitle || "deste projeto") + '</strong> está pronto. No GitHub, abra Projects, clique em <strong>Link a project</strong> e selecione esse quadro. O endereço abaixo já aponta para o repositório correto: ' + esc(state.setup?.repositoryFullName || "") + '.</p>' + (state.setup?.warning ? '<p>' + esc(state.setup.warning) + '</p>' : '') + '<a class="pk-primary" href="' + esc(state.setup?.repositoryProjectsUrl || "") + '" target="_blank" rel="noopener noreferrer">Abrir Projects do repositório ↗</a>' + diagnosticButton + '<button type="button" data-action="refresh" ' + (state.loading || state.busy || state.diagnosticLoading ? "disabled" : "") + '>Já vinculei — verificar</button>' + diagnosticMarkup(state) + '</div>' : "";
  if (state.loading && !state.board) content = '<div class="pk-panel" role="status">Localizando o quadro existente deste projeto…</div>';
  else if (state.error && !state.board) content = '<div class="pk-panel pk-error" role="alert"><strong>Não foi possível carregar o Kanban.</strong><p>' + esc(state.error) + '</p><button type="button" data-action="refresh">Tentar novamente</button></div>';
  else if (state.setup?.action === "indeterminate" && !state.board && !state.boards.length) content = '<div class="pk-panel" role="status"><strong>Associação indeterminada</strong><p>' + esc(state.setup.warning || "") + '</p>' + diagnosticButton + diagnosticMarkup(state) + '</div>';
  else if (setupNeedsLink && !state.board) content = linkPanel;
  else if (!state.boards.length && !state.board) content = '<div class="pk-panel"><strong>Nenhum quadro existente foi localizado.</strong><p>' + (state.setup?.provisionAvailable && !state.readOnly ? 'A Central pode criar e vincular um quadro privado a este repositório.' : 'Se precisar, abra o repositório no GitHub para criar ou vincular um quadro.') + '</p>' + (state.setup?.provisionAvailable && !state.readOnly ? '<button type="button" class="pk-primary" data-action="provision" ' + (state.busy ? 'disabled' : '') + '>Criar e vincular quadro</button>' : '') + (state.setup?.warning && !state.setup.provisionAvailable ? '<p>' + esc(state.setup.warning) + '</p>' : "") + (state.setup?.repositoryProjectsUrl ? '<a class="pk-primary" href="' + esc(state.setup.repositoryProjectsUrl) + '" target="_blank" rel="noopener noreferrer">Abrir Projects do repositório ↗</a>' : "") + diagnosticButton + '<button type="button" data-action="refresh">Atualizar</button>'+ diagnosticMarkup(state) + '</div>';
  else if (!state.board) content = '<div class="pk-panel"><strong>Selecione o quadro deste projeto.</strong><p>Mais de um Project V2 está vinculado aos repositórios cadastrados.</p>' + (state.boards.length > 1 ? '<select data-board><option value="">Selecione um quadro</option>' + state.boards.map(board => '<option value="' + esc(board.id) + '">' + esc(board.title) + ' · #' + board.number + '</option>').join("") + '</select>' : '') + '</div>';
  else content = linkPanel + '<div class="pk-board-toolbar"><div class="pk-board-heading"><div><h4>' + esc(state.board.board.title) + '</h4><p>GitHub Projects V2 · ' + state.board.items.length + ' cards · ' + state.board.columns.length + ' colunas</p></div></div>' + toolbar + '</div><div class="pk-board-link"><a href="' + esc(state.board.board.url) + '" target="_blank" rel="noopener noreferrer">Abrir quadro no GitHub ↗</a></div><div class="pk-board-scroll"><div class="pk-board">' + lanes(state) + '</div></div>';
  const feedback = state.error ? '<p class="pk-feedback is-error" role="alert">' + esc(state.error) + '</p>' : state.message ? '<p class="pk-feedback is-success" role="status">' + esc(state.message) + '</p>' : '<p class="pk-feedback" aria-live="polite">' + (state.loading ? "Sincronizando…" : state.board ? "Sincronizado com GitHub Projects V2." : "") + '</p>';
  root.innerHTML = '<section class="project-kanban" aria-label="Kanban do projeto">' + feedback + content + dialogMarkup(state) + '</section>';
  if (state.dialog) root.querySelector<HTMLDialogElement>("[data-dialog]")?.showModal();
}
async function load(root: HTMLElement, state: State, refresh = false): Promise<void> {
  if (state.lifecycle.signal.aborted) return;
  state.loadRequest?.abort();
  const request = new AbortController();
  state.loadRequest = request;
  if (state.readOnly) state.board = null;
  state.loading = true; state.error = ""; if (refresh) { state.diagnostic = null; state.diagnosticError = ""; } render(state.root || root, state);
  try {
    const { setup, result } = await loadProjectKanban(state.projectId, state.selectedBoardId, refresh, state.readOnly, request.signal);
    if (request.signal.aborted || state.lifecycle.signal.aborted) return;
    state.setup = setup;
    state.message = "";
    if (result.association === "indeterminate" && !result.boards.length) {
      state.setup = { projectId: state.projectId, boardId: null, ...setup, action: "indeterminate", warning: "A leitura das associações do GitHub ficou incompleta." };
    }
    state.boards = result.boards; state.board = result.board;
    if (result.board) state.selectedBoardId = result.board.board.id;
    else if (!state.boards.some(board => board.id === state.selectedBoardId)) state.selectedBoardId = null;
    state.loaded = true;
  } catch (error) {
    if (!request.signal.aborted && !state.lifecycle.signal.aborted) {
      state.error = error instanceof Error ? error.message : "Falha ao consultar GitHub Projects."; state.loaded = true;
    }
  } finally {
    if (state.loadRequest === request) {
      state.loadRequest = null; state.loading = false; render(state.root || root, state);
    }
  }
}
async function diagnose(root: HTMLElement, state: State): Promise<void> {
  if (state.diagnosticLoading || state.loading) return;
  state.diagnosticLoading = true; state.diagnostic = null; state.diagnosticError = ""; render(state.root || root, state);
  try { state.diagnostic = await diagnoseProjectKanban(state.projectId, state.lifecycle.signal); }
  catch (error) { state.diagnosticError = error instanceof Error ? error.message : "Falha ao consultar o GitHub."; }
  finally { state.diagnosticLoading = false; render(state.root || root, state); }
}
function close(root: HTMLElement, state: State): void { state.detailRequest?.abort(); state.detailRequest = null; state.dialog = null; state.itemId = null; state.detail = null; state.detailLoading = false; render(root, state); }
async function details(root: HTMLElement, state: State, itemId: string): Promise<void> {
  if (!state.board) return;
  state.detailRequest?.abort();
  const request = new AbortController();
  state.detailRequest = request;
  state.itemId = itemId; state.detail = null; state.detailLoading = true; state.dialog = "details"; render(root, state);
  try {
    const detail = await getProjectKanbanCard(state.projectId, state.board.board.id, itemId, request.signal);
    if (!request.signal.aborted) state.detail = detail;
  } catch (error) {
    if (!request.signal.aborted) state.error = error instanceof Error ? error.message : "Não foi possível abrir o card.";
  } finally {
    if (state.detailRequest === request) {
      state.detailRequest = null; state.detailLoading = false; render(state.root || root, state);
    }
  }
}
async function move(root: HTMLElement, state: State, toColumnId: string, afterItemId: string | null = null, persistOrder = false): Promise<void> {
  if (!state.board || !state.itemId || state.busy || !toColumnId) return;
  const board = state.board, item = board.items.find(entry => entry.id === state.itemId); if (!item || item.columnId === toColumnId) return;
  const snapshot = board.items.map(entry => ({ ...entry }));
  const moved = { ...item, columnId: toColumnId };
  const remaining = board.items.filter(entry => entry.id !== item.id);
  const anchorIndex = afterItemId ? remaining.findIndex(entry => entry.id === afterItemId && entry.columnId === toColumnId) : -1;
  if (afterItemId && anchorIndex < 0) return;
  if (anchorIndex >= 0) remaining.splice(anchorIndex + 1, 0, moved);
  else {
    const firstInColumn = remaining.findIndex(entry => entry.columnId === toColumnId);
    remaining.splice(firstInColumn < 0 ? remaining.length : firstInColumn, 0, moved);
  }
  board.items = remaining;
  state.dialog = null; state.busy = true; state.pendingItemId = item.id; state.error = "";
  state.message = "Aguardando confirmação do GitHub…"; render(state.root || root, state);
  try {
    const result = await moveProjectKanbanCard({ projectId: state.projectId, boardId: board.board.id, itemId: item.id, toColumnId, expectedColumnId: item.columnId });
    if (!result.verified) throw new Error("O GitHub não confirmou a nova coluna.");
    if (persistOrder) {
      const ordered = await reorderProjectKanbanCard({ projectId: state.projectId, boardId: board.board.id, itemId: item.id, afterItemId, expectedColumnId: toColumnId });
      if (!ordered.verified) throw new Error("O GitHub não confirmou a posição do card.");
    }
    state.dialog = null; state.message = "Movimentação confirmada no GitHub.";
  } catch (error) {
    board.items = snapshot;
    state.error = error instanceof Error ? error.message : "Não foi possível mover o card.";
    state.message = "Movimentação não confirmada; posição anterior restaurada.";
  } finally {
    state.pendingItemId = null;
    const operationError = state.error, operationMessage = state.message;
    try {
      await load(state.root || root, state, true);
      if (!state.error && operationError) { state.error = operationError; state.message = operationMessage; }
      else if (!state.error && operationMessage) state.message = operationMessage;
    } finally { state.busy = false; render(state.root || root, state); }
  }
}
async function reorder(root: HTMLElement, state: State, itemId: string, afterItemId: string | null): Promise<void> {
  if (!state.board || state.busy) return;
  const board = state.board, item = board.items.find(entry => entry.id === itemId); if (!item) return;
  const snapshot = board.items.map(entry => ({ ...entry }));
  const remaining = board.items.filter(entry => entry.id !== itemId);
  const anchorIndex = afterItemId ? remaining.findIndex(entry => entry.id === afterItemId && entry.columnId === item.columnId) : -1;
  if (afterItemId && anchorIndex < 0) return;
  if (anchorIndex >= 0) remaining.splice(anchorIndex + 1, 0, item);
  else {
    const firstInColumn = remaining.findIndex(entry => entry.columnId === item.columnId);
    remaining.splice(firstInColumn < 0 ? remaining.length : firstInColumn, 0, item);
  }
  board.items = remaining;
  state.busy = true; state.pendingItemId = itemId; state.error = ""; state.message = "Aguardando confirmação da ordem no GitHub…"; render(state.root || root, state);
  try {
    const result = await reorderProjectKanbanCard({ projectId: state.projectId, boardId: board.board.id, itemId, afterItemId, expectedColumnId: item.columnId });
    if (!result.verified) throw new Error("O GitHub não confirmou a nova ordem.");
    state.message = "Ordem confirmada no GitHub.";
  } catch (error) {
    board.items = snapshot;
    state.error = error instanceof Error ? error.message : "Não foi possível reordenar o card.";
    state.message = "Reordenação não confirmada; posição anterior restaurada.";
  } finally {
    state.pendingItemId = null;
    const operationError = state.error, operationMessage = state.message;
    try {
      await load(state.root || root, state, true);
      if (!state.error && operationError) { state.error = operationError; state.message = operationMessage; }
      else if (!state.error && operationMessage) state.message = operationMessage;
    } finally { state.busy = false; render(state.root || root, state); }
  }
}
export function mountProjectKanban(root: HTMLElement, projectId: string, readOnly = false): () => void {
  const state = createState(projectId, readOnly);
  state.root = root;
  if (root.dataset.kanbanBound !== "true") {
    root.dataset.kanbanBound = "true";
    root.addEventListener("click", event => {
      const target = (event.target as HTMLElement).closest<HTMLElement>("[data-action]"); if (!target) return;
      const action = target.dataset.action;
      if (state!.readOnly && action !== "refresh") return;
      if (action === "refresh") { state!.message = ""; void load(root, state!, true); }
      else if (action === "provision" && !state.busy && state.setup?.provisionAvailable) {
        state.busy=true;state.error="";state.message="Criando e vinculando no GitHub…";render(root,state);
        void provisionProjectKanban(state.projectId,state.lifecycle.signal)
          .then(async (result)=>{
            if(!result.verified)throw Error("O GitHub não confirmou o quadro.");
            await load(root,state,true);
            if(!state.lifecycle.signal.aborted&&!state.error)state.message="Quadro criado e vinculado no GitHub.";
          })
          .catch(error=>{if(!state.lifecycle.signal.aborted){state.message="";state.error=error instanceof Error?error.message:"Quadro não confirmado.";}})
          .finally(()=>{state.busy=false;render(root,state);});
      }
      else if (action === "diagnostic") void diagnose(root, state!);
      else if (action === "close") close(root, state!);
      else if (action === "details" && target.dataset.item) void details(root, state!, target.dataset.item);
      else if (action === "move" && target.dataset.item) { state!.itemId = target.dataset.item; state!.dialog = "move"; render(root, state!); }
      else if (action === "create") { state!.dialog = "create"; render(root, state!); }
      else if (action === "columns" && state!.board) { state!.columnsDraft = state!.board.columns.map(column => ({ id: column.id, name: column.name, color: column.color.toUpperCase() })); state!.dialog = "columns"; render(root, state!); }
      else if (action === "add-column" && state!.dialog === "columns") { state!.columnsDraft.push({ id: null, name: "Nova coluna", color: "GRAY" }); render(root, state!); }
      else if (action === "remove-column" && state!.dialog === "columns") { const index = Number(target.dataset.index); if (Number.isInteger(index) && index >= 0) { state!.columnsDraft.splice(index, 1); render(root, state!); } }
    });
    root.addEventListener("change", event => {
      const target = event.target as HTMLSelectElement;
      if (target.matches("[data-board]")) { state!.selectedBoardId = target.value || null; state!.board = null; state!.message = ""; void load(root, state!, false); }
      else if (target.matches("[data-column-color]")) { const index = Number(target.dataset.columnColor); if (state!.columnsDraft[index]) state!.columnsDraft[index].color = target.value; }
    });
    root.addEventListener("input", event => {
      const target = event.target as HTMLInputElement;
      if (target.matches("[data-search]")) { state!.search = target.value; const board = root.querySelector<HTMLElement>(".pk-board"); if (board) board.innerHTML = lanes(state!); }
      else if (target.matches("[data-column-name]")) { const index = Number(target.dataset.columnName); if (state!.columnsDraft[index]) state!.columnsDraft[index].name = target.value; }
    });
    root.addEventListener("dragstart", event => {
      const card = (event.target as HTMLElement).closest<HTMLElement>("[data-kanban-item]");
      if (!card || state!.busy || state!.readOnly) { event.preventDefault(); return; }
      const id = card.dataset.kanbanItem || "";
      if (event instanceof DragEvent && event.dataTransfer) { event.dataTransfer.effectAllowed = "move"; event.dataTransfer.setData("text/plain", id); }
    });
    root.addEventListener("dragover", event => {
      if ((event.target as HTMLElement).closest("[data-drop-column]")) event.preventDefault();
    });
    root.addEventListener("drop", event => {
      if (state.readOnly || !(event instanceof DragEvent) || !event.dataTransfer || state.busy || !state.board) return;
      const target = event.target as HTMLElement;
      const itemId = event.dataTransfer.getData("text/plain");
      const item = state!.board.items.find(entry => entry.id === itemId);
      if (!item) return;
      const targetCard = target.closest<HTMLElement>("[data-kanban-item]");
      if (targetCard) {
        const anchorId = targetCard.dataset.kanbanItem || "";
        const anchor = state!.board.items.find(entry => entry.id === anchorId);
        if (!anchor || anchor.id === item.id || !anchor.columnId) return;
        event.preventDefault();
        const afterItemId = previousItemIdForDrop(state!.board.items, itemId, anchor.id, anchor.columnId);
        if (anchor.columnId !== item.columnId) { state!.itemId = itemId; void move(root, state!, anchor.columnId, afterItemId, true); }
        else void reorder(root, state!, itemId, afterItemId);
        return;
      }
      const lane = target.closest<HTMLElement>("[data-drop-column]");
      if (!lane) return;
      const columnId = lane.dataset.dropColumn || "";
      if (!columnId) return;
      event.preventDefault();
      const afterItemId = lastItemIdInColumn(state!.board.items, itemId, columnId);
      if (item.columnId !== columnId) { state!.itemId = itemId; void move(root, state!, columnId, afterItemId, true); }
      else void reorder(root, state!, itemId, afterItemId);
    });
    root.addEventListener("submit", event => {
      const form = event.target as HTMLFormElement, kind = form.dataset.form; if (!kind) return; event.preventDefault(); if (state.readOnly) return;
      const data = new FormData(form);
      if (kind === "move") void move(root, state!, String(data.get("column") || ""));
      if (kind === "columns" && state!.board && !state!.busy) {
        const columns = state!.columnsDraft.map(column => ({ ...column, name: column.name.trim() }));
        state!.busy = true; state!.message = "Atualizando colunas no GitHub…"; state!.error = ""; render(state!.root || root, state!);
        void updateProjectKanbanColumns({ projectId: state!.projectId, boardId: state!.board!.board.id, columns })
          .then(result => { state!.dialog = null; state!.message = result.verified ? "Colunas atualizadas e confirmadas no GitHub." : "O GitHub recebeu a alteração, mas a releitura não confirmou todas as colunas."; return load(state!.root || root, state!, true); })
          .catch(error => { state!.error = error instanceof Error ? error.message : "Não foi possível atualizar as colunas."; })
          .finally(() => { state!.busy = false; render(state!.root || root, state!); });
      }
      if (kind === "create" && state!.board && !state!.busy) {
        const title = String(data.get("title") || "").trim(), body = String(data.get("body") || ""), column = String(data.get("column") || "");
        if (!title || !column) return;
        state!.busy = true; state!.message = "Criando rascunho no GitHub Projects…"; state!.error = ""; render(state!.root || root, state!);
        void createProjectKanbanCard({ projectId: state!.projectId, boardId: state!.board!.board.id, title, body, toColumnId: column })
          .then(result => { state!.dialog = null; state!.message = result.verified ? "Card criado e colocado na coluna selecionada." : result.warning || "Card criado; confira a coluna no GitHub."; return load(state!.root || root, state!, true); })
          .catch(error => { state!.error = error instanceof Error ? error.message : "Não foi possível criar o card."; })
          .finally(() => { state!.busy = false; render(state!.root || root, state!); });
      }
    });
  }
  render(root, state);
  void load(root, state);
  return () => {
    state.lifecycle.abort();
    state.loadRequest?.abort();
    state.detailRequest?.abort();
    state.root = null;
  };
}
