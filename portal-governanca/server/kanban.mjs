const GRAPHQL = "https://api.github.com/graphql";
const REST = "https://api.github.com";
const OWNER = "mmcromero";
const STATUS = "Status";
const arr = value => Array.isArray(value) ? value : [];
const text = (value, max = 500) => typeof value === "string" ? value.slice(0, max) : "";
const Q_PROJECTS = 'query($after:String){user(login:"' + OWNER + '"){projectsV2(first:50,after:$after){pageInfo{hasNextPage endCursor}nodes{id number title closed url repositories(first:100){pageInfo{hasNextPage endCursor}nodes{id nameWithOwner}}}}}}';
const Q_PROJECT_REPOSITORIES = 'query($id:ID!,$after:String!){node(id:$id){... on ProjectV2{id repositories(first:100,after:$after){pageInfo{hasNextPage endCursor}nodes{id nameWithOwner}}}}}';
const PROJECT_PAGE_LIMIT = 20;
const REPOSITORY_PAGE_LIMIT = 20;

function nextPage(connection, cursors, limit) {
  const { hasNextPage, endCursor } = connection?.pageInfo || {};
  if (hasNextPage === false) return { done: true };
  if (hasNextPage !== true || typeof endCursor !== "string" || !endCursor.trim() || cursors.has(endCursor) || cursors.size + 1 >= limit) return { invalid: true };
  cursors.add(endCursor);
  return { cursor: endCursor };
}

function repositoryMatches(target, linked) {
  if (target.nodeId && linked.nodeId) return target.nodeId === linked.nodeId;
  return Boolean(target.fullName && linked.fullName && target.fullName.trim().toLowerCase() === linked.fullName.trim().toLowerCase());
}

function associationFor(board, target) {
  if (!board.repositoriesComplete) return "indeterminate";
  return board.repositories.some(repo => repositoryMatches(target, repo)) ? "confirmed" : "absent";
}

const Q_DIAG_IDENTITY = 'query{viewer{login} user(login:"' + OWNER + '"){id login}}';
const Q_FIELDS = 'query($id:ID!){node(id:$id){... on ProjectV2{id fields(first:50){nodes{... on ProjectV2SingleSelectField{id name options{id name color}}}}}}}';
const Q_ITEMS = 'query($id:ID!,$after:String,$field:String!){node(id:$id){... on ProjectV2{items(first:100,after:$after){pageInfo{hasNextPage endCursor}nodes{id updatedAt content{__typename ... on Issue{number title url state} ... on PullRequest{number title url state} ... on DraftIssue{title body}} fieldValueByName(name:$field){... on ProjectV2ItemFieldSingleSelectValue{optionId name}}}}}}}';
const M_MOVE = 'mutation($project:ID!,$item:ID!,$field:ID!,$option:String!){updateProjectV2ItemFieldValue(input:{projectId:$project,itemId:$item,fieldId:$field,value:{singleSelectOptionId:$option}}){projectV2Item{id}}}';
const M_REORDER = 'mutation($project:ID!,$item:ID!,$after:ID){updateProjectV2ItemPosition(input:{projectId:$project,itemId:$item,afterId:$after}){items(first:1){totalCount}}}';
const M_COLUMNS = 'mutation($field:ID!,$options:[ProjectV2SingleSelectFieldOptionInput!]!){updateProjectV2Field(input:{fieldId:$field,singleSelectOptions:$options}){projectV2Field{... on ProjectV2SingleSelectField{id options{id name color}}}}}';
const COLORS = new Set(["GRAY", "BLUE", "GREEN", "YELLOW", "ORANGE", "RED", "PINK", "PURPLE"]);
const COLOR_CYCLE = ["BLUE", "YELLOW", "GREEN", "PURPLE", "ORANGE", "RED", "PINK", "GRAY"];
const M_CREATE = 'mutation($project:ID!,$title:String!,$body:String){addProjectV2DraftIssue(input:{projectId:$project,title:$title,body:$body}){projectItem{id}}}';
const Q_OWNER = 'query{user(login:"' + OWNER + '"){id}}';
const M_CREATE_PROJECT = 'mutation($owner:ID!,$title:String!){createProjectV2(input:{ownerId:$owner,title:$title}){projectV2{id number title url}}}';
const DEFAULT_BOARD_COLUMNS = ["A fazer", "Em execução", "Concluído"];

export class ProjectKanbanError extends Error {
  constructor(message, status = 502, code = "KANBAN_API_ERROR") { super(message); this.name = "ProjectKanbanError"; this.status = status; this.code = code; }
}

