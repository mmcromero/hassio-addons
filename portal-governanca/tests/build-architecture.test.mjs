import {describe,expect,it} from "vitest";
import fs from "node:fs";
import path from "node:path";
import {createHash} from "node:crypto";
const root=process.cwd();
describe("build autossuficiente do add-on",()=>{
 it("usa snapshot local do Design System sem checkout irmão",()=>{
  const pkg=JSON.parse(fs.readFileSync(path.join(root,"package.json"),"utf8"));
  expect(pkg.dependencies["@mmcromero/ds-components"]).toBe("file:vendor/design-system/packages/components");
  expect(pkg.dependencies["@mmcromero/ds-tokens"]).toBe("file:vendor/design-system/packages/tokens");
  const provenance=JSON.parse(fs.readFileSync(path.join(root,"vendor/design-system/PROVENANCE.json"),"utf8"));
  const lock=JSON.parse(fs.readFileSync(path.join(root,"config/design-system.lock.json"),"utf8"));
  expect(provenance.source_commit).toBe(lock.sha);
  expect(provenance.files).toHaveLength(24);
  expect(provenance.source_repository).toBe("mmcromero/design-system");
 });
 it("aplica a identidade oficial do catálogo e separa os quatro indicadores",()=>{
  const main=fs.readFileSync(path.join(root,"src/main.ts"),"utf8");
  const css=fs.readFileSync(path.join(root,"src/styles.css"),"utf8");
  expect(main).toContain('src="./brand-icon.png"');
  expect(main).not.toContain('<span class="mark">G</span>');
  expect((main.match(/class="metric-content"/g)||[]).length).toBe(12);
  expect(css).toContain(".metric-content{display:flex;flex-direction:column");
  expect(fs.existsSync(path.join(root,"public/brand-icon.png"))).toBe(true);
  const iconPath=fs.existsSync(path.join(root,"icon.png"))?path.join(root,"icon.png"):path.join(root,"addon/icon.png");
  const logoPath=fs.existsSync(path.join(root,"logo.png"))?path.join(root,"logo.png"):path.join(root,"addon/logo.png");
  const gitBlobSha=bytes=>createHash("sha1").update(Buffer.concat([Buffer.from("blob "+bytes.length+"\0"),bytes])).digest("hex");
  const icon=fs.readFileSync(iconPath),logo=fs.readFileSync(logoPath),brandIcon=fs.readFileSync(path.join(root,"public/brand-icon.png"));
  expect(gitBlobSha(icon)).toBe("a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a");
  expect(gitBlobSha(logo)).toBe("7e500016222b0a5bf395be8ed17447edeb3e2af9");
  expect(brandIcon.equals(icon)).toBe(true);
 });
 it("leva o mapeamento HA e o bridge para a imagem runtime",()=>{
  const dockerPath=fs.existsSync(path.join(root,"Dockerfile"))?path.join(root,"Dockerfile"):path.join(root,"addon/Dockerfile");
  const docker=fs.readFileSync(dockerPath,"utf8");
  expect(docker).toContain("config/home-assistant-addons.json /app/config/home-assistant-addons.json");
  expect(docker).toContain("COPY --chown=root:root server/ /app/server/");
  expect(docker).toContain("COPY scripts ./scripts");
  expect(fs.existsSync(path.join(root,"server/supervisor-bridge.mjs"))).toBe(true);
  expect(fs.existsSync(path.join(root,"server/supervisor-data.mjs"))).toBe(true);
  expect(fs.existsSync(path.join(root,"server/credential-catalog.mjs"))).toBe(true);
  expect(docker).toContain("node --check /app/server/credential-catalog.mjs");
 });
 it("mantém segredos fora do catálogo e protege a API de credenciais pelo Ingress",()=>{
  const server=fs.readFileSync(path.join(root,"server/index.mjs"),"utf8");
  const catalog=fs.readFileSync(path.join(root,"server/credential-catalog.mjs"),"utf8");
  const client=fs.readFileSync(path.join(root,"src/api/client.ts"),"utf8");
  expect(server).toContain("createCredentialCatalog");
  expect(server).toContain("/api/v1/credentials");
  expect(server).toContain("sameOrigin(req)");
  expect(catalog).toContain("SECRET_LIKE_CONTENT");
  expect(catalog).not.toMatch(/\bpassword\s*:/i);
  expect(client).not.toMatch(/\b(password|secretValue|privateKey)\s*:/i);
 });
 it("inclui conector n8n no runtime e mantém a credencial fora do frontend",()=>{
  const runPath=fs.existsSync(path.join(root,"run.sh"))?path.join(root,"run.sh"):path.join(root,"addon/run.sh");
  const run=fs.readFileSync(runPath,"utf8");
  const server=fs.readFileSync(path.join(root,"server/index.mjs"),"utf8");
  expect(run).toContain("N8N_API_KEY");
  expect(run).toContain("N8N_BASE_URL");
  expect(server).toContain("createN8nClient");
  expect(server).toContain("/api/v1/n8n/overview");
  expect(fs.existsSync(path.join(root,"server/n8n.mjs"))).toBe(true);
  expect(server).toContain("N8N_API_KEY");
  const client=fs.readFileSync(path.join(root,"src/api/client.ts"),"utf8");
  expect(client).not.toContain("N8N_API_KEY");
  expect(client).not.toContain("X-N8N-API-KEY");
 });
 it("isola o Kanban do projeto e sua credencial Projects V2",()=>{
  const dockerPath=fs.existsSync(path.join(root,"Dockerfile"))?path.join(root,"Dockerfile"):path.join(root,"addon/Dockerfile");
  const docker=fs.readFileSync(dockerPath,"utf8");
  const configPath=fs.existsSync(path.join(root,"config.yaml"))?path.join(root,"config.yaml"):path.join(root,"addon/config.yaml");
  const config=fs.readFileSync(configPath,"utf8");
  const runPath=fs.existsSync(path.join(root,"run.sh"))?path.join(root,"run.sh"):path.join(root,"addon/run.sh");
  const run=fs.readFileSync(runPath,"utf8");
  const server=fs.readFileSync(path.join(root,"server/index.mjs"),"utf8");
  expect(fs.existsSync(path.join(root,"server/kanban.mjs"))).toBe(true);
  expect(docker).toContain("node --check /app/server/kanban.mjs");
  expect(config).toContain('github_projects_token: "password?"');
  expect(run).toContain("GITHUB_PROJECTS_TOKEN");
  expect(server).toContain("createProjectKanbanClient");
  expect(server).toContain("/api/v1/kanban/move");
  expect(server).toContain("/api/v1/kanban/reorder");
  expect(server).toContain("/api/v1/kanban/columns");
  expect(server).toContain("sameOrigin(req)");
 });
 it("Dockerfile executa npm ci, testes e build antes da imagem runtime",()=>{
  const dockerPath=fs.existsSync(path.join(root,"Dockerfile"))?path.join(root,"Dockerfile"):path.join(root,"addon/Dockerfile");
  const docker=fs.readFileSync(dockerPath,"utf8");
  expect(docker).toMatch(/FROM node:22-alpine@sha256:[a-f0-9]{64} AS frontend-build/);
  expect(docker).toContain("RUN npm ci");
  expect(docker).toContain("npm run build:design-system");
  expect(docker).toContain("npm test -- --reporter=default --reporter=json --outputFile=/build/vitest-results.json");
  expect(docker).toContain("npm run build:portal");
  expect(docker).toContain("node server/build-evidence.mjs");
  expect(docker).toContain("COPY BUILD-PROVENANCE.json ./");
  expect(docker).toContain("COPY --from=frontend-build");
  expect(docker).not.toContain("COPY dist/");
 });
 it("recebe e persiste prompts de ativação sem simular despacho",()=>{
  const server=fs.readFileSync(path.join(root,"server/index.mjs"),"utf8");
  const ledger=fs.readFileSync(path.join(root,"server/ledger.mjs"),"utf8");
  const main=fs.readFileSync(path.join(root,"src/main.ts"),"utf8");
  const client=fs.readFileSync(path.join(root,"src/api/client.ts"),"utf8");
  expect(server).toContain("/api/v1/missions");
  expect(server).toContain("ledger.listMissions");
  expect(ledger).toContain('type==="mission"');
  expect(ledger).toContain("SECRET_PATTERN_REJECTED");
  expect(main).toContain("data-mission-form");
  expect(main).toContain("Planejamento read-only");
  expect(main).toContain("Cadastrar e despachar");
  expect(server).toContain("createRunnerBridge");
  expect(server).toContain("dispatchMission(row)");
  expect(server).toContain("refreshMissionStatuses");
  expect(main).toContain("missionDraft = String(data.get('prompt') || '')");
  expect(main).toContain("esc(missionDraft)");
  expect(main).toContain("if (missionMessage)");
  expect(client).toContain("api/v1/missions");
 });

 it("integra a timeline ao ledger, à coleta GitHub e ao detalhe do projeto",()=>{
  const ledger=fs.readFileSync(path.join(root,"server/ledger.mjs"),"utf8");
  const github=fs.readFileSync(path.join(root,"server/github.mjs"),"utf8");
  const server=fs.readFileSync(path.join(root,"server/index.mjs"),"utf8");
  const main=fs.readFileSync(path.join(root,"src/main.ts"),"utf8");
  const client=fs.readFileSync(path.join(root,"src/api/client.ts"),"utf8");
  expect(ledger).toContain('"timeline_event"');
  expect(ledger).toContain("listTimelineEvents");
  expect(ledger).toContain('r.eventId===record.eventId');
  expect(github).toContain("getProjectHistory");
  expect(github).toContain("activity_day");
  expect(server).toContain("sinceByRepo");
  expect(ledger).toContain("activeDays");
  expect(github).toContain("category:\"project_start\"");
  expect(server).toContain("/api/v1/timeline/collect");
  expect(server).toContain("TIMELINE_CACHE_MS");
  expect(server).toContain("/api/v1/timeline/end");
  expect(main).toContain("data-timeline-end");
  expect(main).toContain("projectTimelineMarkup(p)");
  expect(main).toContain("America/Sao_Paulo");
  expect(main).toContain("Atualiza os contadores temporais sem nova consulta");
  expect(main).toContain("setInterval");
  expect(client).toContain("collectProjectTimeline");
 });


 it("prioriza projetos cadastrados na tela de cadastro e no seletor",()=>{
  const main=fs.readFileSync(path.join(root,"src/main.ts"),"utf8");
  expect(main).toContain("orderRegisteredRepositories(repos)");
  expect(main).toContain("registeredRepos.map(optionMarkup)");
  expect(main).toContain("availableRepos.map(optionMarkup)");
  expect(main).toContain("registeredRepos.map(rowMarkup)");
  expect(main).toContain("availableRepos.map(rowMarkup)");
  expect(main).toContain('label="Já cadastrados"');
  expect(main).toContain('label="Ainda não cadastrados"');
 });

 it("empacota o changelog canônico do repositório",()=>{
  const script=fs.readFileSync(path.join(root,"scripts/package-addon.mjs"),"utf8");
  expect(script).toContain('await cp(path.join(root,"CHANGELOG.md"),path.join(out,"CHANGELOG.md"));');
  expect(script).not.toContain('["config.yaml","run.sh","README.md","CHANGELOG.md","icon.png","logo.png"]');
 });
 it("empacota worktree modificada e registra proveniência do conteúdo efetivo",()=>{
  const script=fs.readFileSync(path.join(root,"scripts/package-addon.mjs"),"utf8");
  expect(script).not.toContain("assertClean");
  expect(script).not.toContain("possui alterações não commitadas");
  expect(script).toContain('"status","--porcelain=v1"');
  expect(script).toContain("source_worktree");
  expect(script).toContain("status_entries");
  expect(script).toContain("package_manifest_sha256");
  expect(script).toContain("sourceWorktreeFingerprint");
  expect(script).toContain("files,generated_by");
 });

});
