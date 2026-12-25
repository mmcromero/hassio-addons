const byId = (id) => document.getElementById(id);

const state = {
  items: [],
  nextCursor: null,
  filters: {},
  authorized: false,
};

function show(element, visible) {
  element.hidden = !visible;
}

function setConnection(message, status) {
  const element = byId("connection");
  element.textContent = message;
  element.dataset.state = status || "";
}

function formatBytes(value) {
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  return (value / (1024 * 1024)).toFixed(2) + " MB";
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("pt-BR");
}

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

async function requestJson(url) {
  const response = await fetch(url, {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Accept": "application/json" },
  });
  let payload = {};
  try { payload = await response.json(); } catch (_) {}
  if (!response.ok) {
    const error = new Error(payload.error || "request_failed");
    error.status = response.status;
    throw error;
  }
  return payload;
}

async function initialize() {
  try {
    const identity = await requestJson("api/whoami");
    if (!identity.admin_allowlist_configured) {
      byId("setup-message").textContent =
        "A lista de administradores ainda não foi configurada. Seu ID do Home Assistant está abaixo.";
      byId("user-id").textContent = identity.user_id;
      show(byId("setup"), true);
      setConnection("Configuração necessária", "error");
      return;
    }
    if (!identity.authorized) {
      show(byId("access-denied"), true);
      setConnection("Acesso restrito", "error");
      return;
    }
    state.authorized = true;
    show(byId("workspace"), true);
    await refreshHealth();
    await loadCatalog(false);
  } catch (error) {
    setConnection("Central indisponível", "error");
    show(byId("global-error"), true);
    byId("global-error-message").textContent =
      "Não foi possível validar o acesso ou consultar a origem: " + error.message;
  }
}

async function refreshHealth() {
  try {
    await requestJson("api/health");
    setConnection("Origem disponível", "ok");
  } catch (error) {
    setConnection("Origem indisponível", "error");
    throw error;
  }
}

function readFilters() {
  const filters = {};
  const project = byId("project").value.trim();
  if (project) {
    if (project.includes("/")) filters.repository_full_name = project;
    else filters.project_alias = project;
  }
  const textFields = [
    ["branch", "branch"],
    ["commit", "commit"],
    ["job_id", "job-id"],
    ["name", "name"],
    ["recipe", "recipe"],
  ];
  for (const [key, id] of textFields) {
    const value = byId(id).value.trim();
    if (value) filters[key] = value;
  }
  const from = byId("from").value;
  const to = byId("to").value;
  if (from) filters.from = new Date(from + "T00:00:00.000Z").toISOString();
  if (to) filters.to = new Date(to + "T23:59:59.999Z").toISOString();
  return filters;
}

function buildQuery(filters, cursor) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) params.set(key, value);
  params.set("limit", "50");
  if (cursor) params.set("cursor", cursor);
  return params.toString();
}

async function loadCatalog(append) {
  const error = byId("error");
  show(error, false);
  byId("catalog-count").textContent = "Carregando catálogo…";
  byId("load-more").disabled = true;

  const cursor = append ? state.nextCursor : null;
  const filters = append ? state.filters : readFilters();
  try {
    const result = await requestJson("api/artifacts?" + buildQuery(filters, cursor));
    state.filters = filters;
    state.nextCursor = result.next_cursor;
    state.items = append ? state.items.concat(result.items) : result.items;
    renderItems();
  } catch (failure) {
    show(error, true);
    error.textContent = failure.status === 503
      ? "A origem está indisponível ou ainda não foi configurada."
      : "Falha ao carregar o catálogo: " + failure.message;
    byId("catalog-count").textContent = "Catálogo indisponível";
  } finally {
    byId("load-more").disabled = false;
  }
}

function filteredItems() {
  const query = byId("search").value.trim().toLocaleLowerCase("pt-BR");
  if (!query) return state.items;
  return state.items.filter((item) => [
    item.name,
    item.project_alias,
    item.repository_full_name,
    item.commit,
    item.job_id,
    item.recipe,
    item.branch,
  ].filter(Boolean).join(" ").toLocaleLowerCase("pt-BR").includes(query));
}

function addMetadata(parent, label, value, code = false) {
  const item = makeElement("div", "metadata-item");
  item.append(makeElement("span", "", label));
  item.append(makeElement(code ? "code" : "strong", "", value || "—"));
  parent.append(item);
}

function renderItems() {
  const root = byId("items");
  root.replaceChildren();
  const items = filteredItems();
  byId("catalog-count").textContent =
    items.length + (items.length === 1 ? " artefato nesta página" : " artefatos nesta página");

  for (const item of items) {
    const card = makeElement("article", "artifact-card");
    const titleRow = makeElement("div", "artifact-title-row");
    titleRow.append(makeElement("h3", "", item.name));
    titleRow.append(makeElement("span", "state-pill", "Concluído"));
    card.append(titleRow);

    const metadata = makeElement("div", "metadata-grid");
    addMetadata(metadata, "Projeto", item.project_alias || item.repository_full_name);
    addMetadata(metadata, "Branch", item.branch);
    addMetadata(metadata, "Receita", item.recipe);
    addMetadata(metadata, "Job", item.job_id, true);
    addMetadata(metadata, "Commit", item.commit.slice(0, 12), true);
    addMetadata(metadata, "Tamanho", formatBytes(item.size));
    addMetadata(metadata, "Concluído em", formatDate(item.finished_at));
    addMetadata(metadata, "Limpeza verificada", item.cleanup_verified === null ? "Não informado" : (item.cleanup_verified ? "Sim" : "Não"));
    card.append(metadata);

    const hashRow = makeElement("div", "hash-row");
    hashRow.append(makeElement("code", "", item.sha256));
    const copy = makeElement("button", "button secondary", "Copiar SHA-256");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(item.sha256);
        copy.textContent = "Copiado";
      } catch (_) {
        copy.textContent = "Falha ao copiar";
      }
    });
    hashRow.append(copy);
    card.append(hashRow);

    const actions = makeElement("div", "card-actions");
    const download = makeElement("a", "button primary", "Baixar arquivo");
    download.href = "api/artifacts/" + encodeURIComponent(item.job_id) + "/" +
      encodeURIComponent(item.artifact_id) + "/download";
    download.setAttribute("download", item.name);
    actions.append(download);
    card.append(actions);
    root.append(card);
  }

  show(byId("empty"), items.length === 0);
  show(byId("load-more"), Boolean(state.nextCursor));
}

byId("filter-form").addEventListener("submit", (event) => {
  event.preventDefault();
  loadCatalog(false);
});
byId("clear-filters").addEventListener("click", () => {
  for (const id of ["search", "project", "branch", "commit", "job-id", "name", "recipe", "from", "to"]) {
    byId(id).value = "";
  }
  loadCatalog(false);
});
byId("search").addEventListener("input", renderItems);
byId("refresh").addEventListener("click", async () => {
  try {
    await refreshHealth();
    await loadCatalog(false);
  } catch (error) {
    show(byId("error"), true);
    byId("error").textContent = "Falha ao atualizar: " + error.message;
  }
});
byId("load-more").addEventListener("click", () => loadCatalog(true));
byId("copy-user-id").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(byId("user-id").textContent);
    byId("copy-user-id").textContent = "Copiado";
  } catch (_) {
    byId("copy-user-id").textContent = "Falha ao copiar";
  }
});

initialize();
