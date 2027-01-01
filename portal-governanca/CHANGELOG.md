## 0.1.0-dev.147 — 31/12/2026
- Vite 5.4.21 atualizado para 6.4.6 e Vitest 2.1.9 para 3.2.7, por causa da falha CVE-2026-140097 (a linha 5 do Vite não tem correção). O Vite só monta a interface; não roda no aplicativo instalado.
- Nenhuma mudança de tela, regra, dado, credencial ou permissão.

## 0.1.0-dev.146 — 27/12/2026
- Ciclo de vida de produto e fase da entrega passam a vir de project.lifecycle em .portal-governanca.json da branch padrão.
- Escrever pelo Portal exige CAS e releitura do Git antes de espelhar o histórico. Preserva ledger e painel mobile.
- Cache legado recupera a nova fonte automaticamente; cadastro/reativação e demais integrações mantidos.

## 0.1.0-dev.145

- Identificação de ciclo de vida de Artesão Digital, Avisaqui, design-system, Portal de Governança e hassio-addons, acabando com o selo não identificado nesses projetos.

## 0.1.0-dev.144

- Cards de projeto (Visão geral e Portfólio): área de logo fixa e grande, iniciais só sem logo, tag Consultado mantida, botões ChatGPT/Claude/Muse padronizados com logo de cada IA.

## 0.1.0-dev.143 — 25/12/2026
- Separa estado durável do produto e fase da entrega atual em cartões e detalhes, com fonte de evidência e decisão registradas no ledger imutável.
- Adiciona registro do proprietário em Decisões e histórico e migração inicial idempotente de seis projetos auditados; não rebaixa operação por commits/PRs e não infere maturidade dos demais projetos.
- Preserva status da consulta, histórico terminal, homologações e integrações existentes.

## 0.1.0-dev.142 — 24/12/2026
- Corrige o botão Iniciar conversa com o Muse para abrir o aplicativo no celular (muse.ai/chat) com prompt compacto dentro do limite de preenchimento.

## 0.1.0-dev.141 — 24/12/2026
- Adiciona o botão Iniciar conversa com o Muse nos cartões da Visão geral e do Portfólio, com o mesmo roteiro de continuidade pelo Obsidian do botão do Claude.

## 0.1.0-dev.140 — 24/12/2026
- Hidratação focal dos repositórios cadastrados, recuperação automática de snapshots não consultados e atualização dos cards sem redescoberta global após cadastro.
- Validador/gerador determinístico da identidade de portfólio no primeiro commit, inclusão desativada por padrão e logo opcional pendente.
- Integra o atalho Iniciar conversa com o Claude da branch feat/iniciar-conversa-claude, preservando a memória compartilhada e conferência de checkpoints Git.

## 0.1.0-dev.139 — 11/12/2026
- Prioriza o nome completo do projeto nos cards mobile da Visão Geral e do Portfólio.
- Separa o selo de consulta do título em telas estreitas.

## 0.1.0-dev.138 — 08/12/2026
- Dá aos logos uma faixa de destaque acima do título, sem fundo ou moldura adicionados pelo Portal.

## 0.1.0-dev.137 — 08/12/2026
- Exibe o PNG opcional dos projetos nos cards da Visão Geral e do Portfólio, com iniciais de reserva e cache independente do catálogo.

## 0.1.0-dev.136 — 08/12/2026
- Corrige os tipos do estado do catálogo e a referência TypeScript do teste, preservando a lógica funcional.

## 0.1.0-dev.135 — 08/12/2026
- Ajusta os contratos e fixtures Vitest da correção do catálogo; a lógica funcional da candidata .134 foi preservada.

## 0.1.0-dev.134 — 08/12/2026
- Corrige o cadastro/descadastro do Portfólio: mantém a lista visível, atualiza apenas o repositório afetado e evita nova descoberta completa após cada operação.
- Persiste o catálogo de repositórios no backend e recupera o estado após reinicialização.
- Mantém a descoberta completa exclusivamente na ação manual “Atualizar lista”.

