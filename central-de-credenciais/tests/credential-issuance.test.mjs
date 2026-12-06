import {describe,expect,it} from "vitest";
import {buildIssuanceGuidance,validateIssuanceUrl,GITHUB_DOCS_URL} from "../server/issuance-guidance.mjs";

// Fixtures sintéticas com os campos exatos dos dois PATs do cadastro
// assistido (server/assisted-initial.json). Nenhum valor real.
const repoRead={
 name:"Central-Kanban-Repo-Read",type:"api_token",credentialFormat:"Fine-grained PAT",
 provider:"GitHub",service:"GitHub API",account:"mmcromero",
 purpose:"Leitura de repositórios, conteúdo, Issues, Pull Requests e Actions pelo MCP Kanban.",
 scope:"All repositories; Actions: read-only; Contents: read-only; Issues: read-only; Metadata: read-only (automatic); Pull requests: read-only; all other permissions: no access.",
 configLocation:"github_read_token",environment:"produção",
 notes:"Validade solicitada: 90 dias a partir da emissão. Data exata ainda não informada."
};
const projects={
 name:"Central-Kanban-Projects",type:"api_token",credentialFormat:"Personal access token (classic)",
 provider:"GitHub",service:"GitHub API",account:"mmcromero",
 purpose:"Administrar GitHub Projects V2 e vincular repositórios privados utilizados pelo MCP Kanban.",
 scope:"Somente os scopes repo e project. O scope repo concede leitura e escrita nos repositórios acessíveis à conta.",
 configLocation:"github_projects_token",environment:"produção",
 notes:"Validade solicitada: 90 dias a partir da emissão. Data exata ainda não informada. Atenção: repo concede leitura e escrita."
};
const params=url=>Object.fromEntries(new URL(url).searchParams.entries());

