// Orientação de emissão de credenciais (CREDENTIAL-ISSUANCE-001).
//
// Este módulo é a única fonte da lógica de emissão: constrói o link oficial
// de criação no fornecedor, os passos manuais e o resumo de conta,
// permissões e validade a partir dos campos EXISTENTES do registro
// (name, account, scope, purpose, notes). Nenhum acesso a rede, nenhum
// segredo: a emissão continua sendo confirmada pelo proprietário no
// fornecedor, e o valor é colado diretamente no campo protegido da Central.
//
// Regras:
// - Fornecedor desconhecido ou formato desconhecido: sem orientação, sem
//   link; o cadastro segue normalmente.
// - Escopos e permissões seguem gramática ancorada positiva: somente uma
//   declaração positiva COMPLETA conta como concessão. Classic: a frase
//   inteira que contém "scopes" precisa corresponder exatamente a
//   "Somente os scopes repo e project" (ou às combinações explicitamente
//   suportadas: somente repo, somente project, ambos em qualquer ordem);
//   qualquer outra expressão vira orientação manual, sem inferência.
//   Não há lista de negações — nada fora da gramática é aceito.
//   Fine-grained igualmente: somente cláusulas completas
//   "Permissão: read-only" (Actions, Contents, Issues, Pull requests) e
//   a cláusula inequívoca "All repositories" contam; outros textos,
//   manual. Níveis write/admin nunca são pré-preenchidos.
// - A seleção de repositórios não tem parâmetro de URL e permanece manual.
// - A validade é derivada de "Validade solicitada: N dias" nas observações
//   (1 a 366 dias, conforme a documentação oficial); sem essa informação,
//   nenhum valor é inventado e a validade vira passo manual.
// - Um registro pode trazer issuanceUrl/issuanceSteps (override opcional).
//   O override é apenas validado (host/caminho/parâmetros/segredo): a URL
//   de emissão exibida é SEMPRE a canônica derivada dos dados autorizados
//   do registro. Um override integralmente equivalente não altera nada;
//   qualquer outro override válido é ignorado com fallback canônico — um
//   subconjunto nunca é retornado, porque o GitHub aplicaria defaults
//   (ex.: validade) não indicados no resumo. Os passos exibidos são
//   sempre os canônicos; passos livres nunca substituem a orientação
//   autorizada. Níveis write/admin nunca são aceitos em URL de emissão.
// - Texto livre nunca é interpretado como autorização: somente
//   declarações positivas completas, ancoradas, contam como concessão;
//   qualquer outra expressão vira orientação manual, sem scopes ou
//   permissões inferidos.
//
// Documentação oficial verificada (06/12/2026):
// https://docs.github.com/pt/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens
// - Endpoint fine-grained: https://github.com/settings/personal-access-tokens/new
// - Parâmetros: name (<=40 caracteres), description (<=1024), target_name
//   (slug do usuário/organização), expires_in (inteiro 1..366 ou "none";
//   padrão 30 dias quando omitido) e um parâmetro por permissão com nível
//   read/write/admin (nem toda permissão aceita todos os níveis).
// - actions/contents/issues/pull_requests aceitam read e write;
//   metadata aceita somente read e é incluído automaticamente pelo GitHub
//   (o exemplo oficial não o envia como parâmetro).
// - Não existe parâmetro para seleção de repositórios.
// - Classic PAT: a documentação oficial não define parâmetros de
//   pré-preenchimento para https://github.com/settings/tokens/new; por
//   isso o Classic usa somente link + instruções manuais (Note, Expiration
//   e scopes repo/project).

export const ISSUANCE_MAX_URL_LENGTH = 500;
export const ISSUANCE_MAX_STEPS = 10;
export const ISSUANCE_MAX_STEP_LENGTH = 300;

export const GITHUB_DOCS_URL =
  "https://docs.github.com/pt/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens";

const GITHUB_HOST = "github.com";
const GITHUB_FINE_GRAINED_PATH = "/settings/personal-access-tokens/new";
const GITHUB_CLASSIC_PATH = "/settings/tokens/new";
const GITHUB_FINE_GRAINED_PARAMS = new Set([
  "name",
  "description",
  "target_name",
  "expires_in",
  "actions",
  "contents",
  "issues",
  "pull_requests",
  "metadata",
]);
const GITHUB_SLUG_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;