## 0.1.0-dev.128 — 04/12/2026

- Distingue eventos inválidos de falhas operacionais no processamento do poller.
- Ignora e avança o cursor somente para códigos conhecidos de validação do protocolo; erros HTTP 4xx não classificados entram em retry e preservam o cursor.
- Registra motivo, estágio, eventId, commentId e issueNumber para eventos ignorados ou retidos para retry.
- Adiciona testes para preservar o cursor em falhas 4xx operacionais e registrar erros conhecidos de validação.

## 0.1.0-dev.127 — 04/12/2026

- Instrumenta recusas `STALE_EVENT` com cursor anterior, evento recebido e diferença temporal, sem alterar nem resetar o journal.
- Propaga o diagnóstico no recibo do poller para permitir identificar a origem de um cursor futuro.
- Adiciona testes de regressão para os campos de diagnóstico e sua propagação.

## 0.1.0-dev.125 — 04/12/2026

- Corrige o intake manual dos PATs Kanban G6 para reconciliar uma resposta perdida com leitura do inventário OpenBao antes de qualquer novo envio.
- Atualiza a interface após sucesso ou falha, mantém o recibo visível e informa etapa/código sem registrar o valor do PAT.
- Mantém o valor fora do catálogo, das respostas e dos logs; se a gravação estiver confirmada no OpenBao, a tela recupera o estado sem reenviar.
- Permite recuperar perfis parcialmente preparados (`unconfirmed`) com preparação idempotente e formulário liberado apenas quando o canal do OpenBao está pronto.

## 0.1.0-dev.124 — 04/12/2026

- Quando o inventário do repositório não encontra um quadro, o sincronizador consulta a descoberta existente, somente leitura, usando o projeto e repositório exatos da allowlist.
- O recibo informa se há quadro correspondente aguardando vínculo manual, se não existe correspondência ou se a descoberta é ambígua/indeterminada.
- Não cria nem vincula quadros e não altera colunas; o vínculo continua sendo feito pelo proprietário na interface do GitHub.

- O intake dos PATs Kanban G6 reconcilia respostas ambíguas do OpenBao antes de permitir novo envio e atualiza a tela após falhas.
- Diagnósticos do intake registram somente etapa, código e status; o valor do PAT não entra em logs, catálogo ou resposta.

## 0.1.0-dev.123 — 04/12/2026

- Registra um recibo do primeiro ciclo positivo e das recuperações do poller, sem gerar log repetitivo a cada 60 segundos.
- Emite recibo por evento com resultado da sincronização e IDs do quadro/card/coluna, permitindo verificar a confirmação retornada após releitura do GitHub.
- Preserva a allowlist exclusiva, o polling direto e a independência da Entrega 1 em relação ao n8n.

## 0.1.0-dev.122 — 04/12/2026

- Libera no Ingress as rotas POST de gravação manual do inventário geral de credenciais e do intake Kanban G6.
- Adiciona regressões para aceitar somente os caminhos exatos; preserva as validações de origem e de proprietário.

## 0.1.0-dev.121 — 04/12/2026

- Registra estágio, syscall e caminho de falhas do poller para localizar EACCES sem expor credenciais.
- Distingue falha no journal, consulta GitHub, processamento do evento e persistência do cursor.

## 0.1.0-dev.120 — 04/12/2026

- Compatibiliza o journal com sistemas de arquivos que não suportam fsync de diretório, mantendo fsync do arquivo e rename atômico.
- Expõe o resultado detalhado nos testes do poller e da sincronização para identificar falhas sem inferência.

## 0.1.0-dev.119 — 04/12/2026

- Isola o inventário restrito por repositório exclusivamente no poller de eventos; preserva o inventário global usado pelos demais domínios de homologação.
- Inclui e valida a lista completa de repositórios vinculados em cada quadro retornado pela consulta restrita.
- Mantém a resolução por allowlist e o journal privado do poller.

## 0.1.0-dev.118 — 04/12/2026

