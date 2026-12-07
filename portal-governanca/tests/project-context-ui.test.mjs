import {describe,expect,it} from "vitest";
import fs from "node:fs";

const main=fs.readFileSync(new URL("../src/main.ts",import.meta.url),"utf8");
const api=fs.readFileSync(new URL("../src/api/client.ts",import.meta.url),"utf8");
const chatLink=fs.readFileSync(new URL("../src/project-chat-link.ts",import.meta.url),"utf8");
const server=fs.readFileSync(new URL("../server/index.mjs",import.meta.url),"utf8");
const kanban=fs.readFileSync(new URL("../src/project-kanban.ts",import.meta.url),"utf8");
const styles=fs.readFileSync(new URL("../src/styles.css",import.meta.url),"utf8");
const kanbanCss=fs.readFileSync(new URL("../src/project-kanban.css",import.meta.url),"utf8");

describe("central de projeto e contexto universal",()=>{
 it("não repete os repositórios de origem na Visão geral",()=>{
  const overview=main.slice(main.indexOf("function overview()"),main.indexOf("function missionStatusInfo"));
  expect(overview).toContain("Projetos acompanhados");
  expect(overview).toContain("Repositórios consultados");
  expect(overview).toContain("currentProjects.map(projectCard)");
  expect(overview).not.toContain("Repositórios de origem");
  expect(overview).not.toContain("Resumo da última leitura, sem executar workflows.");
  expect(overview).not.toContain("repoMarkup(");
  expect(main).toContain("function repoMarkup(");
 });

 it("mantém apenas operações globais no menu principal",()=>{
  const nav=main.slice(main.indexOf("const nav:"),main.indexOf("const app ="));
  expect(nav).toContain("Visão geral");
  expect(nav).toContain("Portfólio");
  expect(nav).toContain("Missões");
  expect(nav).toContain("Automações");
  expect(nav).toContain("Ambientes");
  expect(nav).not.toContain("Homologações");
  expect(nav).not.toContain("Evidências");
  expect(nav).not.toContain("Decisões e histórico");
  expect(nav).not.toContain("Cadastrar projeto");
 });
 it("preserva contexto na URL e oferece seletor universal",()=>{
  expect(main).toContain("projectContextSelector()");
  expect(main).toContain("data-project-context");
  expect(main).toContain("syncRoute()");
  expect(main).toContain("parsePortalHash");
  expect(main).toContain("data-project-section");
 });
 it("agrupa homologações, evidências e decisões dentro da central do projeto",()=>{
  expect(main).toContain("recordsPage('homologation',p.id)");
  expect(main).toContain("recordsPage('evidence',p.id)");
  expect(main).toContain("recordsPage('decision',p.id)");
  expect(main).toContain("value=\"' + esc(projectId) + '\"");
 });
 it("mantém atalho direto ao GitHub no card do projeto",()=>{
  expect(main).toContain("Abrir GitHub ↗");
  expect(main).toContain("repoFor(p.repositories[0].fullName)?.htmlUrl");
 });
 it("permite consultar registros e missões por projeto no cliente e no BFF",()=>{
  expect(api).toContain('getPortalRecords(projectId?:string)');
  expect(api).toContain('getMissions(projectId?:string)');
  expect(server).toContain('ledger.list({projectId})');
  expect(server).toContain('ledger.listMissions({projectId,limit:100})');
 });
 it("preserva o contexto ao voltar à Visão geral e recarrega a central ao trocar de projeto",()=>{
  expect(main).toContain("projectId: view === 'register' ? null : contextProjectId");
  expect(main).not.toContain("if (view === 'overview') { contextProjectId = null");
  expect(main).toContain("if (projectSection === 'agents') void loadAgentEvents(selected.id)");
  expect(main).toContain("if (projectSection === 'environments') void loadSupervisor(false)");
  expect(main).toContain("Nenhum app do Home Assistant está vinculado a este projeto.");
  expect(main).toContain("if (projectSection === 'resources') { void loadSupervisor(false); void loadN8n(false); }");
  expect(main).toContain("if (['homologation','evidence','decisions'].includes(projectSection)) void loadRecords(selected.id)");
 });
 it("protege consultas contextuais contra respostas antigas fora de ordem",()=>{
  expect(main).toContain("let ledgerRequestVersion = 0");
  expect(main).toContain("if (requestVersion === ledgerRequestVersion) ledgerSnapshot = result");
  expect(main).toContain("let missionsRequestVersion = 0");
  expect(main).toContain("if (requestVersion === missionsRequestVersion) missionsSnapshot = result");
  expect(main).toContain("let agentRequestVersion = 0");
  expect(main).toContain("if (requestVersion === agentRequestVersion) agentSnapshot = result");
 });
 it("exibe recursos externos com estado e proveniência sem afirmar atividade atual",()=>{
  const resources=fs.readFileSync(new URL("../src/data/project-resources.ts",import.meta.url),"utf8");
  expect(resources).toContain("artesao-digital-cloudflare-tunnel");
  expect(resources).toContain("forja-01-artesao");
  expect(resources).toContain("last_observed_active");
  expect(resources).toContain("requer revalidação direta");
  expect(main).toContain("GitHub Codespaces");
  expect(main).toContain("runnerProjectId(p.id)");
  expect(main).toContain("projectIdsMatch(m.projectId, projectId)");
 });
 it("monta a Central registrada na aba do projeto sem acionar a UI legada",()=>{
  expect(main).toContain('view==="projects"&&selected&&projectSection==="kanban"');
  expect(main).toContain("data-project-kanban");
  expect(main).toContain("mountTools(kanbanRoot,'central-kanban',()=>{},kanbanScope)");
  expect(main).not.toContain("mountProjectKanban(");
  expect(server).toContain("/api/v1/kanban");
  expect(server).toContain("createProjectKanbanClient");
 });
 it("não oferece a coluna atual como destino ao mover um card",()=>{
  expect(kanban).toContain("filter(column => column.id !== item?.columnId)");
  expect(kanban).toContain("Não há outra coluna disponível para este card.");
  expect(kanban).toContain("state.busy || !targetColumns.length");
 });

 it("preserva o helper compartilhado da marca visual dos projetos",()=>{
  const logo=main.slice(main.indexOf("function projectLogoMarkup("),main.indexOf("function projectChatUrl("));
  expect(logo).toContain("const marks: Record<string");
  expect(logo).toContain("project-logo ");
  expect(logo).toContain("tone-");
  expect(main).toContain("projectLogoMarkup(p)");
  expect(main).toContain("projectLogoMarkup(p,true)");
 });
 it("oferece Iniciar conversa dentro da Central usando exatamente o mesmo construtor dos cards",()=>{
  const card=main.slice(main.indexOf("function projectCard(p: Project)"),main.indexOf("function timelineDate"));
  const detail=main.slice(main.indexOf("function projectDetail(p: Project)"),main.indexOf("function integrationsPanel"));
  const shared=main.slice(main.indexOf("function projectChatUrl("),main.indexOf("function projectCard(p: Project)"));
  expect(shared).toContain("buildProjectChatUrl(");
  expect(card).toContain('data-project-chat');
  expect(detail).toContain('data-project-chat');
  expect(card).toContain('data-project-id="');
  expect(detail).toContain('data-project-id="');
  expect(main).toContain("getProjectOpenIssues(projectId)");
  expect(main).toContain("tab.location.replace(chatUrl)");
  expect(main).toContain("Consultando Issues abertas…");
  expect(chatLink).toContain("NÃO escolha automaticamente");
  expect(server).toContain('/api/v1/projects/open-issues');
  expect(server).toContain("github.getProjectOpenIssues");
 });
 it("posiciona Iniciar conversa imediatamente ao lado do título do projeto",()=>{
  const detail=main.slice(main.indexOf("function projectDetail(p: Project)"),main.indexOf("function integrationsPanel"));
  expect(detail).toContain('class="project-intro-title-row"><h2>');
  expect(detail).toContain('<ds-button variant="primary" size="lg" class="project-chat-action" data-project-chat');
  expect(styles).toContain(".project-intro-title-row{display:flex;align-items:center;gap:.8rem");
  expect(styles).toContain(".project-chat-action{display:inline-block;margin-left:.4rem;flex:none}");
  expect(styles).not.toContain(".project-chat-action{width:100%;margin:.35rem 0 0}");
 });
 it("mantém o seletor universal abaixo do título em todas as rotas",()=>{
  expect(main).toContain("</h1>' + projectContextSelector() + '</div><div class=");
  expect(main).not.toContain("projectFocused ? projectContextSelector()");
  expect(main).not.toContain("projectFocused ? '' : projectContextSelector()");
  expect(styles).toContain(".page-title .project-context select");
  expect(styles).not.toContain(".top-actions .project-context");
  expect(styles).not.toContain(".workspace > header.topbar.project-focused");
 });
 it("agrupa o título do quadro e os controles na mesma barra",()=>{
  expect(kanban).toContain('class="pk-board-toolbar"');
  expect(kanban).toContain('class="pk-board-heading"');
  expect(kanban).toContain('class="pk-toolbar"');
  expect(kanban).not.toContain('class="pk-header"');
  expect(kanban).toContain(">Colunas</button>");
  expect(kanban).toContain(">Atualizar</button>");
  expect(kanban).toContain(">+ Novo card</button>");
 });
 it("mantém colunas altas com rolagem vertical interna e quadro horizontal no mobile",()=>{
  expect(kanbanCss).toContain(".pk-lane{height:min(76vh,42rem)");
  expect(kanbanCss).toContain(".pk-lane-stack{min-height:0;flex:1 1 auto;overflow-y:auto");
  expect(kanbanCss).toContain(".pk-board-scroll{min-width:0;overflow-x:auto");
  expect(kanbanCss).toContain("-webkit-overflow-scrolling:touch");
  expect(kanbanCss).toContain(".pk-lane{height:min(74dvh,40rem)");
  expect(kanbanCss).toContain("flex-basis:16.5rem;width:16.5rem;min-width:16.5rem");
 });
 it("não mostra evidência de build do Portal dentro de outros projetos",()=>{
  expect(main).toContain("projectId === 'portal-governanca' ? buildEvidencePanel()");
 });
});


