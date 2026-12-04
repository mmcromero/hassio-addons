## 0.1.0-dev.113
- Issue #19: reutiliza o diretório mTLS administrativo já preparado pelo Portal para o intake owner-only do OpenBao; elimina a dependência de uma segunda identidade/cópia de certificados.

## 0.1.0-dev.112
- Add a read-only internal Project V2 diagnostic endpoint restricted to the configured n8n peer and event-sync allowlist.

## 0.1.0-dev.111 — 04/12/2026
- Kanban: sincronização evento→card protegida por allowlist obrigatória de projeto/repositório, vazia por padrão; adiciona a Issue ao quadro existente de forma idempotente quando ausente e só então movimenta o card.
- Mantém a sincronização desativada por padrão; não cria quadros, não altera colunas e não atua fora dos alvos explicitamente autorizados.

## 0.1.0-dev.110 — 04/12/2026
- Ferramentas: remove o cabeçalho redundante da Central de Mídias no modo integrado e amplia a área útil do frame, preservando o fallback de erro.
- Kanban: sincronização de eventos owner-authored com cards; cursor persistido somente após resultado terminal confirmado.

- Qualificação nativa do monitor compatível com o sandbox do Factory Runner: usa transporte HTTP injetado e instância nova do store, sem abrir loopback nem iniciar subprocessos; mantém asserções de autenticação, rotas, redirects, limites e persistência.
- Preserva o transporte Tailscale read-only preparado em DEV.109; ativação remota permanece desativada até revisão independente e POC ACL/Serve.

## 0.1.0-dev.109 — 04/12/2026

- Issue #19: habilita cadastro manual owner-only de credenciais técnicas no Portal, com segredo gravado no OpenBao e apenas metadados/referência no catálogo.
- Separa o intake manual do DirectRiskGate de grants/consumidores; o swap permanece monitorado e é apresentado como aviso de risco residual.
- Corrige a atualização do catálogo para ignorar timestamps enviados pelo cliente e corrige a leitura do estado do cofre no formulário.

- Prepara o transporte real do monitor pela identidade Tailscale existente: Serve privado em 8443, App Capabilities `monitor:read`, conexão fixada ao IP Tailscale da Forja com SNI/Host verificados, sem Bearer, arquivo de lease, CA privada ou dependência do OpenBao. Funnel 443 preservado; ativação continua opt-in e desativada.

## 0.1.0-dev.108 — 04/12/2026

- Consolida a administração protegida de perfis de credenciais técnicas, o BFF mTLS e o consumidor embarcado segregado, mantendo o Consumidor Direto anterior como fallback até a homologação operacional.
- Preserva a correção aprovada de Iniciar conversa da DEV.107. O monitor da Forja permanece desativado por padrão.
- Candidata destinada ao build ARM64 e à execução integral dos testes pelo Supervisor. Nenhum PAT real é recebido, armazenado ou utilizado nesta etapa.

## 0.1.0-dev.101 — Entrega 3

- Preparação opt-in de identidade sintética local e probe mTLS estritamente autenticado, sem operações administrativas. Opt-ins anteriores, Ingress e credenciais existentes preservados.

## 0.1.0-dev.100 — 02/12/2026

- Issue #12: candidata ARM64 definitiva da Entrega 2, baseada na qualificação integrada QA DEV.99 / OpenBao test.12 / n8n 2.47.3. Admin de credenciais, TLS MCP gerenciado e novos grants permanecem opt-in desativados. Corrige permissões de leitura da configuração pelo usuário do runtime. Preserva os dados e opções anteriores. Sem ativação de credenciais reais.

## 0.1.0-dev.97 — 02/12/2026

- Issue #17: disponibiliza configuração opt-in de grants por hash no Supervisor e acesso interno restrito ao peer n8n já configurado, desligado por padrão. Preserva Ingress, tokens e quadros. Journal dedicado com permissões restritas. Não habilita grants de produção.

## 0.1.0-dev.96 — 02/12/2026