- Corrige a permissão do diário persistente do poller, preparando o diretório privado antes de iniciar o processo `portal`.
- Restringe a resolução do projeto e do quadro ao repositório explicitamente autorizado.
- Mantém a consulta de eventos direta ao GitHub, sem dependência do n8n.

## 0.1.0-dev.117 — 04/12/2026

- Corrige a divergência entre fonte e pacote distribuído que fazia a suíte de automação de eventos falhar: o exportador passa a distribuir os módulos atuais do repositório, incluindo parser, poller, processador e sincronização Kanban.
- Alinha o Dockerfile e a proveniência do pacote ao conteúdo efetivamente exportado; a verificação de sintaxe cobre os módulos de eventos.
- O pacote passa a usar o CHANGELOG.md canônico da fonte, evitando histórico divergente no add-on.
- Preserva a correção owner-only da leitura do inventário sem Origin e a validação de origem nas gravações.

## 0.1.0-dev.116 — 04/12/2026

- Completa a exportação do pacote com `server/agent-event-poller.mjs`, `server/agent-event-processor.mjs` e `tests/agent-event-automation.test.mjs`, arquivos já existentes na fonte e ausentes no pacote dev.115.
- Preserva a correção owner-only do dev.115 para leitura do inventário sem cabeçalho `Origin`, mantendo a validação de origem nas gravações.
- Corrige a falha de inicialização do pacote dev.115 causada pelo módulo `agent-event-processor.mjs` ausente na distribuição.

## 0.1.0-dev.115 — 04/12/2026

- Corrige a autenticação da leitura do inventário owner-only: requisições GET same-origin podem chegar sem o cabeçalho `Origin`; a consulta de leitura agora aceita essa ausência somente quando chamada pela rota protegida de inventário.
- Mantém obrigatória a origem HTTPS correspondente nas operações de escrita e rejeita origem divergente ou duplicada.
- Adiciona regressões para GET sem Origin e para preservação da validação de origem; não altera o listener mTLS nem as permissões do OpenBao.

## 0.1.0-dev.72 — 29/11/2026

- Corrige a paginação completa de `ProjectV2.repositories` e a classificação das associações por quadro.
- Prioriza o node ID do repositório e usa nome normalizado apenas quando falta ID.
- Preserva respostas GraphQL parciais sem contaminar vínculos confirmados de outros quadros.
- Bloqueia conclusões de ausência e criação de duplicatas quando a leitura estiver incompleta.
- Inclui regressões de paginação, cursores, erros por quadro e estados indeterminados.
- Código-base: `fa6a093330ba97bd8e3933383e1778564ffda056`; validação local registrada: 205 testes aprovados, 0 reprovados; TypeScript/Vite aprovado.

## 0.1.0-dev.71 — 29/11/2026

- Corrige o diagnóstico Kanban para usar a credencial Fine-grained de leitura nos metadados do repositório e o PAT `project` somente em Projects V2.
- Exibe separadamente o estado do repositório e da associação; não exige nem amplia escopo `repo`.
- Distingue erros REST e GraphQL e adiciona testes de separação de credenciais.

## 0.1.0-dev.70 — 29/11/2026

- Adiciona diagnóstico somente leitura do vínculo GitHub Projects V2.
- Verifica identidade da credencial, visibilidade do repositório privado, leitura de Projects e associação GraphQL.
- Preserva erros GraphQL parciais; não retorna tokens, não altera quadros e não amplia permissões.
- Protege o endpoint pelo Ingress e Origin same-origin e adiciona testes de regressão.

## 0.1.0-dev.69 — 29/11/2026

- Corrige a verificação manual do vínculo GitHub Projects: o botão "Já vinculei — verificar" força uma nova leitura GraphQL e não reutiliza a lista de Projects em cache anterior à associação.
- A chamada de verificação aguarda uma consulta em andamento, descarta o cache de 60 segundos e reaproveita a leitura atualizada para carregar o quadro.
- Adiciona regressão que simula o vínculo feito fora do Portal sem limpar o cache manualmente.