// Registro extensível por fornecedor. Um novo fornecedor exige a adição
// aqui do host oficial verificado, dos caminhos de emissão conhecidos e da
// allowlist de parâmetros de consulta — nunca aceitar um host arbitrário
// vindo de um registro.
const PROVIDER_REGISTRY = {
  github: {
    host: GITHUB_HOST,
    paths: [GITHUB_FINE_GRAINED_PATH, GITHUB_CLASSIC_PATH],
    queryParams: GITHUB_FINE_GRAINED_PARAMS,
  },
};

const SECRET_LIKE_PARAM = /token|secret|password|passwd|pwd|auth|bearer|credential|api[_-]?key|private/i;
const SECRET_URL_PATTERNS = [
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/i,
  /\bBearer\s+[A-Za-z0-9._~+/=-]{16,}/i,
  /\bgh[pousr]_[A-Za-z0-9]{20,}\b/i,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/i,
  /\bsk-[A-Za-z0-9]{20,}\b/i,
  /\bxox[baprs]-[A-Za-z0-9-]{10,}\b/i,
  /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/i,
  /\bAIza[0-9A-Za-z_-]{35}\b/,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/,
];

function failIssuance(message) {
  throw Object.assign(new Error(message), { status: 400, code: "INVALID_ISSUANCE_URL" });
}

function normalizeProvider(provider) {
  return String(provider || "").trim().toLowerCase();
}

function text(value) {
  return String(value || "").trim();
}

// "Validade solicitada: 90 dias" nas observações -> 90. Sem essa frase, null.
function parseRequestedDays(notes) {
  const match = /validade solicitada:\s*(\d{1,3})\s*dias/i.exec(text(notes));
  if (!match) return null;
  const days = Number.parseInt(match[1], 10);
  return Number.isInteger(days) && days >= 1 && days <= 366 ? days : null;
}

// Permissões de leitura por gramática ancorada: a cláusula inteira
// precisa corresponder exatamente a "Permissão: read-only" (ou "read" /
// "somente leitura"). Somente os quatro parâmetros documentados são
// derivados; qualquer outro nível (ex.: write) NÃO é pré-preenchido e
// vira instrução manual. Texto ao redor da cláusula ("Avaliar Actions:
// read-only", "Sem Actions: read-only") não concede nada.
const READ_PERMISSION_PATTERNS = [
  ["actions", /^\s*actions?\s*:\s*(?:read-only|read|somente leitura)\s*$/i],
  ["contents", /^\s*contents?\s*:\s*(?:read-only|read|somente leitura)\s*$/i],
  ["issues", /^\s*issues?\s*:\s*(?:read-only|read|somente leitura)\s*$/i],
  ["pull_requests", /^\s*pull\s+requests?\s*:\s*(?:read-only|read|somente leitura)\s*$/i],
];
const PERMISSION_LABELS = {
  actions: "Actions",
  contents: "Contents",
  issues: "Issues",
  pull_requests: "Pull requests",
};

function parseReadPermissions(scope) {
  // Avaliação por cláusula (";" "," "." ou " e "): somente a cláusula
  // inteira que corresponde exatamente ao padrão ancorado concede a
  // permissão. Não há enumeração de negações: qualquer texto fora da
  // gramática ("Sem Contents: read-only", "Avaliar Actions: read-only")
  // simplesmente não casa e vira instrução manual.
  const clauses = text(scope).split(/[.;\n,;]|\s+e\s+/i);
  const found = new Set();
  for (const clause of clauses) {
    for (const [name, pattern] of READ_PERMISSION_PATTERNS) {
      if (pattern.test(clause)) found.add(name);
    }
  }
  return READ_PERMISSION_PATTERNS.map(([name]) => name).filter((name) => found.has(name));
}

// "All repositories" só é afirmado quando uma cláusula inteira do
// escopo corresponde exatamente à expressão ("All repositories"). Texto
// ao redor ("Sem All repositories", "All repositories: não",
// "Acesso: All repositories") não afirma o modo; a seleção vira manual.
const ALL_REPOSITORIES_CLAUSE = /^\s*all repositories\s*$/i;
function mentionsAllRepositories(scope) {
  return text(scope)
    .split(/[.;\n,;]|\s+e\s+/i)
    .some((clause) => ALL_REPOSITORIES_CLAUSE.test(clause));
}