describe("orientação de emissão — derivação GitHub",()=>{
 it("fine-grained: pré-preenche nome, descrição, conta, validade e permissões de leitura",()=>{
  const guidance=buildIssuanceGuidance(repoRead);
  expect(guidance).not.toBeNull();
  const parsed=new URL(guidance.url);
  expect(parsed.origin+parsed.pathname).toBe("https://github.com/settings/personal-access-tokens/new");
  expect(params(guidance.url)).toEqual({
   name:"Central-Kanban-Repo-Read",
   description:"Leitura de repositórios, conteúdo, Issues, Pull Requests e Actions pelo MCP Kanban.",
   target_name:"mmcromero",expires_in:"90",
   actions:"read",contents:"read",issues:"read",pull_requests:"read"
  });
  expect(guidance.url).not.toContain("metadata=");
  expect(guidance.url).not.toMatch(/repositor|repository/i);
  expect(guidance.prefilled).toBe(true);
  expect(guidance.buttonLabel).toBe("Gerar credencial no GitHub");
  expect(guidance.summary).toEqual({account:"mmcromero",permissions:"Actions, Contents, Issues, Pull requests em leitura; Metadata automático",validity:"90 dias solicitados"});
  expect(guidance.docsUrl).toBe(GITHUB_DOCS_URL);
  expect(guidance.steps.join(" ")).toContain("All repositories");
  expect(guidance.steps.join(" ")).toContain("Metadata é incluído automaticamente");
  expect(guidance.steps.join(" ")).toContain("Gerar token");
  expect(guidance.warnings).toEqual([]);
 });
 it("classic: somente link oficial, sem pré-preenchimento, com passos manuais e aviso de escrita",()=>{
  const guidance=buildIssuanceGuidance(projects);
  expect(guidance).not.toBeNull();
  expect(guidance.url).toBe("https://github.com/settings/tokens/new");
  expect(guidance.prefilled).toBe(false);
  expect(guidance.summary).toEqual({account:"mmcromero",permissions:"scopes repo e project",validity:"90 dias solicitados"});
  const joined=guidance.steps.join(" ");
  expect(joined).toContain("Observação (Note), informe Central-Kanban-Projects");
  expect(joined).toContain("90 dias a partir da emissão");
  expect(joined).toContain("repo e project");
  expect(guidance.warnings).toEqual(["O scope repo concede leitura e escrita nos repositórios acessíveis à conta."]);
 });
 it("nenhuma URL de emissão contém valor com aparência de segredo",()=>{
  for(const record of [repoRead,projects]){
   const guidance=buildIssuanceGuidance(record);
   expect(guidance.url).not.toMatch(/gh[pousr]_|github_pat_|sk-|Bearer\s/i);
  }
 });
 it("fornecedor desconhecido ou formato desconhecido não gera orientação nem link",()=>{
  expect(buildIssuanceGuidance({...repoRead,provider:"GitLab"})).toBeNull();
  expect(buildIssuanceGuidance({...repoRead,provider:""})).toBeNull();
  expect(buildIssuanceGuidance({...repoRead,credentialFormat:"Bearer token"})).toBeNull();
  expect(buildIssuanceGuidance({...repoRead,credentialFormat:""})).toBeNull();
  expect(buildIssuanceGuidance(null)).toBeNull();
 });
 it("sem validade solicitada, não inventa expiração: omite expires_in e orienta manualmente",()=>{
  const guidance=buildIssuanceGuidance({...repoRead,notes:"Sem informação de validade."});
  expect(params(guidance.url).expires_in).toBeUndefined();
  expect(guidance.summary.validity).toBe("Não informada");
  expect(guidance.steps.join(" ")).toContain("não pré-preencheu a validade");
 });
 it("validade fora do intervalo oficial (1 a 366 dias) não é pré-preenchida",()=>{
  const guidance=buildIssuanceGuidance({...repoRead,notes:"Validade solicitada: 400 dias a partir da emissão."});
  expect(params(guidance.url).expires_in).toBeUndefined();
 });
 it("nome acima de 40 caracteres não é pré-preenchido",()=>{
  const guidance=buildIssuanceGuidance({...repoRead,name:"Central-Kanban-Repo-Read-Com-Nome-Muito-Longo"});
  expect(params(guidance.url).name).toBeUndefined();
  expect(guidance.url).toContain("target_name=mmcromero");
 });
 it("escopo sem All repositories orienta seleção manual sem afirmar o modo",()=>{
  const guidance=buildIssuanceGuidance({...repoRead,scope:"Selected repositories; Contents: read-only."});
  expect(guidance.steps.join(" ")).toContain("selecione os repositórios conforme o escopo do pedido");
  expect(guidance.steps.join(" ")).not.toContain("All repositories");
 });
 it("nível de escrita no escopo não é pré-preenchido; vira confirmação manual",()=>{
  const guidance=buildIssuanceGuidance({...repoRead,scope:"All repositories; Contents: write; Issues: read-only."});
  expect(params(guidance.url).contents).toBeUndefined();
  expect(params(guidance.url).issues).toBe("read");
  expect(guidance.steps.join(" ")).toContain("confirme o nível manualmente");
 });
 it("override integralmente equivalente usa a URL canônica e os passos canônicos",()=>{
  // Override que apenas reafirma a URL derivada (mesmos parâmetros e valores):
  // a URL exibida continua sendo a canônica derivada, e passos livres
  // nunca substituem a orientação autorizada.
  const derived=buildIssuanceGuidance(repoRead).url;
  const guidance=buildIssuanceGuidance({...repoRead,issuanceUrl:derived,issuanceSteps:["Passo manual 1.","Passo manual 2."]});
  expect(guidance).not.toBeNull();
  expect(guidance.url).toBe(derived);
  expect(guidance.steps).not.toEqual(["Passo manual 1.","Passo manual 2."]);
  expect(guidance.steps.join(" ")).toContain("All repositories");
  expect(guidance.summary.validity).toBe("90 dias solicitados");
  expect(params(guidance.url).expires_in).toBe("90");
 });
 it("override com validade divergente (30 dias) é ignorado; vale a URL canônica de 90",()=>{
  const overrideUrl="https://github.com/settings/personal-access-tokens/new?name=Central-Kanban-Repo-Read&expires_in=30&contents=read";
  const guidance=buildIssuanceGuidance({...repoRead,issuanceUrl:overrideUrl});
  expect(guidance).not.toBeNull();
  expect(params(guidance.url).expires_in).toBe("90");
  expect(guidance.summary.validity).toBe("90 dias solicitados");
 });
 it("override com nome, conta ou permissão divergente é ignorado; vale a URL canônica",()=>{
  const base="https://github.com/settings/personal-access-tokens/new?expires_in=90&contents=read";
  for(const overrideUrl of [base+"&name=Outro",base+"&target_name=outra-conta",base+"&metadata=read"]){
   const guidance=buildIssuanceGuidance({...repoRead,issuanceUrl:overrideUrl});
   expect(guidance).not.toBeNull();
   expect(params(guidance.url).name).toBe("Central-Kanban-Repo-Read");
   expect(params(guidance.url).target_name).toBe("mmcromero");
   expect(guidance.url).not.toContain("metadata=");
  }
 });
 it("override subconjunto da derivação é ignorado; retorna a URL canônica completa",()=>{
  // Caso reproduzido na segunda revisão: derivada com target_name e
  // expires_in=90, override só com contents=read. O subconjunto não
  // pode ser retornado (o GitHub aplicaria defaults não indicados no
  // resumo); a URL exibida é sempre a canônica derivada.
  const derived=buildIssuanceGuidance(repoRead).url;
  const subset="https://github.com/settings/personal-access-tokens/new?contents=read";
  const guidance=buildIssuanceGuidance({...repoRead,issuanceUrl:subset});
  expect(guidance).not.toBeNull();
  expect(guidance.url).toBe(derived);
  expect(params(guidance.url)).toEqual(params(derived));
  expect(params(guidance.url).target_name).toBe("mmcromero");
  expect(params(guidance.url).expires_in).toBe("90");
  expect(guidance.summary.validity).toBe("90 dias solicitados");
 });
 it("override com caminho de formato divergente é ignorado; vale a URL canônica do registro",()=>{
  const fine=buildIssuanceGuidance({...repoRead,issuanceUrl:"https://github.com/settings/tokens/new"});
  expect(fine).not.toBeNull();
  expect(fine.url).toBe(buildIssuanceGuidance(repoRead).url);
  const classic=buildIssuanceGuidance({...projects,issuanceUrl:"https://github.com/settings/personal-access-tokens/new?name=Central-Kanban-Projects"});
  expect(classic).not.toBeNull();
  expect(classic.url).toBe("https://github.com/settings/tokens/new");
  // Classic com query continua inválido no validador: sem orientação.
  expect(buildIssuanceGuidance({...projects,issuanceUrl:"https://github.com/settings/tokens/new?expires_in=90"})).toBeNull();
 });
 it("override com nível write/admin não gera orientação",()=>{
  const writeUrl="https://github.com/settings/personal-access-tokens/new?name=Central-Kanban-Repo-Read&expires_in=90&contents=write";
  const adminUrl="https://github.com/settings/personal-access-tokens/new?name=Central-Kanban-Repo-Read&expires_in=90&issues=admin";
  expect(buildIssuanceGuidance({...repoRead,issuanceUrl:writeUrl})).toBeNull();
  expect(buildIssuanceGuidance({...repoRead,issuanceUrl:adminUrl})).toBeNull();
 });
 it("negação de escopo em texto livre não gera recomendação de scopes",()=>{
  const guidance=buildIssuanceGuidance({...projects,scope:"Não conceder repo nem project; sem acesso a repositórios ou projetos."});
  expect(guidance).not.toBeNull();
  expect(guidance.summary.permissions).toBe("Conforme o escopo do pedido");
  const joined=guidance.steps.join(" ");
  expect(joined).toContain("marque somente os scopes indicados no escopo do pedido");
  expect(joined).not.toContain("repo e project");
  expect(guidance.warnings).toEqual([]);
 });
 it("negação antes ou depois de 'scopes' rejeita ambos os scopes (fallback manual)",()=>{
  // Casos reproduzidos na segunda revisão: o parser anterior cortava o
  // prefixo "Não conceder" e retornava repo/project. Qualquer negação
  // que governe a declaração vira orientação manual, sem inferência.
  for(const scope of [
   "Não conceder scopes repo e project",
   "Não usar scopes repo e project",
   "Sem scopes repo e project",
   "scopes: não conceder repo e project",
   "Scopes repo e project não concedidos",
   "scopes: nenhum repo ou project",
   "Scopes: repo e project não autorizados",
  ]){
   const guidance=buildIssuanceGuidance({...projects,scope});
   expect(guidance).not.toBeNull();
   expect(guidance.summary.permissions).toBe("Conforme o escopo do pedido");
   const joined=guidance.steps.join(" ");
   expect(joined).toContain("marque somente os scopes indicados no escopo do pedido");
   expect(joined).not.toContain("repo e project");
   expect(guidance.warnings).toEqual([]);
  }
 });
 it("negação de All repositories ou de permissão Fine-grained não é pré-preenchida",()=>{
  const noAll=buildIssuanceGuidance({...repoRead,scope:"Sem All repositories; Contents: read-only."});
  expect(noAll.steps.join(" ")).toContain("selecione os repositórios conforme o escopo do pedido");
  expect(noAll.steps.join(" ")).not.toContain("All repositories");
  const noAllAfter=buildIssuanceGuidance({...repoRead,scope:"All repositories: não; Contents: read-only."});
  expect(noAllAfter.steps.join(" ")).toContain("selecione os repositórios conforme o escopo do pedido");
  const noContents=buildIssuanceGuidance({...repoRead,scope:"Sem Contents: read-only; Issues: read-only."});
  expect(params(noContents.url).contents).toBeUndefined();
  expect(params(noContents.url).issues).toBe("read");
  expect(noContents.summary.permissions).toBe("Issues em leitura; Metadata automático");
 });
 it("declaração parcial de scopes vira orientação manual, sem inferência",()=>{
  // Gramática ancorada (terceira revisão): somente a declaração positiva
  // completa concede; "Scopes: sem repo, com project" não corresponde à
  // gramática e não concede nem o scope afirmado na cláusula.
  const guidance=buildIssuanceGuidance({...projects,scope:"Scopes: sem repo, com project."});
  expect(guidance).not.toBeNull();
  expect(guidance.summary.permissions).toBe("Conforme o escopo do pedido");
  const joined=guidance.steps.join(" ");
  expect(joined).toContain("marque somente os scopes indicados no escopo do pedido");
  expect(joined).not.toContain("repo e project");
  expect(guidance.warnings).toEqual([]);
 });
 it("textos ambíguos 'a evitar' e 'a avaliar' não concedem scopes (gramática ancorada)",()=>{
  // Casos reproduzidos na terceira revisão: ambos retornavam
  // repo/project na heurística anterior; a gramática ancorada só aceita
  // a declaração positiva completa "Somente os scopes ...".
  for(const scope of [
   "Scopes a evitar: repo e project",
   "Scopes a avaliar: repo e project",
   "Scopes a revisar: repo e project",
   "Scopes em análise: repo e project",
   "Scopes repo e project",
   "Somente os scopes repo e project para o Kanban",
  ]){
   const guidance=buildIssuanceGuidance({...projects,scope});
   expect(guidance).not.toBeNull();
   expect(guidance.summary.permissions).toBe("Conforme o escopo do pedido");
   const joined=guidance.steps.join(" ");
   expect(joined).toContain("marque somente os scopes indicados no escopo do pedido");
   expect(joined).not.toContain("repo e project");
   expect(guidance.warnings).toEqual([]);
  }
 });
 it("gramática ancorada aceita somente declarações positivas completas",()=>{
  const check=(scope,permissions)=>{
   const guidance=buildIssuanceGuidance({...projects,scope});
   expect(guidance).not.toBeNull();
   expect(guidance.summary.permissions).toBe(permissions);
  };
  check("Somente os scopes repo e project.","scopes repo e project");
  check("Somente os scopes project e repo.","scopes repo e project");
  check("Somente os scopes repo.","scopes repo");
  check("Somente o scope project.","scopes project");
  // Duplicata do mesmo scope não é uma combinação suportada.
  check("Somente os scopes repo e repo.","Conforme o escopo do pedido");
 });
 it("Fine-grained: somente cláusulas completas concedem permissão ou All repositories",()=>{
  // Cláusula com texto ao redor não casa com o padrão ancorado.
  const prefixed=buildIssuanceGuidance({...repoRead,scope:"Avaliar Actions: read-only; Contents: read-only."});
  expect(params(prefixed.url).actions).toBeUndefined();
  expect(params(prefixed.url).contents).toBe("read");
  const accessLabel=buildIssuanceGuidance({...repoRead,scope:"Acesso: All repositories; Contents: read-only."});
  expect(accessLabel.steps.join(" ")).toContain("selecione os repositórios conforme o escopo do pedido");
  expect(accessLabel.steps.join(" ")).not.toContain("All repositories");
  const plain=buildIssuanceGuidance({...repoRead,scope:"All repositories; Actions: read-only."});
  expect(params(plain.url).actions).toBe("read");
  expect(plain.steps.join(" ")).toContain("All repositories");
 });
 it("override com URL inválida não gera orientação",()=>{
  expect(buildIssuanceGuidance({...repoRead,issuanceUrl:"https://evil.example.com/x"})).toBeNull();
 });
});