export function createProjectKanbanClient({ projectsToken = "", issuesToken = "", getPortfolio, fetchImpl = fetch, cacheMs = 60000, now = () => Date.now() } = {}) {
  let cache = null, cachedAt = 0, inFlight = null;
  const locks = new Map();

  async function graphql(query, variables) {
    if (!projectsToken) throw new ProjectKanbanError("Configure uma credencial separada do GitHub Projects com escopo project.", 503, "GITHUB_PROJECTS_NOT_CONFIGURED");
    let response;
    try {
      response = await fetchImpl(GRAPHQL, { method: "POST", headers: { Authorization: "Bearer " + projectsToken, "Content-Type": "application/json", Accept: "application/json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "portal-governanca-kanban" }, body: JSON.stringify({ query, variables }), signal: AbortSignal.timeout(20000) });
    } catch { throw new ProjectKanbanError("Falha de rede ao consultar GitHub Projects.", 503, "GITHUB_PROJECTS_NETWORK_ERROR"); }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const status = response.status;
      const message = status === 401 ? "Credencial GitHub Projects inválida ou sem escopo project." : status === 403 ? "GitHub recusou o acesso ao Project V2." : status === 404 ? "Project V2 não encontrado ou sem acesso." : "GitHub Projects respondeu HTTP " + status + ".";
      throw new ProjectKanbanError(message, [401, 403, 404].includes(status) ? status : 502, "GITHUB_PROJECTS_HTTP_" + status);
    }
    if (!data?.data || arr(data.errors).length) throw new ProjectKanbanError(text(data?.errors?.[0]?.message, 240) || "Resposta GraphQL inválida.", 502, "GITHUB_PROJECTS_GRAPHQL_ERROR");
    return data.data;
  }

  async function readGraphql(query, variables = {}) {
    if (!projectsToken) return { data: null, errors: [{ message: "Credencial GitHub Projects não configurada.", code: "GITHUB_PROJECTS_NOT_CONFIGURED", path: null }], requestId: null };
    try {
      const response = await fetchImpl(GRAPHQL, { method: "POST", headers: { Authorization: "Bearer " + projectsToken, "Content-Type": "application/json", Accept: "application/json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "portal-governanca-kanban" }, body: JSON.stringify({ query, variables }), signal: AbortSignal.timeout(20000) });
      const payload = await response.json().catch(() => null);
      const safe = value => text(value, 240).replace(/(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})/g, "[redigido]");
      const errors = arr(payload?.errors).map(error => ({ message: safe(error?.message), code: text(error?.extensions?.type || error?.extensions?.code || error?.type, 80) || null, path: arr(error?.path).map(String).join(".") || null }));
      if (!response.ok) errors.push({ message: "GitHub respondeu HTTP " + response.status + ".", code: "HTTP_" + response.status, path: null });
      if (!payload?.data && !errors.length) errors.push({ message: "Resposta GraphQL sem dados.", code: "GRAPHQL_RESPONSE_INVALID", path: null });
      return { data: response.ok ? payload?.data || null : null, errors, requestId: text(response.headers?.get?.("x-github-request-id"), 100) || null };
    } catch {
      return { data: null, errors: [{ message: "Falha de rede ao consultar GitHub GraphQL.", code: "GITHUB_PROJECTS_NETWORK_ERROR", path: null }], requestId: null };
    }
  }

  async function diagnosticRepository(fullName) {
    if (!issuesToken) return { data: null, errors: [{ message: "Credencial Fine-grained de leitura do GitHub não configurada.", code: "GITHUB_REPOSITORY_READ_NOT_CONFIGURED", path: null }], requestId: null };
    const [owner, name, extra] = String(fullName || "").split("/");
    if (owner !== OWNER || !name || extra !== undefined) return { data: null, errors: [{ message: "Referência do repositório inválida.", code: "GITHUB_REPOSITORY_REFERENCE_INVALID", path: null }], requestId: null };
    try {
      const response = await fetchImpl(REST + "/repos/" + encodeURIComponent(owner) + "/" + encodeURIComponent(name), {
        headers: { Authorization: "Bearer " + issuesToken, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "portal-governanca-kanban" },
        signal: AbortSignal.timeout(12000)
      });
      const payload = await response.json().catch(() => null);
      const safe = value => text(value, 240).replace(/(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})/g, "[redigido]");
      const errors = [];
      if (!response.ok) {
        const message = response.status === 404
          ? "A credencial Fine-grained de leitura não encontrou o repositório privado; confira o acesso All repositories e Metadata: read-only."
          : response.status === 403
            ? "O GitHub recusou a consulta de metadados do repositório pela credencial Fine-grained de leitura."
            : safe(payload?.message) || "GitHub respondeu HTTP " + response.status + ".";
        errors.push({ message, code: response.status === 404 ? "GITHUB_REPOSITORY_NOT_VISIBLE" : response.status === 403 ? "GITHUB_REPOSITORY_PERMISSION_DENIED" : "HTTP_" + response.status, path: null });
      }
      return {
        data: response.ok && payload ? {
          id: payload.id ?? null, nodeId: text(payload.node_id, 200),
          fullName: text(payload.full_name, 200), isPrivate: typeof payload.private === "boolean" ? payload.private : null
        } : null,
        errors, requestId: text(response.headers?.get?.("x-github-request-id"), 100) || null
      };
    } catch {
      return { data: null, errors: [{ message: "Falha de rede ao consultar metadados do repositório com a credencial de leitura.", code: "GITHUB_REPOSITORY_NETWORK_ERROR", path: null }], requestId: null };
    }
  }

  async function issueDetails(url, number) {
    if (!issuesToken) throw new ProjectKanbanError("Credencial de leitura de Issues não configurada.", 503, "GITHUB_ISSUES_NOT_CONFIGURED");
    const parsed = new URL(url), parts = parsed.pathname.split("/").filter(Boolean);
    if (parsed.hostname !== "github.com" || parts.length < 4 || parts[0] !== OWNER) throw new ProjectKanbanError("Referência da Issue inválida.", 400, "KANBAN_ISSUE_URL_INVALID");
    let response;
    try {
      response = await fetchImpl(REST + "/repos/" + encodeURIComponent(parts[0]) + "/" + encodeURIComponent(parts[1]) + "/issues/" + Number(number), { headers: { Authorization: "Bearer " + issuesToken, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "portal-governanca-kanban" }, signal: AbortSignal.timeout(12000) });
    } catch { throw new ProjectKanbanError("Falha de rede ao ler a Issue.", 503, "GITHUB_ISSUE_NETWORK_ERROR"); }
    const data = await response.json().catch(() => null);
    if (!response.ok) throw new ProjectKanbanError(response.status === 404 ? "Issue não encontrada ou sem acesso." : "Não foi possível ler o conteúdo da Issue (HTTP " + response.status + ").", response.status === 404 ? 404 : 502, "GITHUB_ISSUE_READ_FAILED");
    return data || {};
  }

  function normalizeTitle(value) {
    return String(value || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().replace(/\s+/g, " ");
  }

  function repositoryProjectsUrl(fullName) {
    const [owner, name, extra] = String(fullName || "").split("/");
    if (owner !== OWNER || !name || extra !== undefined || !/^[A-Za-z0-9_.-]+$/.test(name)) {
      throw new ProjectKanbanError("Repositório inválido para abrir a associação do Kanban.", 400, "KANBAN_REPOSITORY_URL_INVALID");
    }
    return "https://github.com/" + owner + "/" + name + "/projects";
  }

  async function resolveProject(projectId) {
    if (typeof projectId !== "string" || !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(projectId)) throw new ProjectKanbanError("Projeto inválido.", 400, "KANBAN_INVALID_PROJECT");
    const portfolio = await getPortfolio?.();
    const project = arr(portfolio?.projects).find(item => item?.id === projectId);
    if (!project) throw new ProjectKanbanError("Projeto não encontrado no Portfólio.", 404, "KANBAN_PROJECT_NOT_FOUND");
    const name = text(project.name, 120).trim();
    if (!name) throw new ProjectKanbanError("O projeto não possui nome válido no Portfólio.", 409, "KANBAN_PROJECT_NAME_MISSING");
    if (name.length > 100) throw new ProjectKanbanError("O nome do projeto excede o limite de 100 caracteres do GitHub Projects.", 409, "KANBAN_PROJECT_NAME_TOO_LONG");
    const repositories = arr(project.repositories).map(repo => ({
      fullName: text(repo?.fullName, 200).trim(),
      nodeId: text(repo?.nodeId, 200).trim(),
    })).filter(repo => repo.fullName).map(repo => ({ ...repo, projectsUrl: repositoryProjectsUrl(repo.fullName) }));
    if (!repositories.length) throw new ProjectKanbanError("Projeto sem repositórios vinculados.", 409, "KANBAN_PROJECT_WITHOUT_REPOSITORIES");
    return { id: project.id, name, repositories };
  }

  const pagingError = (code, path, message) => ({ code, path, message, requestId: null });

  async function readRepositories(board, initialErrors, path) {
    let connection = board.repositories;
    const errors = [...initialErrors], repositories = [], cursors = new Set();
    while (true) {
      const nodes = arr(connection?.nodes);
      for (const node of nodes) {
        if (node?.id || node?.nameWithOwner) {
          repositories.push({ nodeId: text(node.id, 200), fullName: text(node.nameWithOwner, 200) });
        }
      }
      if (!Array.isArray(connection?.nodes) || nodes.some(node => !node?.id && !node?.nameWithOwner)) {
        if (!errors.length) errors.push(pagingError("KANBAN_REPOSITORIES_INVALID", path, "Conexão de repositórios incompleta."));
      }
      const next = nextPage(connection, cursors, REPOSITORY_PAGE_LIMIT);
      if (next.invalid && !errors.length) errors.push(pagingError("KANBAN_REPOSITORIES_PAGE_LIMIT", path, "Paginação de repositórios incompleta ou cursor inválido."));
      if (next.done || next.invalid || !connection) break;
      const result = await readGraphql(Q_PROJECT_REPOSITORIES, { id: board.id, after: next.cursor });
      errors.push(...result.errors.map(error => ({ ...error, requestId: result.requestId })));
      connection = result.data?.node?.id === board.id ? result.data.node.repositories : null;
    }
    return { repositories, repositoriesComplete: errors.length === 0, errors };
  }

  async function readProjects() {
    const boards = [], errors = [], cursors = new Set();
    let after = null, complete = true, readable = false;
    while (true) {
      const result = await readGraphql(Q_PROJECTS, { after });
      const connection = result.data?.user?.projectsV2;
      const nodes = arr(connection?.nodes);
      const pageErrors = result.errors.map(error => ({ ...error, requestId: result.requestId }));
      const boardErrors = new Map();
      const hasUnscopedErrors = pageErrors.some(error => !error.path);
      for (const error of pageErrors) {
        const match = /^user\.projectsV2\.nodes\.(\d+)\.(.*)$/.exec(error.path || "");
        const board = match && nodes[Number(match[1])];
        if (board?.id && !board.closed) {
          if (!boardErrors.has(board.id)) boardErrors.set(board.id, []);
          boardErrors.get(board.id).push(error);
        } else {
          errors.push(board?.id ? { ...error, boardId: board.id, boardNumber: board.number } : error);
          if (!board?.id) complete = false;
        }
      }
      if (!Array.isArray(connection?.nodes)) {
        if (!pageErrors.length) errors.push(pagingError("KANBAN_PROJECT_LIST_INVALID", "user.projectsV2", "Lista de Projects V2 indisponível."));
        complete = false;
        break;
      }
      readable = true;
      for (const [index, board] of nodes.entries()) {
        if (!board?.id) {
          complete = false;
          continue;
        }
        if (board.closed) continue;
        const path = "user.projectsV2.nodes." + index + ".repositories";
        const relations = await readRepositories(board, boardErrors.get(board.id) || [], path);
        if (hasUnscopedErrors) relations.repositoriesComplete = false;
        boards.push({ id: board.id, number: board.number, title: text(board.title), url: text(board.url), ...relations });
      }
      const next = nextPage(connection, cursors, PROJECT_PAGE_LIMIT);
      if (next.done) break;
      if (next.invalid) {
        errors.push(pagingError("KANBAN_PROJECT_PAGE_LIMIT", "user.projectsV2", "Paginação de Projects V2 incompleta ou cursor inválido."));
        complete = false;
        break;
      }
      after = next.cursor;
    }
    return { boards, errors, readable, complete };
  }

  async function listProjects({ forceRefresh = false } = {}) {
    if (forceRefresh && inFlight) await inFlight;
    if (forceRefresh) { cache = null; cachedAt = 0; }
    if (cache && now() - cachedAt < cacheMs) return cache;
    if (inFlight) return inFlight;
    const pending = readProjects();
    inFlight = pending;
    try {
      const result = await pending;
      if (result.complete && result.boards.every(board => board.repositoriesComplete)) {
        cache = result;
        cachedAt = now();
      }
      return result;
    } finally {
      if (inFlight === pending) inFlight = null;
    }
  }

  async function boardsFor(projectId) {
    const project = await resolveProject(projectId);
    const { boards, complete } = await listProjects();
    const linked = boards.filter(board => project.repositories.some(repo => associationFor(board, repo) === "confirmed"));
    return { linked, indeterminate: !complete || boards.some(board => !board.repositoriesComplete) };
  }

  async function boardData(projectId, boardId, associations = null) {
    const { linked, indeterminate } = associations ?? await boardsFor(projectId);
    const board = linked.find(item => item.id === boardId);
    if (!board && indeterminate) throw new ProjectKanbanError("A associação do Project V2 está indeterminada.", 502, "KANBAN_ASSOCIATION_INDETERMINATE");
    if (!board) throw new ProjectKanbanError("O Project V2 não está vinculado aos repositórios deste projeto.", 404, "KANBAN_BOARD_NOT_LINKED");
    const fields = arr((await graphql(Q_FIELDS, { id: boardId })).node?.fields?.nodes);
    const field = fields.find(item => item?.name === STATUS && Array.isArray(item.options));
    if (!field) throw new ProjectKanbanError('Campo single-select "Status" não encontrado no Project V2.', 409, "KANBAN_STATUS_FIELD_MISSING");
    const columns = arr(field.options).map(option => ({ id: option.id, name: text(option.name, 40), color: text(option.color, 20) || "GRAY" }));
    const items = []; let after = null, pages = 0;
    do {
      const connection = (await graphql(Q_ITEMS, { id: boardId, after, field: STATUS })).node?.items;
      if (!connection) throw new ProjectKanbanError("Não foi possível carregar os cards do Project V2.", 502, "KANBAN_ITEMS_INVALID");
      for (const node of arr(connection.nodes)) {
        const content = node?.content || {}, type = content.__typename;
        const kind = type === "Issue" ? "issue" : type === "PullRequest" ? "pull_request" : type === "DraftIssue" ? "draft" : null;
        if (!kind) continue;
        items.push({ id: node.id, kind, number: Number.isInteger(content.number) ? content.number : null, title: text(content.title || "(sem título)"), url: text(content.url) || null, state: text(content.state, 20) || null, columnId: text(node.fieldValueByName?.optionId, 200) || null, updatedAt: text(node.updatedAt, 40) || null, draftBody: kind === "draft" ? text(content.body, 20000) : null });
      }
      if (!connection.pageInfo?.hasNextPage) break;
      after = connection.pageInfo.endCursor; pages++;
      if (!after || pages >= 100) throw new ProjectKanbanError("Limite de paginação dos cards atingido.", 502, "KANBAN_ITEMS_PAGE_LIMIT");
    } while (true);
    return { projectId, board: { id: board.id, number: board.number, title: board.title, url: board.url }, fieldId: field.id, columns, items };
  }

  async function getBoard({ projectId, boardId = null } = {}) {
    const { linked, indeterminate } = await boardsFor(projectId);
    const boards = linked.map(({ id, number, title, url, repositories }) => ({ id, number, title, url, repositories: repositories.map(repo => repo.fullName).filter(Boolean) }));
    if (!boardId && boards.length !== 1) return { projectId, boards, board: null, ...(indeterminate && { association: "indeterminate" }) };
    const data = await boardData(projectId, boardId || boards[0].id, { linked, indeterminate });
    const safeBoard = { projectId: data.projectId, board: data.board, columns: data.columns, items: data.items.map(({ draftBody, ...item }) => item) };
    return { projectId, boards, board: safeBoard };
  }

  async function getCard({ projectId, boardId, itemId } = {}) {
    if (!itemId) throw new ProjectKanbanError("Card não informado.", 400, "KANBAN_ITEM_REQUIRED");
    const board = await boardData(projectId, boardId), item = board.items.find(entry => entry.id === itemId);
    if (!item) throw new ProjectKanbanError("Card não encontrado.", 404, "KANBAN_ITEM_NOT_FOUND");
    const detail = { id: item.id, kind: item.kind, number: item.number, title: item.title, url: item.url, state: item.state, column: board.columns.find(c => c.id === item.columnId)?.name || "Sem status", labels: [], assignees: [], body: item.kind === "draft" ? item.draftBody || "" : "", bodyError: "" };
    if (item.kind === "draft") return detail;
    try {
      const data = await issueDetails(item.url, item.number);
      detail.title = text(data.title || detail.title); detail.state = text(data.state || detail.state, 20) || detail.state;
      detail.labels = arr(data.labels).map(label => text(label?.name, 80)).filter(Boolean).slice(0, 30);
      detail.assignees = arr(data.assignees).map(user => text(user?.login, 80)).filter(Boolean).slice(0, 20);
      detail.body = text(data.body, 20000);
    } catch (error) { detail.bodyError = text(error?.message || "Conteúdo indisponível.", 300); }
    return detail;
  }

  async function withLock(boardId, task) {
    const previous = locks.get(boardId) || Promise.resolve(); let release;
    const current = new Promise(resolve => { release = resolve; }), chain = previous.then(() => current);
    locks.set(boardId, chain); await previous;
    try { return await task(); } finally { release(); if (locks.get(boardId) === chain) locks.delete(boardId); }
  }

  async function ensureBoard({ projectId, refresh = false } = {}) {
    return withLock("ensure:" + String(projectId || ""), async () => {
      const project = await resolveProject(projectId);
      // A verificação manual acontece depois de uma mudança externa no GitHub.
      // Não reutilizar a lista em cache: ela pode anteceder o vínculo feito na UI.
      const { boards: all, complete } = await listProjects({ forceRefresh: refresh });
      const linked = all.filter(board => project.repositories.some(repo => associationFor(board, repo) === "confirmed"));

      const response = (action, target, repository, warning = "") => ({
        action, projectId, boardId: target?.id || null,
        boardNumber: target?.number ?? null,
        boardTitle: target?.title || project.name,
        boardUrl: target?.url || "",
        repositoryFullName: repository?.fullName || null,
        repositoryProjectsUrl: repository?.projectsUrl || null,
        warning
      });

      const uncertain = () => response("indeterminate", null, null, "A associação está indeterminada porque a leitura do GitHub ficou incompleta.");
      if (linked.length > 1) return { action: "multiple", projectId, boardId: null };
      if (linked.length === 1) {
        const target = linked[0];
        const missing = project.repositories.find(repository => associationFor(target, repository) !== "confirmed");
        if (missing) return response("needs_link", target, missing);
        return response("already_linked", target, null);
      }

      if (!complete || all.some(board => !board.repositoriesComplete)) return uncertain();

      const aliases = new Set([
        project.name, project.id, "Kanban " + project.name, project.name + " Kanban",
        "Kanban " + project.id, project.id + " Kanban",
        ...project.repositories.flatMap(repository => {
          const name = repository.fullName.split("/").pop();
          return [name, "Kanban " + name, name + " Kanban"];
        })
      ].map(normalizeTitle).filter(Boolean));
      const matches = all.filter(board => aliases.has(normalizeTitle(board.title)));
      if (matches.length > 1) throw new ProjectKanbanError("Mais de um GitHub Project corresponde ao nome deste projeto. Nenhum quadro foi associado para evitar misturar projetos.", 409, "KANBAN_PROJECT_MATCH_AMBIGUOUS");

      if (matches.length === 1) {
        const target = matches[0];
        const foreignRepositories = target.repositories.filter(repository => !project.repositories.some(repo => repositoryMatches(repo, repository)));
        if (foreignRepositories.length) throw new ProjectKanbanError("Existe um GitHub Project com o mesmo nome, mas ele já está associado a outro repositório (" + foreignRepositories.map(repo => repo.fullName || repo.nodeId).join(", ") + "). Nenhuma associação foi alterada.", 409, "KANBAN_PROJECT_NAME_OWNED_BY_OTHER_REPOSITORY");
        const repository = project.repositories.find(entry => associationFor(target, entry) !== "confirmed") || project.repositories[0];
        return response("needs_link", target, repository);
      }

      const ownerId = (await graphql(Q_OWNER, {})).user?.id;
      if (!ownerId) throw new ProjectKanbanError("Não foi possível localizar o proprietário mmcromero no GitHub.", 502, "KANBAN_PROJECT_OWNER_NOT_FOUND");
      let created;
      try {
        // Mesma mutation do add-on Kanban funcional no Home Assistant:
        // cria o User Project sem repositoryId; o vínculo é concluído na UI do GitHub.
        created = (await graphql(M_CREATE_PROJECT, { owner: ownerId, title: project.name })).createProjectV2?.projectV2;
        cache = null; cachedAt = 0;
      } catch (error) {
        cache = null; cachedAt = 0;
        throw new ProjectKanbanError("Não foi possível criar o GitHub Project para " + project.name + ". Verifique a credencial github_projects_token (escopo project). Detalhe: " + text(error?.message || "erro desconhecido", 180), error?.status || 502, "KANBAN_PROJECT_CREATE_FAILED");
      }
      if (!created?.id) throw new ProjectKanbanError("GitHub não confirmou a criação do quadro.", 502, "KANBAN_PROJECT_CREATE_UNCONFIRMED");

      let warning = "";
      try {
        const fields = arr((await graphql(Q_FIELDS, { id: created.id })).node?.fields?.nodes);
        const status = fields.find(field => field?.name === STATUS && Array.isArray(field.options));
        if (!status?.id || !status.options.length) warning = 'O quadro foi criado, mas o campo "Status" não foi encontrado para aplicar as colunas padrão.';
        else {
          const options = status.options.map((option, index) => ({ id: option.id, name: DEFAULT_BOARD_COLUMNS[index] || text(option.name, 40), description: "", color: text(option.color, 20) || "GRAY" }));
          await graphql(M_COLUMNS, { field: status.id, options });
        }
      } catch (error) {
        warning = "O quadro foi criado, mas as colunas padrão não foram renomeadas: " + text(error?.message || "erro desconhecido", 180);
      }

      cache = null; cachedAt = 0;
      const verified = (await listProjects()).boards.find(board => board.id === created.id);
      if (!verified) throw new ProjectKanbanError("O GitHub recebeu a criação, mas o quadro não apareceu na releitura.", 502, "KANBAN_SETUP_NOT_VERIFIED");
      if (!verified.repositoriesComplete) return uncertain();
      return response("created_unlinked", verified, project.repositories[0], warning);
    });
  }

  async function diagnoseProjectLink({ projectId } = {}) {
    const project = await resolveProject(projectId);
    const target = project.repositories[0];
    const [identity, repository, projects] = await Promise.all([
      readGraphql(Q_DIAG_IDENTITY, {}),
      diagnosticRepository(target.fullName),
      readProjects()
    ]);
    const { boards, complete, readable } = projects;
    const errors = [
      ...identity.errors.map(error => ({ ...error, stage: "identity", requestId: identity.requestId })),
      ...repository.errors.map(error => ({ ...error, stage: "repository", requestId: repository.requestId })),
      ...projects.errors.map(error => ({ ...error, stage: "projects" })),
      ...boards.flatMap(board => board.errors.map(error => ({ ...error, stage: "projects", boardId: board.id, boardNumber: board.number })))
    ];
    const aliases = new Set([project.name, project.id, "Kanban " + project.name, project.name + " Kanban",
      ...project.repositories.flatMap(item => { const repoName = item.fullName.split("/").pop(); return [repoName, "Kanban " + repoName, repoName + " Kanban"]; })
    ].map(normalizeTitle));
    const repoNode = repository.data;
    const reference = { ...target, nodeId: repoNode?.nodeId || target.nodeId };
    const nodeIdMatches = target.nodeId && repoNode?.nodeId ? target.nodeId === repoNode.nodeId : null;
    const matchingBoards = boards
      .filter(board => aliases.has(normalizeTitle(board.title)) || board.repositories.some(repo => repositoryMatches(reference, repo)))
      .map(board => {
        const association = associationFor(board, reference);
        return { id: board.id, number: board.number, title: board.title, url: board.url, repositories: board.repositories.map(repo => repo.fullName).filter(Boolean), repositoriesComplete: board.repositoriesComplete, association, linked: association === "confirmed" };
      });
    const viewerLogin = text(identity.data?.viewer?.login, 80) || null;
    const confirmed = matchingBoards.some(board => board.linked);
    const association = confirmed ? "confirmed"
      : complete && boards.every(board => board.repositoriesComplete) && viewerLogin === OWNER && repoNode
        ? "absent" : "indeterminate";
    const conclusions = {
      confirmed: "Associação confirmada na conexão ProjectV2.repositories do quadro.",
      absent: "Associação ausente nas conexões ProjectV2.repositories lidas integralmente com a credencial Projects.",
      indeterminate: "Associação indeterminada. A consulta ao GitHub falhou, retornou dados parciais ou ficou incompleta."
    };
    return {
      projectId: project.id, checkedAt: new Date(now()).toISOString(), viewerLogin,
      repository: { fullName: repoNode?.fullName || target.fullName, accessible: Boolean(repoNode), isPrivate: typeof repoNode?.isPrivate === "boolean" ? repoNode.isPrivate : null, nodeIdMatches },
      projects: { readable, count: boards.length, complete },
      association, matchingBoards, errors,
      conclusion: conclusions[association]
    };
  }

  async function moveCard({ projectId, boardId, itemId, toColumnId, expectedColumnId = null } = {}) {
    if (![projectId, boardId, itemId, toColumnId].every(value => typeof value === "string" && value.trim())) throw new ProjectKanbanError("Dados incompletos para mover o card.", 400, "KANBAN_MOVE_REQUIRED");
    return withLock(boardId, async () => {
      const board = await boardData(projectId, boardId), item = board.items.find(entry => entry.id === itemId);
      if (!item) throw new ProjectKanbanError("Card não encontrado.", 404, "KANBAN_ITEM_NOT_FOUND");
      if (item.columnId !== (expectedColumnId || null)) throw new ProjectKanbanError("O card mudou no GitHub. Atualize o quadro antes de mover.", 409, "KANBAN_CONFLICT");
      if (item.columnId === toColumnId) throw new ProjectKanbanError("O card já está nessa coluna.", 409, "KANBAN_ALREADY_IN_COLUMN");
      if (!board.columns.some(column => column.id === toColumnId)) throw new ProjectKanbanError("Coluna de destino inexistente.", 400, "KANBAN_COLUMN_NOT_FOUND");
      await graphql(M_MOVE, { project: boardId, item: itemId, field: board.fieldId, option: toColumnId });
      const after = await boardData(projectId, boardId), updated = after.items.find(entry => entry.id === itemId);
      cache = null; return { verified: Boolean(updated && updated.columnId === toColumnId), fromColumnId: item.columnId, toColumnId };
    });
  }

  async function reorderCard({ projectId, boardId, itemId, afterItemId = null, expectedColumnId = null } = {}) {
    if (![projectId, boardId, itemId].every(value => typeof value === "string" && value.trim())) throw new ProjectKanbanError("Dados incompletos para reordenar o card.", 400, "KANBAN_REORDER_REQUIRED");
    return withLock(boardId, async () => {
      const board = await boardData(projectId, boardId), item = board.items.find(entry => entry.id === itemId);
      if (!item) throw new ProjectKanbanError("Card não encontrado.", 404, "KANBAN_ITEM_NOT_FOUND");
      if (item.columnId !== (expectedColumnId || null)) throw new ProjectKanbanError("O card mudou no GitHub. Atualize o quadro antes de reordenar.", 409, "KANBAN_CONFLICT");
      if (afterItemId) {
        const anchor = board.items.find(entry => entry.id === afterItemId);
        if (!anchor || anchor.columnId !== item.columnId || anchor.id === item.id) throw new ProjectKanbanError("O card de referência precisa estar na mesma coluna.", 400, "KANBAN_REORDER_ANCHOR_INVALID");
      }
      await graphql(M_REORDER, { project: boardId, item: itemId, after: afterItemId || null });
      const after = await boardData(projectId, boardId), order = after.items.filter(entry => entry.columnId === item.columnId).map(entry => entry.id);
      cache = null;
      return { verified: afterItemId ? order.indexOf(itemId) === order.indexOf(afterItemId) + 1 : order[0] === itemId };
    });
  }

  async function updateColumns({ projectId, boardId, columns } = {}) {
    if (!Array.isArray(columns) || columns.length < 1 || columns.length > 20) throw new ProjectKanbanError("Envie de 1 a 20 colunas.", 400, "KANBAN_COLUMNS_INVALID");
    return withLock(boardId, async () => {
      const board = await boardData(projectId, boardId), current = new Map(board.columns.map(column => [column.id, column])), seen = new Set(), idsSeen = new Set();
      const normalized = columns.map((column, index) => {
        const name = typeof column?.name === "string" ? column.name.trim() : "";
        const color = String(column?.color || COLOR_CYCLE[index % COLOR_CYCLE.length]).toUpperCase();
        if (!name || name.length > 40) throw new ProjectKanbanError("Nome de coluna deve ter de 1 a 40 caracteres.", 400, "KANBAN_COLUMN_NAME_INVALID");
        const key = name.toLocaleLowerCase("pt-BR");
        if (seen.has(key)) throw new ProjectKanbanError("Nome de coluna repetido: " + name, 400, "KANBAN_COLUMN_DUPLICATE");
        if (!COLORS.has(color)) throw new ProjectKanbanError("Cor inválida para a coluna " + name, 400, "KANBAN_COLUMN_COLOR_INVALID");
        if (column.id && !current.has(column.id)) throw new ProjectKanbanError("Coluna desconhecida.", 400, "KANBAN_COLUMN_UNKNOWN");
        if (column.id && idsSeen.has(column.id)) throw new ProjectKanbanError("Coluna repetida.", 400, "KANBAN_COLUMN_DUPLICATE_ID");
        if (column.id) idsSeen.add(column.id);
        seen.add(key); return { id: column.id || null, name, color };
      });
      const keep = new Set(normalized.map(column => column.id).filter(Boolean));
      for (const column of board.columns) if (!keep.has(column.id)) {
        const count = board.items.filter(item => item.columnId === column.id).length;
        if (count) throw new ProjectKanbanError('A coluna "' + column.name + '" possui ' + count + ' card(s). Mova-os antes de removê-la.', 409, "KANBAN_COLUMN_NOT_EMPTY");
      }
      const options = normalized.map(column => ({ name: column.name, description: "", color: column.color, ...(column.id ? { id: column.id } : {}) }));
      const saved = arr((await graphql(M_COLUMNS, { field: board.fieldId, options })).updateProjectV2Field?.projectV2Field?.options);
      if (saved.length !== normalized.length) throw new ProjectKanbanError("GitHub não confirmou as colunas.", 502, "KANBAN_COLUMNS_UNCONFIRMED");
      const after = await boardData(projectId, boardId);
      const verified = after.columns.length === normalized.length && after.columns.every((column, index) => column.name === normalized[index].name && column.color === normalized[index].color);
      cache = null;
      return { verified, columns: after.columns };
    });
  }

  async function createCard({ projectId, boardId, title, body = "", toColumnId } = {}) {
    const cleanTitle = typeof title === "string" ? title.trim() : "";
    if (!cleanTitle || cleanTitle.length > 200 || !toColumnId) throw new ProjectKanbanError("Informe título (até 200 caracteres) e coluna.", 400, "KANBAN_CREATE_CARD_INVALID");
    return withLock(boardId, async () => {
      const board = await boardData(projectId, boardId);
      if (!board.columns.some(column => column.id === toColumnId)) throw new ProjectKanbanError("Coluna de destino inexistente.", 400, "KANBAN_COLUMN_NOT_FOUND");
      const created = (await graphql(M_CREATE, { project: boardId, title: cleanTitle, body: text(body, 20000) || null })).addProjectV2DraftIssue?.projectItem?.id;
      if (!created) throw new ProjectKanbanError("GitHub não confirmou a criação do card.", 502, "KANBAN_CARD_CREATE_UNCONFIRMED");
      let verified = false, warning = "";
      try {
        await graphql(M_MOVE, { project: boardId, item: created, field: board.fieldId, option: toColumnId });
        verified = (await boardData(projectId, boardId)).items.some(item => item.id === created && item.columnId === toColumnId);
        if (!verified) warning = "Card criado, mas a coluna não foi confirmada pelo GitHub.";
      } catch (error) { warning = "Card criado, mas a coluna não foi definida: " + text(error?.message, 200); }
      cache = null; return { itemId: created, verified, warning };
    });
  }

  return { getBoard, ensureBoard, diagnoseProjectLink, getCard, moveCard, reorderCard, updateColumns, createCard, invalidateCache() { cache = null; cachedAt = 0; } };
}