describe("Kanban — interação otimista e confirmação remota", () => {
  it("mostra o card na posição de destino antes da confirmação", () => {
    expect(kanban).toContain("const snapshot = board.items.map(entry => ({ ...entry }))");
    expect(kanban).toContain("board.items = remaining");
    expect(kanban).toContain("state.pendingItemId = item.id");
    expect(kanban).toContain("Aguardando confirmação do GitHub");
    expect(kanban).toContain("Aguardando confirmação");
    expect(kanban).toContain('class="pk-card ' + "' + (state.pendingItemId === item.id ? \"is-pending\" : \"\")");
  });
  it("bloqueia novos movimentos e reordenações enquanto há gravação pendente", () => {
    expect(kanban).toContain("if (!card || state!.busy)");
    expect(kanban).toContain("state!.busy || !state!.board");
    expect(kanban).toContain("if (!state.board || state.busy) return");
    expect(kanban).toContain("state.busy = true; state.pendingItemId");
  });
  it("restaura snapshot após falha e mantém o feedback depois da releitura", () => {
    expect(kanban).toContain("board.items = snapshot");
    expect(kanban).toContain("Movimentação não confirmada; posição anterior restaurada.");
    expect(kanban).toContain("Reordenação não confirmada; posição anterior restaurada.");
    expect(kanban).toContain("const operationError = state.error, operationMessage = state.message");
    expect(kanban).toContain("if (!state.error && operationError)");
  });
  it("preserva a posição relativa ao card-alvo e a inserção no fim da coluna", () => {
    expect(kanban).toContain("previousItemIdForDrop(state!.board.items, itemId, anchor.id, anchor.columnId)");
    expect(kanban).toContain("lastItemIdInColumn(state!.board.items, itemId, columnId)");
    expect(kanban).toContain("void move(root, state!, anchor.columnId, afterItemId, true)");
    expect(kanban).toContain("void move(root, state!, columnId, afterItemId, true)");
  });
  it("mantém o diálogo Mover conectado ao mesmo fluxo de gravação", () => {
    expect(kanban).toContain('if (kind === "move") void move(root, state!, String(data.get("column") || ""))');
    expect(kanban).toContain("Gravar no GitHub");
  });
  it("não cria quadro e oferece acesso ao Projects do repositório quando não encontra um existente", () => {
    expect(kanban).toContain('state.setup.action === "needs_link"');
    expect(kanban).toContain("Nenhum quadro existente foi localizado.");
    expect(kanban).toContain("O Portal não cria quadros automaticamente.");
    expect(server).not.toContain("createProjectV2");
    expect(kanban).toContain("state.setup?.repositoryProjectsUrl");
    expect(kanban).not.toContain("created_unlinked");
  });

 it("usa resumos locais no portfólio e coleta histórico GitHub somente ao abrir um projeto",()=>{
  expect(main).toContain("loadProjectCardSummaries");
  expect(main).toContain("getProjectPortfolioSummaries");
  expect(main).not.toContain("loadProjectTimelineCards");
  expect(main).toContain("Abra o projeto para carregar o histórico");
  expect(main).toContain("collectProjectTimeline(projectId,force)");
  expect(server).toContain('pathname==="/api/v1/portfolio/summaries"');
  expect(server).toContain("ledger.appendMany(collected.events.map");
 });
});