## 0.1.0-dev.68 — 29/11/2026

- Corrige a inicialização do Kanban para criar User Projects sem `repositoryId`, seguindo o add-on funcional do Home Assistant.
- Adiciona botão para vincular manualmente o quadro ao repositório correto pela interface do GitHub.
- Reutiliza quadros homônimos não associados e confirma a associação antes de liberar o Kanban.
- Mantém `github_projects_token` com escopo `project`; não exige `repo`.

## 0.1.0-dev.67 — 29/11/2026

- Corrige a allowlist de POST no Ingress para que a preparação automática do GitHub Projects V2 alcance o endpoint `/api/v1/kanban/ensure`.
- Centraliza a lista de rotas POST permitidas e adiciona teste de regressão para impedir novo bloqueio antes do handler.
- Preserva validação same-origin, Ingress obrigatório e as demais funcionalidades.

# Changelog

## 0.1.0-dev.64 — 29/11/2026
- Adiciona aba Kanban isolada na Central do Projeto, sem alterar App Shell, navegação global, header, sidebar, footer ou demais abas.
- Integra GitHub Projects V2 por vínculo explícito dos repositórios; permite visualizar Issues/PRs/rascunhos, consultar detalhes, mover/reordenar cards, gerenciar colunas e criar DraftIssues.
- Segrega a credencial Projects V2 das credenciais existentes e verifica a movimentação por releitura do quadro.
- O diálogo de movimentação exclui a coluna atual e impede submissão quando não existe destino alternativo.
- Corrige o teste de arquitetura para localizar config.yaml na raiz do pacote usado pelo build do Supervisor.

## 0.1.0-dev.59 — 28/11/2026
- Restaurada no Portfólio a listagem de todos os repositórios GitHub, agrupada entre já cadastrados, disponíveis e demais estados.
- Restaurado o acionamento do formulário de cadastro manual pelo botão do Portfólio.
- Carregamento do catálogo ao abrir o Portfólio, acessar diretamente a rota de cadastro ou retornar por navegação.
- Adicionados testes de regressão para impedir o desaparecimento da listagem e a quebra do botão de cadastro.

## 0.1.0-dev.45 — 28/11/2026
- Corrige a estrutura do App Shell e os testes de regressão de layout e navegação.
- Corrige incompatibilidades de compilação TypeScript identificadas durante a preparação do pacote.
- Atualiza a classificação das dependências do Design System no lockfile.
- Mantém a proveniência do snapshot do Design System vinculada ao commit oficial.

# Changelog — Portal de Governança

## [0.1.0-dev.45] - 2026-11-28

### Adicionado
- Integração do App Shell oficial com regiões diretas header/navigation/main/footer; regiões globais permanecem montadas entre rotas e somente main recebe o conteúdo de cada tela.
- Navegação global ocultada visualmente, sem ser removida do App Shell, na Central do Projeto para evitar duplicação com as abas locais.
- Estados vazios explícitos para ambientes sem add-ons vinculados e projetos sem repositórios.
- Testes de regressão para persistência do App Shell, estrutura DOM e estados vazios.

### Alterado
- Identidade provisória por projeto nos cards e no cabeçalho da Central do Projeto; sem afirmar que monogramas sejam logos oficiais.
- Layout responsivo compartilhado para cards, formulários, metadados, abas, linha do tempo e navegação.
- Atualização visual aplicada às oito abas da Central do Projeto e às telas globais.

### Validação
- Testes, build e homologação visual em navegador ainda pendentes; não declarar PASS para a candidata.

## [0.1.0-dev.44] - 2026-11-28