function hasWriteLevel(scope) {
  return /\b(?:actions?|contents?|issues?|pull\s+requests?)\s*:\s*write\b/i.test(text(scope));
}

// Valida um URL de emissão de override. Devolve o URL (aparado) quando
// válido; lança INVALID_ISSUANCE_URL quando inválido. Não acessa a rede.
export function validateIssuanceUrl(value, provider) {
  if (typeof value !== "string") failIssuance("Link de emissão inválido.");
  const url = value.trim();
  if (!url) failIssuance("Link de emissão inválido.");
  if (url.length > ISSUANCE_MAX_URL_LENGTH) failIssuance("O link de emissão excede o limite permitido.");
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    failIssuance("Link de emissão inválido.");
  }
  if (parsed.protocol !== "https:") failIssuance("O link de emissão deve ser HTTPS.");
  if (parsed.port) failIssuance("O link de emissão não pode usar porta não padrão.");
  if (parsed.username || parsed.password) failIssuance("O link de emissão não pode conter usuário ou senha.");
  if (parsed.hash) failIssuance("O link de emissão não pode conter fragmento.");
  if (SECRET_URL_PATTERNS.some((pattern) => pattern.test(url)))
    failIssuance("O link de emissão parece conter um segredo.");
  const registry = PROVIDER_REGISTRY[normalizeProvider(provider)];
  if (!registry) failIssuance("Fornecedor sem endereço de emissão verificado.");
  if (parsed.hostname.toLowerCase() !== registry.host)
    failIssuance("O link de emissão não aponta para o endereço oficial do fornecedor.");
  if (!registry.paths.includes(parsed.pathname))
    failIssuance("O link de emissão não aponta para uma página de emissão conhecida do fornecedor.");
  // Classic não tem pré-preenchimento documentado: só o link, sem query.
  if (parsed.pathname === GITHUB_CLASSIC_PATH && [...parsed.searchParams.keys()].length > 0)
    failIssuance("O link de emissão Classic não aceita parâmetros de pré-preenchimento.");
  for (const name of parsed.searchParams.keys()) {
    if (!registry.queryParams.has(name)) failIssuance("Parâmetro não permitido no link de emissão: " + name + ".");
    if (SECRET_LIKE_PARAM.test(name)) failIssuance("Parâmetro com aparência de segredo no link de emissão.");
    if (parsed.searchParams.getAll(name).length > 1)
      failIssuance("Parâmetro duplicado no link de emissão: " + name + ".");
  }
  for (const [name, paramValue] of parsed.searchParams) {
    // searchParams já decodifica percent-encoding: o detector de segredo
    // precisa rodar sobre o valor decodificado, não só sobre a URL bruta
    // (um prefixo de token codificado escaparia da regex na string bruta).
    if (SECRET_URL_PATTERNS.some((pattern) => pattern.test(paramValue)))
      failIssuance("O link de emissão parece conter um segredo.");
    if (name === "name" && paramValue.length > 40) failIssuance("O nome no link de emissão excede 40 caracteres.");
    if (name === "description" && paramValue.length > 1024)
      failIssuance("A descrição no link de emissão excede 1024 caracteres.");
    if (name === "target_name" && !GITHUB_SLUG_RE.test(paramValue))
      failIssuance("O proprietário do recurso no link de emissão é inválido.");
    if (name === "expires_in" && !(paramValue === "none" || (/^[1-9][0-9]{0,2}$/.test(paramValue) && Number(paramValue) <= 366)))
      failIssuance("A validade no link de emissão deve ser de 1 a 366 dias ou none.");
    if (["actions", "contents", "issues", "pull_requests", "metadata"].includes(name)) {
      // Somente leitura é pré-preenchida: write/admin nunca entram no link;
      // exigência de escrita vira confirmação manual no formulário.
      // (metadata só aceita read e já é incluído automaticamente pelo GitHub.)
      if (paramValue !== "read")
        failIssuance("Nível de permissão inválido no link de emissão: " + name + " aceita somente read.");
    }
  }
  return url;
}

