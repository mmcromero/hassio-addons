import { describe, expect, it } from "vitest";
import { createProjectKanbanClient, ProjectKanbanError } from "../server/kanban.mjs";

function fixture({ linked = true, title = "Portal de Governança", repositories = null, viewerLogin = "mmcromero", repositoryAccessible = true, projectsErrors = [], projectsPageInfo = { hasNextPage: false, endCursor: null }, repositoryPage, extraProjects = [], itemsByBoard = new Map() } = {}) {
  let column = "todo";
  let createdId = null;
  let options = [{ id: "todo", name: "A fazer", color: "GRAY" }, { id: "doing", name: "Em execução", color: "BLUE" }];
  const repositoryIds = { "mmcromero/portal-governanca": "REPO_PORTAL", "mmcromero/outro": "REPO_OTHER" };
  const board = { id: "PVT_kwHOA", number: 7, title, url: "https://github.com/users/mmcromero/projects/7", repositories: repositories ?? (linked ? ["mmcromero/portal-governanca"] : ["mmcromero/outro"]) };
  const boards = [board];
  const items = [{ id: "ITEM_1", kind: "issue", number: 12, title: "Implementar Kanban", url: "https://github.com/mmcromero/portal-governanca/issues/12", state: "OPEN", columnId: column }];
  const calls = [];
  const repositoriesConnection = (entry, after = null) => repositoryPage?.(entry, after) ?? {
    nodes: entry.repositories.map(repo => typeof repo === "string" ? { id: repositoryIds[repo] || "REPO_OTHER", nameWithOwner: repo } : repo),
    pageInfo: { hasNextPage: false, endCursor: null }
  };
  const response = data => ({ ok: true, status: 200, headers: { get: () => null }, json: async () => data });
  const failure = (data, status) => ({ ok: false, status, headers: { get: () => null }, json: async () => data });
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    if (String(url).includes("graphql")) {
      const body = JSON.parse(init.body || "{}"), query = body.query || "";
      if (query.includes("viewer{login}")) return response({ data: { viewer: { login: viewerLogin }, user: { id: "USER_1", login: "mmcromero" } } });
      if (query.includes("repository(owner:$owner,name:$name)")) throw new Error("O token Projects não deve consultar metadados do repositório.");
      if (query.includes("projectsV2(first:50")) {
        const payload = { data: { user: { projectsV2: { nodes: boards.map(entry => ({ ...entry, closed: false, repositories: repositoriesConnection(entry) })), pageInfo: projectsPageInfo } } } };
        if (projectsErrors.length) payload.errors = projectsErrors;
        return response(payload);
      }
      if (query.includes("repositories(first:100,after:$after)")) {
        const entry = boards.find(board => board.id === body.variables.id);
        return response({ data: { node: { id: entry.id, repositories: repositoriesConnection(entry, body.variables.after) } } });
      }
      if (query.includes("user(login:")) return response({ data: { user: { id: "USER_1" } } });
      if (query.includes("createProjectV2")) {
        const created = { id: "PVT_NEW", number: 8, title: body.variables.title, url: "https://github.com/users/mmcromero/projects/8", repositories: [] };
        boards.push(created);
        return response({ data: { createProjectV2: { projectV2: { id: created.id, number: created.number, title: created.title, url: created.url } } } });
      }
      if (query.includes("linkProjectV2ToRepository")) throw new Error("A associação deve ser concluída pela interface do GitHub.");
      if (query.includes("fields(first:50)")) return response({ data: { node: { fields: { nodes: [{ id: "FIELD_STATUS", name: "Status", options }] } } } });
      if (query.includes("items(first:100")) {
        const rows = [...(itemsByBoard.get(body.variables.id) ?? items)];
        if (createdId) rows.push({ id: createdId, kind: "draft", title: "Novo rascunho", url: null, state: null, columnId: column, draftBody: "Descrição" });
        return response({ data: { node: { items: { nodes: rows.map(item => ({ id: item.id, updatedAt: "2026-11-28T12:00:00Z", content: item.kind === "draft" ? { __typename: "DraftIssue", title: item.title, body: item.draftBody } : item.kind === "pull_request" ? { __typename: "PullRequest", number: item.number, title: item.title, url: item.url, state: item.state } : { __typename: "Issue", number: item.number, title: item.title, url: item.url, state: item.state }, fieldValueByName: { optionId: item.columnId, name: options.find(option => option.id === item.columnId)?.name } })), pageInfo: { hasNextPage: false, endCursor: null } } } } });
      }
      if (query.includes("updateProjectV2ItemFieldValue")) { column = body.variables.option; const target = items.find(item => item.id === body.variables.item); if (target) target.columnId = column; return response({ data: { updateProjectV2ItemFieldValue: { projectV2Item: { id: body.variables.item } } } }); }
      if (query.includes("updateProjectV2Field")) {
        options = body.variables.options.map((option, index) => ({ id: option.id || "column_new_" + index, name: option.name, color: option.color }));
        return response({ data: { updateProjectV2Field: { projectV2Field: { id: "FIELD_STATUS", options } } } });
      }
      if (query.includes("updateProjectV2ItemPosition")) {
        const index = items.findIndex(item => item.id === body.variables.item);
        const [moved] = items.splice(index, 1);
        const anchor = body.variables.after ? items.findIndex(item => item.id === body.variables.after) : -1;
        items.splice(anchor + 1, 0, moved);
        return response({ data: { updateProjectV2ItemPosition: { items: { totalCount: items.length } } } });
      }
      if (query.includes("addProjectV2DraftIssue")) { createdId = "DRAFT_1"; return response({ data: { addProjectV2DraftIssue: { projectItem: { id: createdId } } } }); }
      throw new Error("GraphQL inesperado: " + query.slice(0, 80));
    }
    const parsedUrl = new URL(String(url));
    if (/^\/repos\/[^/]+\/[^/]+$/.test(parsedUrl.pathname)) {
      const fullName = parsedUrl.pathname.replace(/^\/repos\//, "");
      if (!repositoryAccessible) return failure({ message: "Not Found" }, 404);
      return response({ id: 123, node_id: repositoryIds[fullName] || "REPO_OTHER", full_name: fullName, private: true });
    }
    if (String(url).includes("/issues/12")) return response({ title: "Implementar Kanban", state: "open", body: "Descrição interna da Issue", labels: [{ name: "P1" }], assignees: [{ login: "mmcromero" }] });
    throw new Error("URL inesperada: " + url);
  };
  const client = createProjectKanbanClient({
    projectsToken: "projects-token", issuesToken: "issues-token", fetchImpl,
    getPortfolio: async () => ({ projects: [{ id: "portal-governanca", name: "Portal de Governança", repositories: [{ fullName: "mmcromero/portal-governanca", nodeId: "REPO_PORTAL" }] }, ...extraProjects] })
  });
  return { client, calls, board, boards, items };
}
describe("GitHub Projects V2 no detalhe do projeto", () => {
  it("mantém a leitura restrita aos quadros já associados ao projeto", async () => {
    const linked = fixture();
    const result = await linked.client.getBoard({ projectId: "portal-governanca" });
    expect(result.board?.board.title).toBe("Portal de Governança");
    expect(result.board?.items).toHaveLength(1);
    const unlinked = fixture({ linked: false });
    const empty = await unlinked.client.getBoard({ projectId: "portal-governanca" });
    expect(empty.boards).toHaveLength(0);
    expect(empty.board).toBeNull();
  });
  it("localiza um Project V2 existente pelo nome e oferece o vínculo manual no repositório correto", async () => {
    const { client, calls, board } = fixture({ linked: false, title: "Portal de Governanca", repositories: [] });
    const setup = await client.ensureBoard({ projectId: "portal-governanca" });
    expect(setup.action).toBe("needs_link");
    expect(setup.boardId).toBe(board.id);
    expect(setup.repositoryFullName).toBe("mmcromero/portal-governanca");
    expect(setup.repositoryProjectsUrl).toBe("https://github.com/mmcromero/portal-governanca/projects");
    expect(board.repositories).toEqual([]);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("linkProjectV2ToRepository"))).toBe(false);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("createProjectV2"))).toBe(false);
  });
  it("reconhece quadro existente com prefixo Kanban e oferece o vínculo manual", async () => {
    const { client, board, calls } = fixture({ linked: false, title: "Kanban Portal de Governança", repositories: [] });
    const setup = await client.ensureBoard({ projectId: "portal-governanca" });
    expect(setup.action).toBe("needs_link");
    expect(setup.boardId).toBe(board.id);
    expect(setup.repositoryProjectsUrl).toBe("https://github.com/mmcromero/portal-governanca/projects");
    expect(board.repositories).toEqual([]);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("linkProjectV2ToRepository"))).toBe(false);
  });
  it("usa o projeto já autorizado pela allowlist ao diagnosticar quadro sem vínculo", async () => {
    const { client, board, calls } = fixture({ linked: false, title: "Portal Customizado", repositories: [] });
    const projectOverride = {
      id: "portal-governanca",
      name: "Portal Customizado",
      repositories: [{ fullName: "mmcromero/portal-governanca", nodeId: "REPO_PORTAL" }]
    };
    const setup = await client.ensureBoard({ projectId: "portal-governanca", refresh: true, projectOverride });
    expect(setup.action).toBe("needs_link");
    expect(setup.boardId).toBe(board.id);
    expect(setup.boardTitle).toBe("Portal Customizado");
    expect(setup.repositoryProjectsUrl).toBe("https://github.com/mmcromero/portal-governanca/projects");
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("linkProjectV2ToRepository"))).toBe(false);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("createProjectV2"))).toBe(false);
  });
  it("não cria Projects V2 quando o repositório não possui quadro existente", async () => {
    const { client, calls, boards } = fixture({ linked: false, title: "Quadro de outro projeto", repositories: ["mmcromero/outro"] });
    const setup = await client.ensureBoard({ projectId: "portal-governanca" });
    expect(setup.action).toBe("not_found");
    expect(setup.boardId).toBeNull();
    expect(boards).toHaveLength(1);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("createProjectV2"))).toBe(false);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("linkProjectV2ToRepository"))).toBe(false);
  });
  it("reconhece o quadro existente depois que o proprietário conclui o vínculo no GitHub", async () => {
    const { client, board } = fixture({ linked: false, title: "Portal de Governança", repositories: [] });
    const setup = await client.ensureBoard({ projectId: "portal-governanca" });
    expect(setup.action).toBe("needs_link");
    board.repositories.push("mmcromero/portal-governanca");
    const verified = await client.ensureBoard({ projectId: "portal-governanca", refresh: true });
    expect(verified.action).toBe("already_linked");
    expect(verified.boardId).toBe(board.id);
    const result = await client.getBoard({ projectId: "portal-governanca" });
    expect(result.board?.board.id).toBe(board.id);
  });
  it("não reutiliza um quadro homônimo já associado a outro projeto", async () => {
    const { client, calls } = fixture({ linked: false, title: "Portal de Governança", repositories: ["mmcromero/outro"] });
    await expect(client.ensureBoard({ projectId: "portal-governanca" })).rejects.toMatchObject({ status: 409, code: "KANBAN_PROJECT_NAME_OWNED_BY_OTHER_REPOSITORY" });
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("linkProjectV2ToRepository"))).toBe(false);
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("createProjectV2"))).toBe(false);
  });
  it("lê o conteúdo interno da Issue pela credencial de leitura existente", async () => {
    const { client, calls } = fixture();
    const board = await client.getBoard({ projectId: "portal-governanca" });
    const detail = await client.getCard({ projectId: "portal-governanca", boardId: board.board.board.id, itemId: "ITEM_1" });
    expect(detail.body).toBe("Descrição interna da Issue");
    expect(detail.labels).toEqual(["P1"]);
    expect(calls.some(call => call.url.includes("/issues/12"))).toBe(true);
  });
  it("identifica Pull Requests sem classificá-los como Issues ou DraftIssues", async () => {
    const { client, items } = fixture();
    items.push({ id: "PR_1", kind: "pull_request", number: 14, title: "Ajustar integração", url: "https://github.com/mmcromero/portal-governanca/pull/14", state: "OPEN", columnId: "todo" });
    const result = await client.getBoard({ projectId: "portal-governanca" });
    expect(result.board.items.find(item => item.id === "PR_1")?.kind).toBe("pull_request");
  });
  it("bloqueia uma movimentação baseada em status desatualizado", async () => {
    const { client, calls } = fixture();
    await expect(client.moveCard({ projectId: "portal-governanca", boardId: "PVT_kwHOA", itemId: "ITEM_1", toColumnId: "doing", expectedColumnId: "done" })).rejects.toMatchObject({ status: 409, code: "KANBAN_CONFLICT" });
    expect(calls.some(call => JSON.parse(call.init.body || "{}").query?.includes("updateProjectV2ItemFieldValue"))).toBe(false);
  });
  it("move o card e confirma o status relendo o Project V2", async () => {
    const { client } = fixture();
    const result = await client.moveCard({ projectId: "portal-governanca", boardId: "PVT_kwHOA", itemId: "ITEM_1", toColumnId: "doing", expectedColumnId: "todo" });
    expect(result.verified).toBe(true);
    expect(result.toColumnId).toBe("doing");
  });
  it("impede remover coluna que ainda contém cards", async () => {
    const { client } = fixture();
    await expect(client.updateColumns({ projectId: "portal-governanca", boardId: "PVT_kwHOA", columns: [{ id: "doing", name: "Em execução", color: "BLUE" }] }))
      .rejects.toMatchObject({ status: 409, code: "KANBAN_COLUMN_NOT_EMPTY" });
  });
  it("renomeia e adiciona colunas com confirmação de releitura", async () => {
    const { client } = fixture();
    const result = await client.updateColumns({ projectId: "portal-governanca", boardId: "PVT_kwHOA", columns: [
      { id: "todo", name: "A fazer agora", color: "GRAY" },
      { id: "doing", name: "Em execução", color: "BLUE" },
      { id: null, name: "Concluído", color: "GREEN" }
    ] });
    expect(result.verified).toBe(true);
    expect(result.columns.map(column => column.name)).toEqual(["A fazer agora", "Em execução", "Concluído"]);
  });
  it("reordena cards dentro da mesma coluna e confirma a posição", async () => {
    const { client, items } = fixture();
    items.push({ id: "ITEM_2", kind: "issue", number: 13, title: "Segunda Issue", url: "https://github.com/mmcromero/portal-governanca/issues/13", state: "OPEN", columnId: "todo" });
    const result = await client.reorderCard({ projectId: "portal-governanca", boardId: "PVT_kwHOA", itemId: "ITEM_1", afterItemId: "ITEM_2", expectedColumnId: "todo" });
    expect(result.verified).toBe(true);
    expect(items.map(item => item.id)).toEqual(["ITEM_2", "ITEM_1"]);
  });
  it("cria um rascunho e o coloca na coluna escolhida", async () => {
    const { client } = fixture();
    const result = await client.createCard({ projectId: "portal-governanca", boardId: "PVT_kwHOA", title: "Novo card", body: "Descrição", toColumnId: "doing" });
    expect(result.itemId).toBe("DRAFT_1");
    expect(result.verified).toBe(true);
  });
  it("não envia o corpo de DraftIssue na resposta resumida do quadro", async () => {
    const { client } = fixture();
    await client.createCard({ projectId: "portal-governanca", boardId: "PVT_kwHOA", title: "Novo card", body: "Descrição privada", toColumnId: "doing" });
    const result = await client.getBoard({ projectId: "portal-governanca" });
    const draft = result.board.items.find(item => item.id === "DRAFT_1");
    expect(draft).toBeDefined();
    expect(draft).not.toHaveProperty("draftBody");
  });
  it("não tenta consultar GitHub Projects sem a credencial separada", async () => {
    const client = createProjectKanbanClient({ getPortfolio: async () => ({ projects: [{ id: "portal-governanca", repositories: [{ fullName: "mmcromero/portal-governanca" }] }] }) });
    await expect(client.getBoard({ projectId: "portal-governanca" })).rejects.toBeInstanceOf(ProjectKanbanError);
  });
  it("diagnostica identidade, repositório privado e vínculo sem executar mutações", async () => {
    const { client, calls } = fixture();
    const result = await client.diagnoseProjectLink({ projectId: "portal-governanca" });
    expect(result.viewerLogin).toBe("mmcromero");
    expect(result.repository).toMatchObject({ accessible: true, isPrivate: true, nodeIdMatches: true });
    expect(result.matchingBoards[0]?.linked).toBe(true);
    expect(JSON.stringify(result)).not.toContain("projects-token");
    const repositoryCall = calls.find(call => new URL(call.url).pathname === "/repos/mmcromero/portal-governanca");
    expect(repositoryCall?.init.headers.Authorization).toBe("Bearer issues-token");
    const projectCalls = calls.filter(call => call.url.includes("graphql"));
    expect(projectCalls.every(call => call.init.headers.Authorization === "Bearer projects-token")).toBe(true);
    const queries = projectCalls.map(call => JSON.parse(call.init.body).query);
    expect(queries.every(query => query.trim().startsWith("query"))).toBe(true);
  });
  it("preserva erros GraphQL parciais da conexão de repositórios", async () => {
    const { client } = fixture({ linked: false, title: "Portal de Governança", repositories: [], projectsErrors: [{ message: "Resource not accessible by integration", path: ["user","projectsV2","nodes",0,"repositories"], extensions: { type: "FORBIDDEN" } }] });
    const result = await client.diagnoseProjectLink({ projectId: "portal-governanca" });
    expect(result.errors.some(error => error.stage === "projects" && error.path?.includes("repositories"))).toBe(true);
    expect(result.conclusion).toMatch(/parciais|erro/i);
  });
  it("identifica quando a credencial Fine-grained de leitura não consegue resolver o repositório privado", async () => {
    const { client } = fixture({ repositoryAccessible: false, repositories: [] });
    const result = await client.diagnoseProjectLink({ projectId: "portal-governanca" });
    expect(result.repository.accessible).toBe(false);
    expect(result.errors.some(error => error.stage === "repository" && error.code === "GITHUB_REPOSITORY_NOT_VISIBLE")).toBe(true);
    expect(result.association).toBe("indeterminate");
  });

});
describe("Interpretação das associações de repositórios", () => {
  const projectId = "portal-governanca";
  const target = { id: "REPO_PORTAL", nameWithOwner: "mmcromero/portal-governanca" };
  const lastPage = { hasNextPage: false, endCursor: null };
  const nextPage = { hasNextPage: true, endCursor: "repos-2" };
  const repositoryError = index => ({ message: "Conexão indisponível", type: "FORBIDDEN", path: ["user", "projectsV2", "nodes", index, "repositories"] });

  it("encontra o repositório na segunda página da conexão do quadro #15", async () => {
    const { client, board, calls } = fixture({
      repositoryPage: (_, after) => after
        ? { nodes: [target], pageInfo: lastPage }
        : { nodes: [], pageInfo: nextPage }
    });
    board.number = 15;
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.matchingBoards).toEqual([expect.objectContaining({ id: board.id, number: 15, association: "confirmed", repositoriesComplete: true })]);
    expect(result.association).toBe("confirmed");
    const queries = calls.filter(call => call.url.endsWith("/graphql")).map(call => JSON.parse(call.init.body));
    expect(queries).toContainEqual(expect.objectContaining({ variables: { id: board.id, after: "repos-2" } }));
    expect((await client.getBoard({ projectId })).board.board.number).toBe(15);
  });

  it.each([
    ["mesmo ID com caixa diferente", "REPO_PORTAL", "MMCRomero/Portal-Governanca", "confirmed"],
    ["IDs divergentes com o mesmo nome", "REPO_DIFFERENT", target.nameWithOwner, "absent"],
    ["fallback com ID ausente e caixa diferente", null, " MMCRomero/Portal-Governanca ", "confirmed"]
  ])("compara %s", async (_, id, nameWithOwner, expected) => {
    const { client } = fixture({ repositories: [{ id, nameWithOwner }] });
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.association).toBe(expected);
    expect(result.matchingBoards[0].association).toBe(expected);
    expect(Boolean((await client.getBoard({ projectId })).board)).toBe(expected === "confirmed");
  });

  it("preserva o vínculo do #15 e os cards na leitura normal quando outro quadro falha", async () => {
    const { client, board, boards } = fixture({ projectsErrors: [repositoryError(1)] });
    board.number = 15;
    boards.push({ id: "PVT_OTHER", number: 16, title: "Outro quadro", repositories: [] });
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.association).toBe("confirmed");
    expect(result.matchingBoards[0]).toMatchObject({ number: 15, association: "confirmed" });
    expect(result.errors).toEqual([expect.objectContaining({ boardId: "PVT_OTHER", boardNumber: 16, code: "FORBIDDEN" })]);
    await expect(client.ensureBoard({ projectId })).resolves.toMatchObject({ action: "already_linked", boardNumber: 15 });
    const reading = await client.getBoard({ projectId });
    expect(reading.boards.map(entry => entry.number)).toEqual([15]);
    expect(reading.board.items.map(item => item.id)).toEqual(["ITEM_1"]);
  });

  it("preserva a página parcial do #15 e classifica sua associação como indeterminada", async () => {
    const { client, board, calls } = fixture({ projectsErrors: [repositoryError(0)] });
    board.number = 15;
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.association).toBe("indeterminate");
    expect(result.matchingBoards[0]).toMatchObject({
      number: 15, repositories: [target.nameWithOwner], association: "indeterminate", repositoriesComplete: false
    });
    expect(result.errors).toEqual([expect.objectContaining({ boardNumber: 15, code: "FORBIDDEN" })]);
    await expect(client.ensureBoard({ projectId })).resolves.toMatchObject({ action: "indeterminate" });
    await expect(client.getBoard({ projectId, boardId: board.id })).rejects.toMatchObject({ code: "KANBAN_ASSOCIATION_INDETERMINATE" });
    expect(calls.some(call => call.init.body?.includes("mutation"))).toBe(false);
  });

  it.each([null, "repos-2"])("trata o cursor inválido ou repetido %s como leitura incompleta", async endCursor => {
    const { client, calls } = fixture({
      repositoryPage: (_, after) => ({ nodes: [], pageInfo: after ? { hasNextPage: true, endCursor } : nextPage })
    });
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.association).toBe("indeterminate");
    expect(result.errors).toEqual([expect.objectContaining({ code: "KANBAN_REPOSITORIES_PAGE_LIMIT" })]);
    expect(calls.filter(call => call.init.body?.includes("repositories(first:100,after:$after)"))).toHaveLength(1);
  });

  it("preserva a primeira página e interrompe a leitura no limite de repositórios", async () => {
    const { client, calls } = fixture({
      repositoryPage: (_, after) => ({
        nodes: after ? [] : [target],
        pageInfo: { hasNextPage: true, endCursor: String(Number(after) + 1) }
      })
    });
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.matchingBoards[0]).toMatchObject({
      repositories: [target.nameWithOwner], association: "indeterminate"
    });
    expect(calls.filter(call => call.init.body?.includes("repositories(first:100,after:$after)"))).toHaveLength(19);
  });

  it("trata a lista de Projects incompleta como indeterminada e bloqueia criação de duplicata", async () => {
    const { client, calls } = fixture({ title: "Outro quadro", repositories: [], projectsPageInfo: { hasNextPage: true, endCursor: null } });
    const result = await client.diagnoseProjectLink({ projectId });
    expect(result.projects).toMatchObject({ readable: true, complete: false });
    expect(result.association).toBe("indeterminate");
    await expect(client.ensureBoard({ projectId })).resolves.toMatchObject({ action: "indeterminate" });
    await expect(client.getBoard({ projectId })).resolves.toMatchObject({ association: "indeterminate", boards: [] });
    expect(calls.some(call => call.init.body?.includes("mutation"))).toBe(false);
  });
});