### Adicionado
- Snapshot do Design System fixado no SHA `feaae354526a6b5c4b1c4786374057c759de9b37`, incluindo `ds-app-shell`, helper de conformidade e estilos oficiais.
- Script `npm run update:design-system` para atualizar o snapshot por commit explícito, com lock e proveniência reproduzíveis; sem atualização automática em produção.
- Identidade provisória dos projetos nos cards da Visão geral, Portfólio e cabeçalho da central individual.
- App Shell aplicado ao painel principal, com regiões semânticas header/main/footer e rodapé no fluxo estrutural.
- Testes de regressão para pin/proveniência do Design System e estrutura App Shell.

### Alterado
- Cards de projeto reorganizados em grade responsiva com marca, descrição, status, idade, repositórios e ações consistentes.
- Navegação lateral, cabeçalho, cartões, abas e conteúdo alinhados à identidade visual aprovada.

## [0.1.0-dev.43] - 2026-11-27

### Adicionado
- Central individual de projeto com abas para visão geral, desenvolvimento, homologações, evidências, decisões/histórico, recursos, agentes e ambientes.
- Seletor universal de projeto com rotas persistentes e filtro de registros, missões, agentes, automações e ambientes.
- Links diretos do card para GitHub e atalhos para repositório, Issues, PRs, Actions e Releases.
- Inventário inicial de recursos externos com fonte, data de observação e grau de confiança; Artesão Digital inclui domínio público e Cloudflare Tunnel como última observação histórica, sem afirmar estado atual.
- Testes de navegação, isolamento de contexto e filtragem por projeto.

### Alterado
- Homologações, evidências e decisões/histórico deixam de ser itens globais do menu e passam a ser acessados dentro do projeto; Todos os projetos permanece disponível no seletor.
- Visão geral permanece como página inicial; Missões, Automações, Ambientes e Agentes continuam globais.
- Build evidence do Portal é exibido somente no contexto do projeto Portal de Governança.

## [0.1.0-dev.42] - 2026-11-27

### Adicionado
- Relatório de evidência do build ARM64 gerado dentro da imagem a partir da proveniência do pacote e do relatório JSON real da suíte Vitest.
- A tela Homologações apresenta versão, SHA da fonte, SHA do Design System, arquitetura, versão Node e contagem exata de testes/suítes aprovados, falhos e pendentes.
- O build falha fechado se a proveniência estiver ausente/inválida, a arquitetura não for ARM64 ou a suíte não terminar sem falhas; o relatório não substitui homologação visual/funcional após instalação.
- Testes unitários para validação do relatório de build e sua proveniência.

### Alterado
- Dockerfile do add-on passa a gerar dist/build-evidence.json somente após build do Design System, suíte Vitest e compilação TypeScript/Vite concluídos.

## [0.1.0-dev.27] - 2026-11-26

### Adicionado
- **Fase 6B: Protocolo de Comunicação de Agentes e Centro de Comando**:
  - Especificação formal do protocolo v1.0 em `docs/PROTOCOLO-AGENTES.md`.
  - Labels padronizadas de ciclo de vida criadas no GitHub (`agente:inicio`, `agente:atualizacao`, `agente:conclusao`, `agente:impedimento`, `agente:bastao`).
  - Workflow draft versionado `agent-event-router` no repositório `n8n-plataforma` para ingestão assíncrona de eventos via webhook.
  - Endpoints backend `POST /api/v1/agent-events` (com validação de schema, permissão restrita e idempotência por `event_id` UUID) e `GET /api/v1/agent-events` (com filtros por projeto, agente e limite).
  - Endpoint backend `GET /api/v1/system-status` consolidando a integridade dos 4 canais de integração.
  - UI como Centro de Comando: nova seção "Centro de comando" com monitoramento de atividade de agentes em tempo real, painel "Estado das Integrações" e simplificação dos formulários manuais do histórico.
  - Suíte de testes `tests/agent-events.test.mjs` (5 testes adicionados).

### Corrigido
- Compatibilidade cross-platform no `server/ledger.mjs`: substituição de flags numéricas literais de Linux por constantes nativas de `node:fs` (`O_CREAT`, `O_WRONLY`, `O_APPEND`, `O_NOFOLLOW`), eliminando falha `ENOENT` em ambientes Windows.