function buildFineGrainedUrl(record, requestedDays, readPermissions) {
  const params = new URLSearchParams();
  const name = text(record.name);
  if (name && name.length <= 40) params.set("name", name);
  const description = text(record.purpose);
  if (description) params.set("description", description.slice(0, 1024));
  const targetName = text(record.account);
  if (targetName && GITHUB_SLUG_RE.test(targetName)) params.set("target_name", targetName);
  if (requestedDays) params.set("expires_in", String(requestedDays));
  for (const permission of readPermissions) params.set(permission, "read");
  const query = params.toString();
  return "https://" + GITHUB_HOST + GITHUB_FINE_GRAINED_PATH + (query ? "?" + query : "");
}

function fineGrainedSteps(record, requestedDays, readPermissions, allRepositories) {
  const steps = [];
  steps.push("Abra o link Gerar credencial no GitHub (nova aba) e confira o nome, a descrição, a conta e a validade pré-preenchidos.");
  steps.push(
    allRepositories
      ? "Em Acesso ao repositório, selecione All repositories (seleção manual; o link não pré-preenche repositórios)."
      : "Em Acesso ao repositório, selecione os repositórios conforme o escopo do pedido (seleção manual; o link não pré-preenche repositórios).",
  );
  const permissionNames = readPermissions.map((name) => PERMISSION_LABELS[name]);
  steps.push(
    permissionNames.length
      ? "Em Permissões, confirme somente " +
          permissionNames.join(", ") +
          " em leitura; Metadata é incluído automaticamente; demais permissões sem acesso."
      : "Em Permissões, confirme somente as permissões do escopo do pedido em leitura; Metadata é incluído automaticamente; demais permissões sem acesso.",
  );
  if (!requestedDays)
    steps.push("Em Validade, selecione a validade solicitada (o link não pré-preencheu a validade).");
  if (hasWriteLevel(record.scope))
    steps.push("Se alguma permissão do pedido exigir escrita, confirme o nível manualmente no formulário; o link pré-preenche somente leitura.");
  steps.push("Clique em Gerar token e copie o valor exibido uma única vez.");
  steps.push("Volte à Central e cole o valor somente no campo Valor secreto.");
  return steps;
}

function classicSteps(record, requestedDays, scopes) {
  const steps = [];
  steps.push("Abra o link Gerar credencial no GitHub (nova aba).");
  steps.push("Em Observação (Note), informe " + text(record.name) + ".");
  steps.push(
    requestedDays
      ? "Em Validade (Expiration), selecione " + requestedDays + " dias a partir da emissão (validade solicitada)."
      : "Em Validade (Expiration), selecione a validade solicitada (o pedido não informa o número de dias).",
  );
  steps.push(
    scopes.length
      ? "Em scopes, marque somente " + scopes.join(" e ") + "."
      : "Em scopes, marque somente os scopes indicados no escopo do pedido.",
  );
  steps.push("Clique em Gerar token e copie o valor exibido uma única vez.");
  steps.push("Volte à Central e cole o valor somente no campo Valor secreto.");
  return steps;
}

// Scopes Classic concedidos: somente uma declaração positiva COMPLETA,
// ancorada, conta como concessão — a frase do preset "Somente os scopes
// repo e project" e as demais combinações explicitamente suportadas
// (somente repo, somente project, ambos em qualquer ordem). A frase
// inteira que contém "scopes" — ou a declaração singular "Somente o
// scope ..." — precisa corresponder exatamente à gramática; qualquer
// project", "Scopes a avaliar: repo e project", "Scopes: sem repo, com
// project", negações, parciais) vira orientação manual, sem inferência.
// Não há lista de negações: nada fora da gramática é aceito. Frases que
// usam "scope" no singular como substantivo ("O scope repo concede...")
// não são declarações e são ignoradas.
const CLASSIC_SCOPE_DECLARATION =
  /^\s*somente\s+(?:os\s+scopes?|o\s+scope)\s+(repo|project)(?:\s+e\s+(repo|project))?\s*[.!]?\s*$/i;