describe("validação de URL de emissão",()=>{
 const fineGrained="https://github.com/settings/personal-access-tokens/new?name=Token&expires_in=90&contents=read";
 it("aceita URL oficial com parâmetros documentados",()=>{
  expect(validateIssuanceUrl(fineGrained,"GitHub")).toBe(fineGrained);
  expect(validateIssuanceUrl("https://github.com/settings/tokens/new","github")).toBe("https://github.com/settings/tokens/new");
  expect(validateIssuanceUrl("https://github.com/settings/personal-access-tokens/new?expires_in=none","GitHub")).toContain("expires_in=none");
  expect(validateIssuanceUrl("https://github.com/settings/personal-access-tokens/new?expires_in=366","GitHub")).toContain("expires_in=366");
 });
 it("rejeita esquemas inseguros, userinfo, fragmento e URL longa",()=>{
  for(const bad of [
   "http://github.com/settings/tokens/new",
   "javascript:alert(1)",
   "https://user:pass@github.com/settings/tokens/new",
   "https://github.com/settings/tokens/new#fragmento",
   "https://github.com/settings/tokens/new?"+"x".repeat(600),
   "not-a-url",
   ""
  ])expect(()=>validateIssuanceUrl(bad,"GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
 });
 it("rejeita host não oficial, caminho desconhecido e fornecedor sem registro",()=>{
  expect(()=>validateIssuanceUrl("https://evil.example.com/settings/tokens/new","GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
  expect(()=>validateIssuanceUrl("https://github.com/settings/profile","GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
  expect(()=>validateIssuanceUrl("https://gitlab.example.com/settings/tokens/new","GitLab")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
 });
 it("rejeita parâmetros fora da allowlist e com aparência de segredo",()=>{
  for(const bad of [
   fineGrained+"&token=abc123",
   fineGrained+"&secret=abc123",
   fineGrained+"&foo=bar",
   fineGrained+"&api_key=abc123",
   fineGrained+"&contents=write",
   fineGrained+"&issues=admin",
   fineGrained+"&actions=write",
   "https://github.com/settings/personal-access-tokens/new?expires_in=400",
   "https://github.com/settings/personal-access-tokens/new?expires_in=0",
   "https://github.com/settings/personal-access-tokens/new?contents=delete",
   "https://github.com/settings/personal-access-tokens/new?metadata=write",
   "https://github.com/settings/personal-access-tokens/new?contents=read&contents=read",
   "https://github.com:8443/settings/tokens/new",
   "https://github.com/settings/tokens/new?expires_in=90",
   "https://github.com/settings/personal-access-tokens/new?name="+"x".repeat(41),
   "https://github.com/settings/personal-access-tokens/new?target_name=not a slug!"
  ])expect(()=>validateIssuanceUrl(bad,"GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
 });
 it("rejeita URL com valor secreto embutido",()=>{
  const fake="github_pat_"+"x".repeat(25);
  expect(()=>validateIssuanceUrl("https://github.com/settings/personal-access-tokens/new?description="+fake,"GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
 });
 it("rejeita valor secreto percent-encoded após decodificação",()=>{
  // Prefixos sintéticos codificados: a regex na URL bruta não os vê
  // ("github%5Fpat%5F..."), mas o valor decodificado é um token sintético.
  const encodedPat="github%5Fpat%5F"+"x".repeat(25);
  expect(()=>validateIssuanceUrl("https://github.com/settings/personal-access-tokens/new?description="+encodedPat,"GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
  const encodedGhp="ghp%5F"+"x".repeat(25);
  expect(()=>validateIssuanceUrl("https://github.com/settings/personal-access-tokens/new?name="+encodedGhp,"GitHub")).toThrow(expect.objectContaining({code:"INVALID_ISSUANCE_URL"}));
  // Texto benigno percent-encoded continua válido.
  expect(validateIssuanceUrl("https://github.com/settings/personal-access-tokens/new?description=Leitura%20de%20reposit%C3%B3rios","GitHub")).toContain("description=Leitura");
 });
});