describe("Iniciar conversa com consulta atual de Issues",()=>{
 it("consulta Issues no clique e só navega a aba temporária depois da resposta",()=>{
  expect(main).toContain("getProjectOpenIssues(projectId)");
  expect(main).toContain("window.open('about:blank', '_blank')");
  expect(main).toContain("tab.location.replace(chatUrl)");
  expect(main).toContain("setAttribute('loading', '')");
  expect(main).toContain("data-project-chat");
  expect(main).toContain("issueLookup.checkedAt");
  expect(main).not.toContain("latestIssue: repository?.latestIssue ?? null");
  expect(api).toContain("getProjectOpenIssues(projectId:string)");
  expect(server).toContain('pathname==="/api/v1/projects/open-issues"');
  expect(server).toContain("github.getProjectOpenIssues(project.repositories.slice(0,12))");
  expect(styles).toContain(".project-chat-feedback");
  expect(styles).toContain("a.project-chat-link");
  expect(chatLink).toContain("NÃO escolha automaticamente");
 });
 it("mantém a mesma ação atualizada nos cards e na Central do Projeto",()=>{
  const card=main.slice(main.indexOf("function projectCard"),main.indexOf("function timelineDate"));
  const detail=main.slice(main.indexOf("function projectDetail"),main.indexOf("function integrationsPanel"));
  expect(card).toContain('data-project-chat');
  expect(detail).toContain('data-project-chat');
  expect(card).not.toContain("const chatUrl");
  expect(detail).not.toContain("const chatUrl");
  expect(main).toContain("Nenhuma conversa foi aberta");
  expect(main).toContain("O navegador bloqueou a nova aba");
 });
});