// Uma frase é candidata a declaração quando contém "scopes" no plural ou
// quando é, ela mesma, uma declaração singular ("Somente o scope ...").
// Frases que usam "scope" no singular como substantivo ("O scope repo
// concede...") não são declarações e são ignoradas.
const SINGULAR_SCOPE_DECLARATION_START = /^\s*somente\s+o\s+scope\b/i;
function classicScopes(scope) {
  const sentences = text(scope).split(/[.\n]+/);
  let granted = null;
  for (const sentence of sentences) {
    if (
      !(/\bscopes\b/i.test(sentence) || SINGULAR_SCOPE_DECLARATION_START.test(sentence)) ||
      !/\b(repo|project)\b/i.test(sentence)
    ) {
      continue;
    }
    const match = CLASSIC_SCOPE_DECLARATION.exec(sentence);
    if (!match) return [];
    const scopes = new Set([match[1].toLowerCase()]);
    if (match[2]) {
      if (match[2].toLowerCase() === match[1].toLowerCase()) return [];
      scopes.add(match[2].toLowerCase());
    }
    if (granted === null) granted = scopes;
    else if (granted.size !== scopes.size || [...scopes].some((name) => !granted.has(name))) return [];
  }
  if (granted === null) return [];
  return ["repo", "project"].filter((name) => granted.has(name));
}

// Deriva a orientação de emissão de um registro do catálogo. Devolve null
// quando não há orientação verificada para o registro (fornecedor ou
// formato desconhecido, ou override inválido). Nunca lança para registros
// já persistidos: a UI simplesmente não exibe a seção.
//
// A URL exibida é SEMPRE a canônica derivada dos dados autorizados do
// registro, e os passos exibidos são SEMPRE os canônicos. Um override
// (issuanceUrl) é apenas validado: se for inválido, não há orientação;
// se for válido — equivalente ou não à derivação — seu conteúdo é
// ignorado com fallback canônico. Um subconjunto nunca é retornado,
// porque o GitHub aplicaria defaults (ex.: validade) não indicados no
// resumo e nas instruções. Passos livres (issuanceSteps) nunca
// substituem a orientação autorizada; o campo segue aceito e persistido
// pelo contrato, mas não é renderizado como instrução de emissão.
export function buildIssuanceGuidance(record) {
  if (!record || typeof record !== "object") return null;
  const providerKey = normalizeProvider(record.provider);
  if (providerKey !== "github") return null;
  const format = text(record.credentialFormat).toLowerCase();
  const isClassic = /classic|clássico|classico/.test(format);
  const isFineGrained = /fine[- ]?grained|granular|detalhado/.test(format);
  if (!isClassic && !isFineGrained) return null;

  const requestedDays = parseRequestedDays(record.notes);
  const validity = requestedDays
    ? requestedDays + " dias solicitados"
    : text(record.expiresAt)
      ? "até " + text(record.expiresAt)
      : "Não informada";
  const summary = { account: text(record.account) || "Não informada", permissions: "", validity };

  let url;
  let steps;
  let warnings = [];
  let prefilled = false;
  let credentialFormat = text(record.credentialFormat);

  const overrideUrl = text(record.issuanceUrl);

  if (isFineGrained) {
    const readPermissions = parseReadPermissions(record.scope);
    const allRepositories = mentionsAllRepositories(record.scope);
    summary.permissions = readPermissions.length
      ? readPermissions.map((name) => PERMISSION_LABELS[name]).join(", ") + " em leitura; Metadata automático"
      : "Conforme o escopo do pedido (verifique manualmente)";
    const derivedUrl = buildFineGrainedUrl(record, requestedDays, readPermissions);
    if (overrideUrl) {
      try {
        validateIssuanceUrl(overrideUrl, record.provider);
      } catch {
        return null;
      }
    }
    url = derivedUrl;
    prefilled = new URL(url).searchParams.size > 0;
    steps = fineGrainedSteps(record, requestedDays, readPermissions, allRepositories);
  } else {
    const scopes = classicScopes(record.scope);
    summary.permissions = scopes.length ? "scopes " + scopes.join(" e ") : "Conforme o escopo do pedido";
    if (scopes.includes("repo"))
      warnings.push("O scope repo concede leitura e escrita nos repositórios acessíveis à conta.");
    const derivedUrl = "https://" + GITHUB_HOST + GITHUB_CLASSIC_PATH;
    if (overrideUrl) {
      try {
        validateIssuanceUrl(overrideUrl, record.provider);
      } catch {
        return null;
      }
    }
    url = derivedUrl;
    prefilled = false;
    steps = classicSteps(record, requestedDays, scopes);
  }

  return {
    provider: "GitHub",
    credentialFormat,
    url,
    buttonLabel: "Gerar credencial no GitHub",
    summary,
    steps,
    warnings,
    docsUrl: GITHUB_DOCS_URL,
    prefilled,
  };
}