describe("Seleção de projeto sem informar o ID do quadro", () => {
  it("troca os cartões entre projetos homônimos e volta sem misturar quadros", async () => {
    const first = "PVT_kwHOA";
    const second = "PVT_OUTRO";
    const item = (id, repository) => ({ id, kind: "issue", number: 1,
      title: id, url: `https://github.com/mmcromero/${repository}/issues/1`,
      state: "OPEN", columnId: "todo" });
    const { client, boards, calls } = fixture({
      title: "Kanban",
      extraProjects: [{ id: "outro", name: "Outro projeto",
        repositories: [{ fullName: "mmcromero/outro", nodeId: "REPO_OTHER" }] }],
      itemsByBoard: new Map([[first, [item("A", "portal-governanca")]],
                             [second, [item("B", "outro")]]]),
    });
    boards.push({ id: second, number: 8, title: "Kanban",
      url: "https://github.com/users/mmcromero/projects/8",
      repositories: ["mmcromero/outro"] });

    for (const [projectId, expectedBoard, expectedCard] of [
      ["portal-governanca", first, "A"], ["outro", second, "B"], ["portal-governanca", first, "A"],
    ]) {
      const result = await client.getBoard({ projectId });
      expect(result.projectId).toBe(projectId);
      expect(result.boards.map(board => board.id)).toEqual([expectedBoard]);
      expect(result.board.board.id).toBe(expectedBoard);
      expect(result.board.items.map(card => card.id)).toEqual([expectedCard]);
    }
    await expect(client.getBoard({ projectId: "portal-governanca", boardId: second }))
      .rejects.toMatchObject({ code: "KANBAN_BOARD_NOT_LINKED" });
    const queries = calls.filter(call => call.url.endsWith("/graphql")).map(call => JSON.parse(call.init.body));
    expect(queries.filter(({query}) => query.includes("items(first:100")).map(({variables}) => variables.id))
      .toEqual([first, second, first]);
    expect(queries.every(({query}) => !query.includes("mutation"))).toBe(true);
  });

  it("retorna opções quando um repositório tem dois quadros vinculados", async () => {
    const { client, boards, calls } = fixture();
    boards.push({ id: "PVT_ALTERNATIVO", number: 8, title: "Outro quadro",
      url: "https://github.com/users/mmcromero/projects/8", repositories: ["mmcromero/portal-governanca"] });

    const result = await client.getBoard({ projectId: "portal-governanca" });
    expect(result.boards.map(board => board.id)).toEqual(["PVT_kwHOA", "PVT_ALTERNATIVO"]);
    expect(result.board).toBeNull();
    expect(calls.some(call => call.init.body?.includes("items(first:100"))).toBe(false);
  });
});