- Corrige o teste obsoleto do catálogo de credenciais após a transição para OpenBao (Issue #12), mantendo a proibição de armazenamento de segredos no Portal. DEV.95: 263/264 testes aprovados no Supervisor, incluindo todos os novos testes Kanban da Issue #17.

## 0.1.0-dev.95 — 02/12/2026

- Issue #17: integração inicial MCP Kanban no backend, desativada por padrão; testes de escopo, journal e autenticação no build Supervisor. Inclui atualização textual OpenBao da branch, sem instalar ou ativar OpenBao.

## 0.1.0-dev.94 — 02/12/2026

- Preserva o seletor universal no cabeçalho; explicita em testes que Ferramentas não depende da carga inicial do GitHub. Correção dos dois gates DEV.93.

## 0.1.0-dev.93 — 02/12/2026

- Seção Ferramentas, registro declarativo e piloto Central de Mídias com handshake Ingress e frame restrito; acesso independente preservado. Homologação real pendente.

## 0.1.0-dev.92 — 02/12/2026

- Issue #6: atualiza a lista declarativa de inventário do Supervisor com os seis apps instalados após a lista original (40 slugs verificados via HA-MCP). Preserva o papel default, mappings e o bridge somente leitura; novos apps ainda exigem atualização declarativa.

## 0.1.0-dev.91 — 01/12/2026

- Remove somente a seção redundante Repositórios de origem da Visão geral (Issue #12). Preserva indicadores e cards, bem como os recursos dos projetos.
- Adiciona teste de regressão dirigido.

## 0.1.0-dev.90 — 01/12/2026

- Corrige as duas falhas identificadas no build Supervisor da DEV.89: um teste de UI ainda esperava o endpoint antigo e a fixture do limite global de Issues usava datas repetidas, tornando incorreta a expectativa de ordenação.
- Mantém a consulta atual de Issues abertas, exclusão de Pull Requests, resumo das pendências, seleção explícita do proprietário e aviso correto de itens omitidos.
- Testes, TypeScript/Vite e build ARM64 serão reexecutados no Supervisor; ainda não executados nesta candidata.

## 0.1.0-dev.89 — 01/12/2026

- Substitui a escolha automática da Issue mais recente por uma consulta atual de todas as Issues abertas dos repositórios consultados do projeto.
- Exclui Pull Requests; pagina até completar a consulta, falhando de forma fechada se exceder o limite de segurança ou houver erro.
- Inclui número, título, repositório, link, estado, datas, labels e resumo curto da descrição de cada pendência.
- Instrui o novo agente a apresentar as opções e perguntar ao proprietário qual assunto deseja continuar, sem priorizar automaticamente uma Issue.
- Informa explicitamente quando há mais Issues ou repositórios do que cabem no contexto inicial; não declara cobertura completa indevidamente.
- Preserva os dois botões, o indicador de carregamento, a aba temporária e o bloqueio contra contexto antigo.
- Corrige a contagem global de Issues omitidas quando há várias dezenas distribuídas entre repositórios: o resumo agora contabiliza também as Issues recebidas mas não exibidas pelo limite de 30 itens.
- DEV.89 foi publicada no catálogo (commit `3a1ef07819c1f83989079473a7ae4c23af0c6440`), mas o build Supervisor parou no Vitest: 252/254 testes passaram e 2 falharam. A versão não foi instalada; DEV.88 permaneceu em execução.

## 0.1.0-dev.88 — 01/12/2026

- Corrige duas asserções de regressão que ainda esperavam o antigo link síncrono; agora verificam os botões assíncronos com consulta atual da Issue e a posição junto ao título.
- Mantém a consulta atual ao GitHub, o loading nativo do Design System e a aba temporária da DEV.87.
- A DEV.87 não foi instalada: o build ARM64 foi interrompido por essas duas asserções antigas (243/245 testes aprovados).

## 0.1.0-dev.87 — 01/12/2026

- Altera os dois atalhos **Iniciar conversa** para consultar diretamente no GitHub a Issue mais recente por data de criação de cada repositório do projeto, no momento do clique.
- Usa endpoint específico e sem cache, sem forçar a atualização completa do Portfólio.
- Exibe o estado de carregamento do Design System junto ao botão e reserva uma aba temporária para evitar bloqueio de pop-ups.
- Só abre o ChatGPT depois de validar a resposta atual; falha de consulta ou popup bloqueado não reutiliza Issue antiga nem abre conversa com contexto desatualizado.
- Adiciona testes para Pull Requests, paginação, ausência real de Issues e falha fechada por repositório.

## 0.1.0-dev.86 — 01/12/2026

- Corrige a persistência do cache GitHub: cria `/data/portal-cache` como diretório dedicado, atribui acesso somente ao usuário não-root `portal` e define explicitamente `PORTAL_GITHUB_CACHE_PATH`.
- Preserva o restante de `/data` e os arquivos persistentes existentes; não altera permissões recursivamente.
- Recusa diretório/arquivo de cache que seja symlink ou tipo inesperado.
- Adiciona regressão para o preparo seguro do cache e validação `bash -n` no build ARM64.

- Persiste snapshots parciais utilizáveis quando ainda não existe um snapshot completo; uma atualização parcial nunca substitui um snapshot completo já salvo.
- Registra nos logs do Supervisor leituras de cache HIT/MISS, idade, duração, quantidade de projetos/repositórios, qualidade do snapshot e resultado/erro da persistência.
- Mantém o último snapshot utilizável em memória quando uma atualização falha ou retorna dados incompletos.
- Adiciona testes para persistência parcial, proteção do snapshot completo e reutilização do cache em um novo processo.

- Persiste o último snapshot válido do GitHub no volume `/data` e o reutiliza imediatamente após reinícios.
- Quando o snapshot está vencido, mostra os dados disponíveis e atualiza o GitHub em segundo plano; **Atualizar GitHub** continua forçando uma leitura nova.
- Remove a coleta histórica sequencial de todos os projetos na abertura do Portfólio. Os cards usam resumos locais do ledger; a coleta completa ocorre ao abrir o projeto.
- Adiciona endpoint local de resumos para carregar timeline e homologações em uma única leitura do ledger.
- Agrupa a persistência de eventos históricos em lote, mantendo deduplicação, hash encadeado e escrita append-only.
- Restaura o helper compartilhado de abertura de conversas, preservando a mesma construção de links nos cards e na Central do Projeto.
- Restaura o helper visual `projectLogoMarkup` usado pelos cards e pela Central do Projeto; adiciona teste para impedir remoção acidental.
- Corrige a asserção desse teste para usar trechos literais simples, sem escape inválido.
- Adiciona testes de cache persistente, resumos locais, coleta sob demanda e gravação em lote.

## 0.1.0-dev.80 — 01/12/2026

- Bloqueia a interação com o Portal durante a primeira consulta ao GitHub.
- Exibe uma camada central com indicador de carregamento, fundo desfocado e mensagem explícita.
- Mantém o App Shell inacessível por mouse, toque e teclado até o primeiro snapshot ficar disponível.
- Mantém o Portal disponível durante atualizações manuais posteriores, sem bloquear dados já carregados.
- Adiciona testes de regressão para o bloqueio inicial, acessibilidade e comportamento visual.

## 0.1.0-dev.79 — 29/11/2026

- Reposiciona **Iniciar conversa** para dentro da linha do título do projeto, imediatamente ao lado do nome, eliminando o espaço flexível que o empurrava para a extremidade direita.
- Mantém o mesmo link/contexto e o destaque visual do botão; em telas estreitas, o botão pode quebrar para a linha seguinte sem ocupar artificialmente toda a largura.
- Preserva App Shell, seletor universal, sidebar, footer, abas e demais operações.
- Acrescenta teste de regressão para a proximidade entre título e botão.

## 0.1.0-dev.78 — 29/11/2026

- Adiciona o botão destacado **Iniciar conversa** no cabeçalho interno da Central do Projeto, ao lado da identificação do projeto.
- Reutiliza o mesmo construtor de contexto e URL dos cards da Visão Geral/Portfólio; os dois atalhos abrem uma nova conversa no ChatGPT com o mesmo resumo, repositórios e Issues.
- Mantém o cabeçalho universal do App Shell, o seletor abaixo do título, sidebar, footer e navegação global sem alterações.
- Ajusta o botão para ocupar a largura disponível em telas estreitas e adiciona regressão para garantir o uso do construtor compartilhado.
- Candidata de desenvolvimento; testes/build e publicação ainda não executados.

## 0.1.0-dev.77 — 29/11/2026

- Corrige a regressão da DEV.76: o seletor universal permanece imediatamente abaixo do título do cabeçalho em **todas** as rotas, não somente na Central do Projeto.
- Mantém o mesmo App Shell e a mesma posição do seletor ao navegar entre Visão Geral, Portfólio, cadastro e Central do Projeto; somente o título da página muda.
- Preserva as melhorias aprovadas do Kanban DEV.75: barra unificada, colunas altas e rolagem interna/horizontal.
- Acrescenta teste de regressão que exige o seletor dentro da área do título e impede sua volta para a área de ações ou condicionamento por rota.

## 0.1.0-dev.76 — 29/11/2026

- Corrige regressão visual da DEV.75: cabeçalho único e universal em todas as rotas, com seletor de projeto, status de conexão e ação Atualizar GitHub na mesma posição.
- Remove a variante `project-focused` e os overrides de altura/alinhamento exclusivos da Central do Projeto; somente o texto do título muda conforme a tela.
- Acrescenta teste de regressão que impede variantes de cabeçalho por rota e preserva os testes das melhorias do Kanban DEV.75.
- Mantém barra do Kanban unificada, colunas mais altas e rolagem vertical/horizontal responsiva.

## 0.1.0-dev.74 — 29/11/2026

- Corrige a asserção da regressão de UI introduzida na dev.73: o render usa `state.setup.action` após a guarda de existência, sem optional chaining.
- A primeira tentativa de build ARM64 da dev.73 executou 217 testes: 216 aprovados e 1 falhou exclusivamente por essa expectativa incorreta do teste; a imagem não foi construída nem instalada. O add-on anterior permaneceu iniciado.
- Mantém as correções do Kanban otimista, ordenação antes do card-alvo, bloqueio de movimentos concorrentes, rollback e uso exclusivo de Projects V2 existentes.
- Supervisor executará novamente a suíte Vitest completa e o build TypeScript/Vite/ARM64 nesta candidata.

## 0.1.0-dev.73 — 29/11/2026

- Restaura a movimentação e reordenação otimistas do Kanban: o card aparece imediatamente no destino com indicação de confirmação pendente.
- Bloqueia movimentos concorrentes enquanto o GitHub grava; em falha, restaura o snapshot e preserva a mensagem de erro após a releitura.
- Corrige a semântica de arrastar sobre um card (inserção antes do alvo) e soltar no fim de uma coluna, inclusive vazia.
- Adiciona testes de ordenação de drop e regressões da interface para estado pendente, bloqueio global, rollback e feedback.
- Reforça a decisão de reutilizar Projects V2 existentes: o Portal não cria novos quadros automaticamente e oferece o link de Projects do repositório quando não encontra um.
- Suíte completa Vitest e build TypeScript/Vite serão executados pelo Supervisor durante a atualização ARM64; não declarar homologação visual/funcional sem ensaio pelo Ingress.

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
- Verifica identidade, acesso ao repositório privado, leitura de Projects e associação GraphQL.
- Preserva erros GraphQL parciais; não retorna tokens, não altera quadros e não amplia permissões.
- Protege o endpoint por Ingress e Origin same-origin e adiciona testes de regressão.

## 0.1.0-dev.67 — 29/11/2026

- Corrige as duas allowlists HTTP do backend para permitir o POST same-origin de preparação automática do Kanban pelo Ingress.
- Centraliza a política de rotas POST permitidas e adiciona teste de regressão para a rota `/api/v1/kanban/ensure`.
- Mantém as demais rotas, a validação Origin same-origin e o acesso exclusivo pelo Ingress.

## 0.1.0-dev.64 — 29/11/2026

- Adiciona a aba Kanban na Central do Projeto com leitura, movimentação/reordenação de cards e gerenciamento seguro de colunas GitHub Projects V2.
- Exibe detalhes de Issues e permite criar rascunhos; mantém edição de conteúdo da Issue no GitHub.
- Adiciona credencial opcional `github_projects_token`, separada dos tokens de leitura e cadastro.
- Corrige o teste de arquitetura para reconhecer config.yaml na raiz do pacote de distribuição.

## 0.1.0-dev.62 — 29/11/2026

- Exibe também a finalidade e o local de configuração nos cards de credenciais, além dos demais metadados.
- Corrige expectativas de auditoria para refletir a ordem cronológica inversa (alteração mais recente primeiro).
- Ajusta a busca automatizada para validar correspondência em consumidores, sem colisão com campos herdados do registro de exemplo.

## 0.1.0-dev.61 — 29/11/2026

- Adiciona o catálogo global de credenciais com pesquisa, filtros, projetos associados, consumidores, validade, situação e histórico de alterações.
- Mantém valores secretos exclusivamente no Vaultwarden; o Portal registra somente metadados e a referência do item, sem campos de senha/token/chave.
- Adiciona persistência própria em /data com escrita atômica, permissões 0600 e auditoria encadeada por SHA-256.
- Bloqueia campos desconhecidos, conteúdo com padrões comuns de segredos e URLs de revogação com parâmetros.
- Expõe API de leitura e gravação protegida pelo Ingress e Origin same-origin.
- Adiciona testes de persistência, integridade, concorrência, validação e interface mobile-first.

## 0.1.0-dev.60 — 28/11/2026

- Adiciona ações rápidas Cadastrar e Descadastrar diretamente na lista de repositórios do Portfólio.
- Cadastro rápido cria o marcador na branch padrão com ID/nome derivados do repositório, descrição do GitHub (ou fallback factual) e domínio padrão Tecnologia.
- Reutiliza metadados de projeto existente quando ID e nome coincidem; gera ID livre com sufixo numérico em caso de colisão.
- Descadastro é reversível: atualiza somente project.enabled=false, preserva o JSON e usa o SHA atual do marcador para evitar sobrescrever mudanças concorrentes.
- Reativação de marcador desativado preserva os metadados originais e grava enabled=true.
- Mantém cadastro manual, credenciais de leitura/escrita separadas e proteções de Ingress/Origin.
- Acrescenta testes para criação rápida, reativação, descadastro, preservação de metadados, SHA e ausência de token de escrita.

## 0.1.0-dev.59 — 28/11/2026

- Restaura a listagem de repositórios GitHub no Portfólio, separando repositórios já cadastrados, ainda não cadastrados e outros estados.
- Restaura o acionamento do formulário de cadastro manual pelo botão Cadastrar projeto.
- Carrega o catálogo ao abrir o Portfólio, entrar diretamente na rota de cadastro ou retornar pela navegação.
- Adiciona testes de regressão para a listagem e o fluxo de cadastro.

## 0.1.0-dev.58 — 28/11/2026

- Corrige a própria asserção do teste mobile: a ordem é verificada entre o último override responsivo e a regra de cabeçalho que ele deve sobrepor.
- A dev.57 não foi instalada porque a nova asserção falhou; a falha era do teste de ordem, não uma falha adicional identificada no CSS.
- Mantém o ajuste responsivo da dev.57: uma coluna, cabeçalho/topbar na primeira linha, navegação horizontal na segunda, conteúdo na terceira e footer na quarta em larguras até 900px.

## 0.1.0-dev.57 — 28/11/2026

- Corrige a cascata responsiva introduzida na dev.56: a regra global da navegação deixa de sobrescrever o breakpoint mobile.
- Em larguras até 900px, App Shell usa uma coluna; header/topbar, navegação horizontal, conteúdo e footer recebem explicitamente as linhas/colunas corretas.
- Corrige o cabeçalho da Visão Geral, que mantinha `grid-column:2` depois da redução para uma coluna.
- Adiciona teste de regressão que verifica a ordem da regra mobile após as regras desktop do cabeçalho e a posição das quatro regiões.
- Preserva os estilos desktop, a marca, o cabeçalho aprovado e o snapshot fixado do Design System.

## 0.1.0-dev.56 — 28/11/2026

- Corrige a regressão de teste da dev.55: a asserção de navegação agora exige sidebar persistente/sticky em vez do comportamento antigo de fluxo relativo.
- Mantém o contrato global único do App Shell em todas as rotas, inclusive dentro de projetos.

## 0.1.0-dev.55 — 28/11/2026

- Corrige a regressão da Central do Projeto: o menu global não é mais ocultado ao entrar em um projeto.
- Remove a grade especial de uma coluna que deslocava o cabeçalho e eliminava a coluna da navegação.
- Todas as rotas reutilizam o mesmo App Shell: header, navegação lateral e footer permanecem nas mesmas regiões; somente o conteúdo de main é atualizado.
- Sidebar mantém a coluna, altura e comportamento sticky globais também dentro de projetos.
- Atualiza testes de regressão para proibir ocultação da navegação e overrides estruturais específicos da Central do Projeto.

## 0.1.0-dev.54 — 28/11/2026

- Reverte integralmente a alteração indevida de largura, padding, margens e posicionamento global do App Shell introduzida na dev.53.
- Preserva os espaçamentos laterais anteriores.
- Corrige somente os cards de integração: o Design System move os elementos para `.ds-card-body`; a disposição horizontal agora é aplicada ao contêiner correto, evitando ícones e textos encavalados.
- Atualiza teste de regressão para verificar o layout horizontal do conteúdo dos cards e manter os valores de espaçamento anteriores.

## 0.1.0-dev.53 — 28/11/2026

- Corrige o grid do App Shell no desktop: sidebar com largura explícita de 233px, ocupando a primeira coluna e toda a altura disponível.
- Remove o padding externo conflitante do host `ds-app-shell.workspace.shell`, que comprimia a coluna da navegação e aproximava o conteúdo da borda.
- Reposiciona header, main e footer explicitamente na segunda coluna, preservando a composição aprovada e o comportamento responsivo.
- Adiciona regressões CSS para largura da sidebar, reset do host e posicionamento do conteúdo.

## 0.1.0-dev.52 — 28/11/2026

- Corrige a asserção do teste de layout para refletir a atribuição dinâmica da classe topbar no elemento header.
- Mantém a recuperação da composição aprovada do cabeçalho e dos ícones SVG das integrações, sem alterar as APIs e o contexto funcional.

## 0.1.0-dev.51 — 28/11/2026

- Recupera a composição do cabeçalho global do protótipo aprovado: kicker e título à esquerda; seletor, estado de conexão e ação Atualizar GitHub à direita.
- Recupera os quatro ícones SVG das integrações (GitHub, Supervisor/layers, n8n/network, Protocolo de Agentes/bot) e os ícones de confirmação.
- Recupera a composição horizontal e as dimensões dos cartões de integração, mantendo os valores dinâmicos reais do Portal.
- Preserva a navegação contextual, as APIs, os dados e os componentes funcionais já existentes.

## 0.1.0-dev.50 — 28/11/2026

- Preserva integralmente o CSS aprovado do cabeçalho, restaurado da baseline dev.48.
- Mantém a correção estrutural mínima: App Shell sem limite de largura/centralização e gap de 24px entre sidebar e conteúdo.
- Mantém a largura original da sidebar (13,25rem), sem alterar padding, margem, alinhamento interno ou tipografia do cabeçalho.
- Teste de regressão verifica explicitamente a preservação do espaçamento original do cabeçalho.

## 0.1.0-dev.49 — 28/11/2026

- Corrige o App Shell para ocupar toda a largura disponível, elimina centralização estreita e espaços laterais desperdiçados.
- Sidebar alinhada ao topo e com altura mínima de viewport; gap explícito de 24px entre navegação e conteúdo.
- Conteúdo recebe espaçamento lateral consistente; layout responsivo preservado em telas menores.
- Corrige o rótulo de versão exibido no cabeçalho para acompanhar a versão publicada.

# Changelog

## 0.1.0-dev.48 — 28/11/2026
- Ajusta o teste arquitetural para verificar a chamada real `git status --porcelain=v1` do empacotador, sem exigir uma string de comando inexistente.
- Mantém o empacotador e os scripts incluídos no pacote e no contexto de testes do Supervisor.

# Changelog

## 0.1.0-dev.47 — 28/11/2026
- Inclui `scripts/` no pacote e no estágio de testes do Supervisor, permitindo que o teste arquitetural valide o empacotador oficial dentro da imagem de build.
- Corrige a falha da candidata dev.46: `tests/build-architecture.test.mjs` precisava ler `scripts/package-addon.mjs`, ausente no artefato.
- Mantém o build, testes e compilação do frontend no Supervisor ARM64.

# Changelog

## 0.1.0-dev.46 — 28/11/2026
- Corrige o foco após navegação entre telas para não disparar rolagem automática do navegador; preserva a posição visual ao trocar de rota.
- Adiciona regressão automatizada para impedir o retorno do salto de rolagem.
- Aguardando execução da suíte, build e homologação visual no Home Assistant.


## 0.1.0-dev.43 — 27/11/2026
- Centraliza homologações, evidências, decisões/histórico e recursos no contexto de cada projeto.
- Adiciona seletor universal de projeto e rotas recarregáveis, com filtros no backend para registros e missões.
- Mantém Missões, Automações, Ambientes e Agentes como áreas globais, com filtro contextual.
- Adiciona links diretos ao GitHub nos cards e links de recursos do repositório; inclui inventário inicial Cloudflare/Artesão Digital com proveniência e data de observação.
- Adiciona testes de navegação e isolamento por projeto.

## 0.1.0-dev.42 — 27/11/2026
- Gera relatório JSON do build ARM64 somente após a suíte Vitest, o build do Design System e a compilação TypeScript/Vite concluírem com sucesso.
- Vincula o relatório ao SHA do Portal, SHA do Design System, versão do add-on, digest do lockfile, arquitetura e versão Node.
- Exibe na área Homologações a contagem real de testes/suítes aprovados, falhos e pendentes, sem converter build em homologação funcional.
- Adiciona testes para validação estrita da proveniência e do resultado do build.

## 0.1.0-dev.41 — 27/11/2026
- Na tela Cadastrar projeto, lista os repositórios já cadastrados primeiro.
- Agrupa separadamente os repositórios ainda disponíveis para cadastro e os que estão em outros estados (marcador inválido/desativado, arquivado ou indisponível).
- Aplica a mesma ordem no seletor do formulário; repositórios já cadastrados continuam desabilitados para evitar cadastro duplicado.
- Ordena alfabeticamente dentro de cada grupo e não altera os dados recebidos do GitHub.
- Adiciona testes unitários para prioridade, estabilidade dos dados e grupos apresentados na interface.

# Changelog

## 0.1.0-dev.40 — 27/11/2026
- Acrescenta ao contexto de nova conversa a última Issue criada em cada repositório relacionado: número, título, estado, link, datas de criação e atualização.
- Orienta o agente a abrir a Issue e ler seus comentários antes de iniciar o trabalho, confirmando se ela continua sendo a mais recente.
- Distingue repositório sem Issues de consulta indisponível; não declara ausência quando a consulta falha ou a primeira página está ocupada por Pull Requests.
- Obtém a Issue mais recente pela API de Issues do GitHub, sem depender da Search API.
- Adiciona testes para composição do prompt e descoberta da Issue.

# Changelog

## 0.1.0-dev.39 — 27/11/2026
- Adiciona link “Conversar sobre este projeto” em todos os cards.
- Abre uma nova conversa no ChatGPT Web com resumo limitado do projeto, status, justificativa, idade e referências GitHub.
- Não inclui credenciais, tokens ou conteúdo privado dos repositórios; orienta o ChatGPT a verificar acesso antes de assumir que pode ler repositórios privados.
- Limita o tamanho do contexto e a quantidade de repositórios para evitar URLs excessivamente longas.
- Adiciona testes unitários para composição, codificação e limites do prompt.

# Changelog

## 0.1.0-dev.38 — 27/11/2026
- Adiciona etiqueta automática de ciclo de vida aos cards: EM DESENVOLVIMENTO, EM TESTE, HOMOLOGADO, FINALIZADO e CANCELADO.
- Usa commits, Pull Requests não rascunho, workflows ativos, releases prévias, homologações PASS e eventos terminais explícitos.
- Exibe STATUS NÃO IDENTIFICADO quando as evidências não permitem classificação segura.
- Adiciona registro explícito de cancelamento no histórico do projeto; finalização e cancelamento são estados terminais distintos.
- O contador de idade congela também no cancelamento.
- Adiciona testes unitários para classificação, precedência e desfechos.

# Changelog

## 0.1.0-dev.37 — 26/11/2026
- Exibe a idade em dias nos cards de todos os projetos, reutilizando a timeline histórica existente.
- Carrega os históricos de forma sequencial; atualiza os contadores automaticamente a cada minuto.
- Usa somente inícios confirmados ou estimados; marca estimativas com ≈ e não calcula idade quando a confiança é desconhecida.
- Congela o contador em encerramento explícito registrado no ledger.
- Adiciona testes unitários para início confirmado, estimado, desconhecido, ausência de início e encerramento.

## 0.1.0-dev.36 — 26/11/2026
- Corrige o fixture do teste multi-projeto para extrair owner/repository sem incluir o sufixo do endpoint.
- Mantém a implementação da timeline e toda a cobertura de segurança; repetir o build/testes no Supervisor ARM64 antes de homologar.

## 0.1.0-dev.35 — 26/11/2026
- Implementa histórico cronológico por projeto com coleta GitHub incremental, persistência append-only e deduplicação no ledger existente.
- Registra criação de repositório, primeiro commit, primeira Issue/PR, primeira release e marcos significativos com links e confiança explícita.
- Agrega dias ativos por data local de São Paulo, sem exibir cada commit; preserva cursor por repositório e sinaliza histórico parcial.
- Exibe início, existência, período com atividade, dias ativos e tempo desde o último marco; contador atualiza automaticamente a cada minuto.
- Permite registrar encerramento explícito e congelar o contador; não infere encerramento por inatividade.
- Adiciona testes para evidências, paginação, atualização incremental, início desconhecido, múltiplos projetos, BRT, deduplicação e encerramento. A primeira construção no Supervisor executou 82 testes: 81 passaram e 1 falhou por erro no fixture de caminho do cenário multi-projeto; a correção está na dev.36.

## 0.1.0-dev.33 — 26/11/2026
- Adiciona seção Missões para cadastrar e consultar prompts de ativação.
- Adiciona API `GET/POST /api/v1/missions` e persistência append-only no ledger com estado inicial `received`.
- Valida prompts, bloqueia padrões conhecidos de credenciais e preserva prompts UTF-8 de até 8.000 caracteres.
- Adiciona testes de persistência, limites, UTF-8, preservação do prompt e integração arquitetural. Testes/build desta versão ainda não executados.

## 0.1.0-dev.27 — 26/11/2026
- Implementa a Fase 6B: Protocolo de Comunicação de Agentes e Portal como Centro de Comando.
- Corrige compatibilidade de abertura cross-platform do ledger NDJSON (`O_CREAT` / `O_APPEND` / `O_WRONLY`).
- Adiciona rotas backend `/api/v1/agent-events` (POST com idempotência via UUID e GET filtrado) e `/api/v1/system-status`.
- Adiciona nova seção "Centro de comando" e painel "Estado das Integrações" na interface web.
- Suíte expandida para 50 testes automatizados, todos aprovados.

## 0.1.0-dev.26 — 26/11/2026
- Corrige a tipagem do tipo de registro enviado pela interface; a compilação TypeScript volta a validar o formulário do ledger.
- Mantém a suíte com 45 testes aprovados no build ARM64.


## 0.1.0-dev.25 — 26/11/2026
- Corrige quebra literal `\\n` na declaração do ledger em `src/main.ts`, que interrompia o TypeScript.
- Mantém os 45 testes da suíte e permite prosseguir ao build Vite.


## 0.1.0-dev.24 — 26/11/2026
- Corrige as flags de abertura do ledger; permissões de arquivo passam como modo, sem O_EXCL acidental.
- Corrige os dois casos de teste que falharam no build ARM64 dev.23.


## 0.1.0-dev.23 — 26/11/2026
- Entrega o módulo de homologações, evidências e decisões com histórico append-only e integridade SHA-256.
- Inclui API e interface do ledger; a suíte completa será executada no build ARM64 do Supervisor.


## 0.1.0-dev.22 — 26/11/2026
- Corrige os testes arquiteturais após a inclusão dos quatro indicadores n8n.
- Ajusta a localização do `run.sh` no pacote de distribuição, compatível com a raiz usada pelo Docker build.


## 0.1.0-dev.21 — 26/11/2026
- Inicia a Fase 4 com conector n8n somente leitura para workflows e metadados de execuções.
- Adiciona opções protegidas independentes para URL base e API key n8n; nenhuma credencial é enviada ao frontend.
- Acrescenta a seção Automações n8n com estados, contagens e últimas execuções sem dados internos.


## 0.1.0-dev.20 — 26/11/2026
- Corrige a integração Supervisor: o papel `default` não autoriza `/v2/apps/status` (403 confirmado em produção).
- Substitui a listagem global por consultas GET allowlisted `/addons/{slug}/info`, compatíveis com papel `default`, usando lista declarativa de slugs conhecidos.


## 0.1.0-dev.19 — 26/11/2026
- Corrige a asserção da suíte de build: a tela contém quatro indicadores na visão geral e quatro no inventário Home Assistant.


## 0.1.0-dev.18 — 26/11/2026
- Adiciona inventário read-only de apps Home Assistant pelo endpoint Supervisor v2 `/apps/status`, usando papel `default`.
- Isola o token Supervisor em processo bridge local; o BFF principal permanece sem a credencial.
- Inclui vínculo declarativo entre add-ons e projetos e exibe estado/versões na seção Ambientes.
- Adiciona testes de normalização, allowlist e isolamento de credenciais.


## 0.1.0-dev.17 — 26/11/2026
- Inclui `config.yaml` no contexto de build do Supervisor para que os testes de segurança validem o manifesto efetivamente distribuído.
- Mantém a validação do manifesto, do entrypoint e das permissões sem retirar testes.


## 0.1.0-dev.16 — 26/11/2026
- Corrige os testes de segurança do cadastro para localizar os arquivos de configuração e entrypoint tanto no checkout-fonte quanto no pacote distribuído.
- Mantém a suíte executada no build real do Supervisor, sem retirar os testes de segurança.


## 0.1.0-dev.15 — 26/11/2026
- Adiciona cadastro controlado de projetos com criação de `.portal-governanca.json` na branch padrão selecionada.
- Mantém o token de leitura e adiciona credencial de escrita opcional e separada, sem ampliar permissões automaticamente.
- Restringe POST ao Ingress confiável e à origem same-origin; recusa marcador existente e valida consistência do projeto.
- Inclui tela de cadastro, inventário de repositórios e testes de segurança/integração.


## 0.1.0-dev.14 — 26/11/2026
- Mantém o cabeçalho das seções alinhado ao topo entre navegações e posiciona o rodapé no fim da área útil em páginas curtas, sem centralização vertical do workspace.


## 0.1.0-dev.13 — 26/11/2026
- Corrige a identidade visual do Portal usando o ícone oficial compartilhado pelo catálogo; substitui o marcador textual provisório.
- Reorganiza os quatro indicadores da visão geral em blocos verticais com espaçamento e hierarquia tipográfica próprios.
- Inclui os assets públicos da interface no pacote e no estágio de build do Supervisor.
- Corrige a quebra de linha literal acidental no empacotador que impedia sua execução.
- Inclui icon.png e logo.png no estágio de testes do Docker, garantindo que o teste de integridade dos assets execute no Supervisor.

## 0.1.0-dev.12 — 25/11/2026

- Corrige tipagem do snapshot opcional e do getter de projetos identificados; TypeScript passa a validar o estado vazio e navegação dinâmica.

## 0.1.0-dev.11 — 25/11/2026

- Inclui Dockerfile e entrypoint no contexto de teste do estágio de build para executar as verificações de arquitetura e isolamento.

## 0.1.0-dev.10 — 25/11/2026

- Corrige testes com quebras de linha válidas e rejeita explicitamente prefixos de Ingress com token de sessão divergente.

## 0.1.0-dev.9 — 25/11/2026

- Corrige a separação das instruções COPY no Dockerfile multi-stage; mantém build npm e testes no Supervisor.

## 0.1.0-dev.8 — 25/11/2026\n\n- Remove a dependência de checkout irmão do Design System; inclui snapshot somente leitura no SHA fixado.\n- Move compilação do Design System, testes do Portal e build Vite para estágio multi-stage do Dockerfile executado pelo Supervisor.\n- O pacote de distribuição leva fontes, lockfile e proveniência; a imagem runtime recebe somente o frontend compilado e backend.\n- Mantém testes, validações de segurança, identidade e Ingress.\n\n## 0.1.0-dev.7 — 25/11/2026

**Estado:** candidata na branch `desenvolvimento`; build/test/package e instalação HA ainda não comprovados.

- Substitui o catálogo estático de quatro projetos pela descoberta opt-in via `.portal-governanca.json`.
- Lista os repositórios do proprietário autorizado, examina a raiz da branch padrão e ignora os que não possuem o marcador.
- Agrupa repositórios pelo mesmo `project.id`; não inclui projetos desativados.
- Exibe estado vazio quando nenhum projeto foi identificado.
- Mantém GitHub somente leitura e token exclusivamente no servidor.

## 0.1.0-dev.5 — 25/11/2026

- Inclui `icon.png` quadrado e `logo.png` horizontal, conforme o padrão de apresentação dos apps Home Assistant.
- Empacotador passa a incluir os dois arquivos de identidade no artefato de distribuição.
- Não altera o runtime nem as permissões do Portal.

## 0.1.0-dev.4 — 25/11/2026

- Remove `ingress_entry: /` redundante: a página inicial já está na raiz e o Supervisor acrescenta esse valor ao URL base, produzindo uma barra duplicada.
- Mantém Ingress na porta 8099, sem publicar portas no host.

## 0.1.0-dev.3 — 25/11/2026

- Corrige PATH do processo isolado para localizar Node 22 em /usr/local/bin.
- Mantém whitelist de ambiente e remoção das credenciais Supervisor.

## 0.1.0-dev.2 — 25/11/2026

- Corrige a imagem-base ARM64 para Node 22 Alpine explícita, sem depender de BUILD_FROM.
- Inclui Bash no runtime para executar o entrypoint /app/run.sh.
- Mantém acesso exclusivo por Ingress e permissões mínimas.

## 0.1.0-dev.1 — 25/11/2026

- Primeira configuração de add-on para Home Assistant OS.
- Acesso por Ingress, restrito ao proxy Supervisor.
- Painel administrativo; sem portas externas.
- Token GitHub opcional, somente leitura, por opções protegidas do add-on.
- Sem permissões Supervisor adicionais e sem integração n8n nesta fase.
- Bundle da interface gerado a partir do Design System fixado por SHA e incluído no pacote de distribuição como artefato compilado.


## 0.1.0-dev.8 — 25/11/2026

- Remove a dependência de checkout irmão do Design System; inclui snapshot somente leitura no SHA fixado.
- Move compilação do Design System, testes do Portal e build Vite para estágio multi-stage do Dockerfile executado pelo Supervisor.
- O pacote de distribuição agora leva fontes, lockfile e proveniência; a imagem runtime recebe somente o frontend compilado e backend.
- Não reduz testes nem remove validações de segurança; falhas de npm ci, testes ou build interrompem a construção da imagem.

