## 0.1.79-rc.19 — relatório operacional diário

- Relatório read-only por conta, janela de 24 h, entradas observáveis, respostas aceitas, fila humana e cobertura explícita. Sem conteúdo de mensagem; histórico anterior à medição pode não estar disponível.
- Preserva apresentação e frase humana da versão instalada anterior, regras autoritativas da Central, exclusões, handoff, claim e idempotência. Não altera modo ou envia mensagens.

## 0.1.79-rc.18 — apresentação do Pinkman

- Regra de apresentação (decisão do Marco, 26/12/2026): o Pinkman se apresenta na primeira conversa, depois de 24 h sem mensagens e quando a conversa volta ao automático depois de atendimento humano (painel ou agente). No meio de conversa ativa não repete. Só o recibo já aceito é esquecido; reservas em andamento ficam intactas.
- Correção de registro da rc.17: o modo `all` autoriza respostas a todos os perfis não excluídos; o núcleo e o adaptador respeitam o modo da Central desde 26/12/2026.

## 0.1.79-rc.17 — atendimento por agente autorizado

- Nova API interna `/agente/v1/` para o MCP Universal, só pela rede interna (o proxy público não a expõe e pedidos com cabeçalhos de proxy são recusados): consultar estado, regras e resumo de uma conversa; alterar estado (assumir, aguardar, resolver, retomar automático), adicionar ou remover um perfil de teste ou exclusão e trocar o modo.
- Escopos separados: `agent_read_secret` (leitura) e `agent_write_secret` (escrita), opcionais e diferentes das demais credenciais. Só a conta principal.
- Estado usa `set_handoff` com o agente como autor na auditoria; retomar fecha a fila antiga sem reenvio e resolvido continua diferente de automático.
- Contatos mudam um por vez (`change_contact`), sem regravar listas; o modo muda sem tocar nas listas (`set_mode`). O painel passa a enviar a revisão exibida e não sobrescreve uma mudança mais nova feita por agente ou outra aba.
- Modo `all` continua sem envio real: a Central só autoriza envio em modo de testes e o núcleo Pinkman também. A API informa isso em vez de anunciar produção.
- Nenhum claim, envio, chamada à Meta ou ao n8n, IA ou resposta retroativa.

## 0.1.79-rc.16 — identificação estável na Caixa de entrada

- ID técnico IGSID e cópia sempre disponíveis, sem substituir nome, @usuário ou avatar.
- Histórico de controle informa explicitamente quando não há registros. Nenhuma regra de atendimento ou envio foi modificada.

## 0.1.79-rc.15 — apresentação do Pinkman em teste restrito

- Reserva por conversa e conta antes do envio; não repete a apresentação após aceite ou resultado incerto.
- Preserva as regras atuais de teste, credenciais, histórico e saída por provedor.
- Compatível com o núcleo compartilhado: a apresentação depende de ativação controlada no n8n depois dos dois serviços atualizados. Sem liberação pública.

# 0.1.79-rc.10 — Conta inteira no padrão do estático + escala das barras (Clit)

- Vista "Conta inteira" reconstruída 1:1 no padrão do painel estático (ordem: cabeçalho → 6 KPIs → comparação Atual × Anterior + 3 painéis de barras → Top 5 → melhores posts → melhor horário → público → retomada → rodapé), ligada ao coletor ao vivo; dado indisponível mostra "Indisponível" com "O Instagram não retornou esse dado", nunca 0.
- Escala das barras corrigida em TODAS as áreas do Engajamento: a largura da barra é igual ao percentual exibido ao lado dela — sem escala relativa ao maior valor do grupo. Primeira hora usa o total (ex.: 87 views = 14,7% do total, barra 15%, não 47%); idade/país usam o total (contagem) ou 100 (percentual); Top conteúdo usa a soma das 5 linhas e mostra o %; valor 0 tem largura 0; valor > 0 tem mínimo de 2%. Donuts (origem/seguidores) já eram proporcionais ao total. Verificado localmente com os dados reais alimentados de Capas e Porta Beck.
- Logs de diagnóstico FEEDLINK (rc.8) removidos. Os logs `INSIGHTS_*` da rc.9 ficam — a causa da falha de atualização da conta ainda está por diagnosticar e eles são o instrumento; saem na versão final.
- Verificado localmente: Node `test_engagement_render.cjs` 5 pass; Python `test_editorial_engagement_*` 59 (tests/) + 36 (top-level) pass.

# 0.1.79-rc.9 — Coletor: diagnóstico da falha de atualização (Clit)

- Versão de diagnóstico: registra no log o motivo exato da falha de refresh — `INSIGHTS_RESOLVE` (sem negócio/credencial/consultas), `INSIGHTS_COLLECT` (métrica e tipo de exceção por consulta), `INSIGHTS_GRAPH` (status HTTP e tipo de erro de transporte) e `INSIGHTS_WORKER` (contagens tried/passed/failed). Nunca registra token, URL ou corpo de resposta. Temporária; o diagnóstico sai na versão final.

# 0.1.79-rc.8 — Feed: diagnóstico via LOGGER (Clit)

- Os prints de diagnóstico da rc.7 não chegam ao log do Supervisor (o servidor só registra via `logging`); passa o diagnóstico para `LOGGER.info` no mesmo logger do servidor. Temporária; sai na próxima versão.

# 0.1.79-rc.7 — Feed: diagnóstico do negócio e do vínculo (Clit)

- Versão de diagnóstico: registra no log o negócio resolvido, a falha de `choices` e o passo exato em que `_link_feed_target` falha. Temporária; sai na próxima versão.

# 0.1.79-rc.6 — Feed: resolve o negócio da conta pelo registro (Clit)

- Causa real do 404: a rota do feed não tem negócio na URL, então `request_business()` devolvia o negócio primário, que pode não ser o dono da conta; `_target` rejeitava antes do reparo do vínculo rodar. Agora o feed resolve o negócio que é dono da conta pelo registro e só então chama `choices`/`_link_feed_target`. Remove os prints de diagnóstico da rc.5.

# 0.1.79-rc.5 — Feed: diagnóstico temporário do vínculo (Clit)

- Versão de diagnóstico: registra no log do add-on o passo exato em que `_link_feed_target` falha (credencial, Graph API, legenda, prefixo, linhas do backfill, UPDATE). Os prints são temporários e saem na próxima versão.

# 0.1.79-rc.4 — Feed: tenta os dois hosts da Graph API e prefixo seguro (Clit)

- A confirmação da mídia agora tenta `graph.facebook.com` e, se falhar, o host do modo de login; e o casamento da legenda usa só o prefixo seguro (letras/espaços/pontuação, sem emoji/quebra de linha), para o LIKE não depender de como o emoji foi gravado.

# 0.1.79-rc.3 — Feed: confirma a mídia no host certo da Graph API (Clit)

- A verificação da mídia no `_link_feed_target` usava o host do modo de login (`graph.instagram.com`), que não serve o objeto da mídia; passa a usar `graph.facebook.com`, o mesmo host que o publicador usa para ler mídias. Sem isso, o feed continuava devolvendo 404 mesmo com o vínculo corrigível.

# 0.1.79-rc.2 — Corrige o vínculo post ↔ media_id (Clit)

- O feed (POST /panel/insights/feed) devolvia 404 "Insights target unavailable" para o post de hoje (Capas, Dg0s1skCbp0, media 18113584300897831): a publicação está no painel, mas o registro no banco não estava vinculado ao media_id do Instagram, então `published_targets` não a incluía. Causa raiz: o caminho `confirm` da publicação (retomada após queda entre o `publish` da Meta e o save local) marcava o post como publicado sem `remote_id`.
- Correção do vínculo em dois pontos: (1) no `handle_feed`, quando o `remote_id` não está nos alvos publicados, a Central confirma a mídia na Graph API (id/legenda/permalink, sem depender de insights) e, havendo uma única publicação correspondente pela legenda, grava o `remote_id` no registro — só então aceita o feed; nada ambíguo é vinculado e nada é aceito sem a confirmação. (2) no publicador, a fase `confirm` agora recupera o media_id listando as mídias recentes e casando a legenda, em vez de publicar sem ele; se não houver casamento único, mantém o comportamento anterior.
- Verificado localmente: 27 testes de publicação (inclui novo teste de recuperação por legenda) e 52 de engajamento, todos passando; suíte completa do Dockerfile pendente do build no Supervisor.

# 0.1.79-rc.1 — Engajamento: visual igual ao protótipo + Clit como API (Clit, branch local, não publicada)

- Diagnóstico do post de hoje (Capas, Dg0s1skCbp0): o painel já lista o post — a descoberta funciona. Ao selecionar, os dados não carregam porque o coletor (Graph API) ainda não tem amostras para o media_id 18113584300897831: post com poucas horas, e a Meta documenta lag de até 48h. Os dados existem no Instagram (confirmado via instagram-cli: Views 679, espectadores 279, 21 interações) — é exatamente o vão que a ingestão abaixo cobre. Sem mexer no coletor nem na credencial.
- Visual do painel refeito para igualar o protótipo `acompanhamento-porta-beck`: fundo #0d0d0d, painéis #161616/#1c1c1c, amarelo #FFD400, Barlow Condensed nos títulos e números, ordem das seções igual (cartão do post → números gerais → o que as pessoas fizeram → primeira hora → de onde vieram as views → quem viu → leitura rápida → nota de fonte). Sem inventar valores: sem dado, aparece "Ainda sem dados".
- "Clit como API": novo endpoint POST /panel/insights/feed, autenticado pela chave `insights_feed_api_key` (opção do add-on, mínimo 32 caracteres; sem chave configurada, o endpoint fica desativado). Recebe um documento validado por post (métricas, primeira hora em 4 buckets de 15 min, quebras seguidor/não-seguidor, origem, idade/sexo/país) e grava na tabela `engagement_feed`. O `remote_id` precisa ser um post publicado da conta.
- Merge no GET /panel/insights/data: dado ao vivo do Graph API sempre vence; o dado alimentado preenche só o que a API não entrega por post, marcado com `"source": "clit"` e `fedAt`, e a tela mostra a etiqueta "Via Clit" com a data/hora da alimentação. A chave é definida pelo Marco nas opções do add-on; a Clit guarda a cópia no cofre e alimenta via POST.
- Correção latente registrada (não alterada aqui): o caminho `confirm` da publicação marca o post como publicado sem `remote_id`, o que o deixaria invisível para o painel; fica como acompanhamento.
- Verificado localmente: suíte Python + Node (ver RELATORIO.md do build). Sem publicação, sem instalação; a decisão de subir/instalar é do Marco.

# 0.1.78-rc.1 — Engajamento igual ao protótipo Porta Beck (Clit, branch local, não publicada)

- Cartão do post com os 5 produtos do carrossel, link "Ver o post no Instagram" (do registro de publicação) e âncora "Ver a primeira hora".
- Total de interações do post somando as partes; taxa de engajamento (interações por 100 contas alcançadas), com "Ainda sem dados" quando não há base.
- Primeira hora em 4 buckets de 15 min a partir das amostras de views guardadas a cada 15 min; quarto sem amostra aparece como ainda sem dados, não como zero.
- Espectadores passa a mostrar o alcance (contas únicas, estimado — no app aparece como Espectadores), pois a API da Meta não tem métrica `viewers` para mídia.
- Quebra seguidores × não-seguidores da conta (7 dias) e demografia do público engajado da conta (idade, gênero, país, este mês); por post a API não entrega essas quebras, e o painel diz isso na tela em vez de inventar.
- Contas engajadas passa a ser coletada para a conta inteira (7 dias); por post a API não tem a métrica, e o cartão fica em "Ainda sem dados" com explicação.
- Origem das views (Feed × Perfil): a API da Meta não entrega, nem por post nem por conta; a seção existe e explica a limitação. A base de cada quebra é declarada na tela (ex.: Feed 627 + Perfil 3 = 630 no protótipo, não 850).
- "Leitura rápida" calculada dos números reais, com "Ainda sem dados" por leitura quando falta a base.
- Nada muda no coletor de credenciais: o token continua lido da Central Editorial, por conta; nenhum token foi gerado, copiado ou guardado aqui.
- Verificado localmente: 434 testes passando (431 Python + 3 Node). Sem publicação, sem instalação; a decisão de subir/instalar é do Marco.

# 0.1.77-rc.1 — Engajamento (preparação privada, não publicada)

- Painel de conta e publicações com último dado salvo, atualização periódica nativa e botão Atualizar agora.
- Credencial de leitura guardada na conta selecionada em Configurações, separada das credenciais de publicação.
- A coleta diferencia zero e indisponibilidade e separa toques no link da bio dos contatos do perfil.
- Health e logs seguem a versão do manifesto do pacote. Sem alteração no publicador ou nas regras de aprovação.
- Disponibilidade de cada métrica, visual em tela real e instalação aguardam homologação. Não é uma oferta de atualização no Supervisor.

# 0.1.76 — carrossel com horário pela fila editorial privada

- Mantém o único publicador e a aprovação da Central. O agendamento é somente uma reserva enquanto não aprovado.
- Aceita no Drive até 25 MiB por arquivo sem o teto agregado de 4 MiB, mantendo isolamento, integridade e cotas da biblioteca.
- Preserva os ajustes 0.1.69–0.1.75 em planejamento, seletor e vínculo do agente.

# 0.1.75 — seletor não troca mais sozinho para tudoé3d ao entrar no planejamento

- Causa: ao entrar em /panel/workspace sem ?account= (link direto, favorito ou qualquer entrada sem a conta), o espaço padrão era o primeiro em ordem alfabética — "Tudo é 3D" antes de "Umdoislab" — então o seletor mudava sozinho para tudoé3d mesmo com o umdoislab selecionado antes.
- Correção: sem ?account= e sem ?space=, o padrão passa a ser o espaço da conta principal (umdoislab). Entrar com ?account= explícito continua respeitando a conta pedida, então trocar para tudoé3d de propósito segue funcionando.
- Verificado localmente: py_compile OK e 142 testes passando; entrar sem parâmetro (umdoislab), com ?account=umdoislab (umdoislab), com ?account=tudoé3d (tudoé3d) e pelo link da sidebar (umdoislab).

# 0.1.74 — vínculo do agente: aceitar Origin "null" (causa real)

- O diagnóstico da 0.1.73 revelou a causa exata: o navegador envia `Origin: null` (origem opaca) no POST do vínculo, e o servidor rejeitava qualquer Origin diferente do endereço público. Por isso a 0.1.72 (que só tolerava Origin ausente) não resolveu.
- Origin `"null"` passa a ser aceito, assim como Origin ausente e Origin correto. Origin presente e diferente do endereço público continua sendo rejeitado. A proteção real continua sendo o token CSRF, exigido em todo POST.
- Verificado localmente: py_compile OK e 142 testes passando; POST com Origin "null" (303), correto (303) e errado (403).

# 0.1.73 — diagnóstico do "Acesso não permitido" ao vincular o agente

- A 0.1.72 (tolerar Origin ausente) não resolveu: o vínculo continua devolvendo "Acesso não permitido" mesmo com sessão nova. A causa não era o Origin.
- Esta versão só acrescenta diagnóstico: quando um POST é negado, o servidor registra no log qual checagem falhou (origin / csrf / owner / sessão) e o cabeçalho Origin recebido, sem registrar nenhum token ou credencial. Isso identifica a causa exata na próxima tentativa, em vez de adivinhar.
- Verificado localmente: py_compile OK e 142 testes passando.

# 0.1.72 — vínculo do agente parava de funcionar (Origin ausente)

- O botão "Vincular ou substituir agente" sempre devolvia "Acesso não permitido", mesmo com sessão nova e página fresca: o servidor rejeitava todo POST sem cabeçalho Origin, e o proxy reverso (NGINX) não repassa esse cabeçalho ao add-on.
- A checagem de Origin passa a tolerar Origin ausente; Origin presente e diferente do endereço público configurado continua sendo rejeitado. A proteção real continua sendo o token CSRF, que todo POST ainda precisa ter e que um site externo não consegue ler.
- Verificado localmente: py_compile OK e 142 testes passando; POST com Origin correto (303), sem Origin (303) e com Origin errado (403).

# 0.1.71 — corrige o build da 0.1.70 (teste de navegação)

- A 0.1.70 não instalava: o Dockerfile roda a suíte de testes durante o build, e o teste `test_interface_ui.py` esperava o link da sidebar como `/panel/workspace` sem conta. A 0.1.70 passou a carregar a conta no link (`/panel/workspace?account=...`), então o teste falhava e o build do Supervisor abortava.
- Teste atualizado para esperar o link com a conta (`/panel/workspace?account=ig_...`), que é o comportamento correto da 0.1.70. Nenhuma mudança de comportamento nesta versão, só o teste.
- Verificado localmente: py_compile OK e 142 testes passando, incluindo interface_ui (4), settings_navigation (10), workspace (11+3+2+3+4), http (50) e server (55).

# 0.1.70 — seletor de conta unificado no planejamento

- O planejamento (/panel/workspace) passa a usar o seletor universal de contas do painel como única fonte de verdade: entrar em "Planejamento e colaboração" mantém a conta selecionada (não volta mais para o primeiro espaço), e trocar a conta no seletor mantém o usuário na mesma página (linha do tempo ou admin) em vez de voltar para a caixa de entrada.
- As abas de espaço dentro do planejamento foram removidas; a troca de projeto acontece só pelo seletor universal no topo.
- O link "Gerenciar espaços e acessos" preserva o espaço atual, e a página de admin aceita ?view=admin&account=, então dá para trocar de conta dentro do admin sem sair dele.
- O link "Planejamento e colaboração" na sidebar carrega a conta atual (?account=), para entrar no planejamento do projeto certo de qualquer página.
- Backend, rotas, formulários, autenticação, CSRF e nomes de campos não mudam, exceto o novo query param ?account= no planejamento.

# 0.1.69 — linha do tempo vertical no planejamento

- A aba Roadmap da página de planejamento (/panel/workspace) vira uma linha do tempo vertical: agrupa por dia (data e horário em pt-BR), mostra formato, estado e campanha de cada item, e cada peça pode ser aberta para revisão/aprovação/publicação.
- A página usa o mesmo sistema visual do painel (sidebar, header, tokens de cor e classes do editorial.css); a navegação "Planejamento e colaboração" fica marcada como ativa.
- Itens de roadmap sem data válida (e peças sem horário) vão para um balde "Sem data"; itens de roadmap que já têm peça não se duplicam.
- Campanhas, Decisões e Identidade continuam como listas, reestilizadas com as classes do painel; histórico e admin também reestilizados.
- Backend, rotas, formulários, autenticação, CSRF e nomes de campos não mudam; nenhum query param novo.

# 0.1.66 — agendamento editorial, aprovação única e recuperação de 168 horas

- Aceita agendamento prévio pelo contrato de importação, com RFC 3339 e offset explícito; mantém envios sem horário compatíveis.
- A aprovação do painel autoriza atomicamente a revisão e o horário exatos. A segunda confirmação de envio agendado deixa de ser necessária.
- Horário vencido sem aprovação é registrado como `skipped_not_approved`; aprovação tardia não recupera a publicação.
- Recupera publicações aprovadas antes do horário após reinício/queda de energia, somente até 168 horas depois do horário original. Acima da janela, registra expiração e mantém o conteúdo sem publicar.
- Recuperações elegíveis seguem ordem cronológica. A janela limita o início da recuperação, não interrompe uma publicação já iniciada dentro dela.
- Falha definitiva não é repetida. Resultado incerto continua sendo reconciliado por consulta à Meta, sem repetir o POST.
- Cancelamento/reagendamento pelo painel revoga a aprovação anterior e exige nova aprovação.
- Recibos expõem horário, aprovação, autorização, publicação e motivo. Nenhuma credencial, permissão Meta, túnel ou serviço novo.

# 0.1.65 — outbox SQLite durável e assinatura HMAC temporária

- Cria um registro de outbox na mesma transação que persiste cada inbound elegível.
- Vincula cada claim ao dispatchId correspondente. Inbound antigo sem outbox não entra na automação.
- Retoma eventos pendentes após reinício e aplica retry com backoff. O SQLite é a fonte de verdade.
- Envia ao Webhook somente evento, dispatchId, timestamp e assinatura HMAC temporária. Não envia o segredo mestre no header.
- Valida a assinatura na Central por uma chamada autenticada com a credencial Instagram já existente no n8n.
- Mantém modo Testes, allowlist/exclusões, janela de 24 horas, handoff, claim, ACK, idempotência e núcleo compartilhado.
- Não altera workflows ou credenciais do WhatsApp, Meta, OAuth, NGINX ou publicação Editorial.

# 0.1.64 — acionamento automático por evento

- A Central notifica o n8n por Webhook interno autenticado somente após persistir uma nova mensagem válida do Meta. O aviso é genérico, sem conteúdo ou identificadores de clientes; reutiliza a credencial de ponte existente.
- O adapter drena a fila até não haver trabalho elegível e confirma a conclusão à Central. A Central só aceita a confirmação quando não há claims ativos; se o workflow não concluir, o aviso é repetido após o prazo do claim. Não há Schedule Trigger nem polling periódico de 10 segundos.
- Mantidas as guardas existentes: modo Testes, allowlist, exclusões, janela de 24 horas, origem webhook, claim, handoff e idempotência. Núcleo compartilhado e workflows WhatsApp preservados. Sem alteração de Meta, NGINX ou credenciais.

# 0.1.63 — confirmação de encaminhamento (Etapa 5)

- Handoff autorizado com notify=true reserva confirmação fixa na mesma transação da mudança para pending, antes de qualquer envio Meta. Se o envio falhar ou for incerto, mantém pending e não reenvia. Resposta separa saved e notified. API legada preservada, sem alteração de permissões.
- Três regressões adicionais; gates obrigatórios no build oficial. Sem alterações WhatsApp, núcleo ou Editorial.

# 0.1.62 — paridade da oferta de atendimento humano (Etapa 4)

- Oferta opcional usa texto fixo da Central, sem transferir antes de confirmação; somente a primeira entrada nova após envio aceito, da mesma conversa, em até duas horas, pode confirmar. SIM isolado não transfere.
- Reserva por conversa serializada; entrega incerta não cria oferta, não há reenvio. Intervenção humana ou edição de política invalida ofertas. Contrato legado preservado.
- Cinco regressões dirigidas adicionais, build oficial obrigatório. Não altera WhatsApp nem núcleo.

# 0.1.61 — contrato do adapter Instagram, Etapa 3 — 24/11/2026

- Contexto vinculado à identidade do inbound reclamado, limitado aos turnos anteriores e ao turno atual por último; não inclui entradas posteriores.
- Handoff do adapter aceita messageId/claimToken e revalida reserva, estado bot, política Testes e janela de 24h atomicamente. Contrato legado preservado durante transição.
- Sem migração destrutiva, mudança de credenciais, fila, webhook, permissões Meta ou outros serviços. Testes dirigidos adicionados; aprovação depende do build oficial.

# 0.1.60 — retomada segura do atendimento — 24/11/2026

- Voltar ao bot encerra pendências anteriores daquela conversa sem envio automático; preserva mensagens, auditoria e recibos de envio.
- Eventos Meta atrasados ou importados antes da retomada não reabrem a fila; transições e gravação de webhook usam transações SQLite serializadas.
- O histórico identifica mensagens encerradas na retomada, sem confundir com resposta enviada. Migração aditiva, sem apagar dados.
- Testes dirigidos incluem isolamento, invalidação de claim, redelivery, fronteira temporal e nova mensagem. WhatsApp e n8n não são modificados.
- Homologação real exige retomar bot sem disparos, depois receber e responder uma nova mensagem de teste.

# 0.1.59 — contrato da Central com o núcleo conversacional compartilhado — 24/11/2026

- Alinha a Central ao contrato do adapter: `/bridge/claim` devolve `messageAt` com o timestamp original do evento Meta; eventos sem timestamp continuam falhando fechados para automação.
- Disponibiliza `POST /bridge/context`, autenticado pela credencial da ponte e limitado a claim ativo, conta/remetente correspondentes, perfil autorizado em Testes, origem webhook, janela de 24 horas e ausência de handoff humano.
- Retorna até oito turnos da mesma conversa em ordem temporal, com `role`, `text` e `createdAt`. Não mistura remetentes nem contas; mensagens importadas manualmente não entram no contexto automático.
- Persiste `reply_text` somente após envio Meta confirmado e mantém até oito textos recentes para contexto, sem apagar recibos de envio nem enfraquecer idempotência. A migração SQLite é aditiva (`ALTER TABLE ... ADD COLUMN`) e preserva os registros existentes.
- A política local deixa de bloquear mensagens livres por regex semântica. Texto estruturalmente válido e autorizado segue ao núcleo compartilhado; a Central continua impondo allowlist Testes, exclusões, handoff, janela, claim, conta, origem webhook e idempotência.
- Acrescenta regressões para segredo da ponte, isolamento de conta/remetente, claim expirado, contexto e timestamp Meta. O build agora executa também `test_policy.py`.
- O Dockerfile mantém testes sintéticos e HTTP local; o gate não chama Meta, n8n ou serviços externos.
- Esta versão altera somente a Central Instagram. Não ativa workflows, não altera WhatsApp, Gemini, Gateway, núcleo n8n, credenciais ou configurações Meta.

# Implementação inicial do núcleo compartilhado — 24/11/2026

- Criado workflow n8n [SHARED] Umdoislab — Núcleo Conversacional, ID 71LrWsU2wdIfT7Hs, 7 nós, inativo e sem envio.
- O núcleo usa o mesmo prompt comercial e lógica WooCommerce do WhatsApp de referência, com chamada Gemini gemini-2.5-flash e parâmetros equivalentes ao nó original.
- Caller allowlist limitada aos adapters Instagram XkIn9QnqW6Tml5Ld e WhatsApp Comercial k4cBDh9pZcTCqKIu. Retenção de dados de execução desativada.
- Teste sintético n8n 3561 passou com mensagem livre teste 2 e nós WooCommerce/Gemini fixados; sem chamada externa e sem envio.
- policy.py agora permite texto livre estruturalmente válido chegar ao núcleo; a Central mantém as guardas de autorização e envio.
- server.py adiciona POST /bridge/context e persiste até oito textos de respostas automáticas recentes por conversa para contexto, sem apagar recibos de idempotência.
- 5/5 testes de policy.py passaram localmente. Testes de server.py para envio/contexto adicionados, suíte completa ainda pendente.
- Adapters ainda não conectados, Central instalada não atualizada, workflows ativos preservados. Sem publicação, ativação ou instalação.

# Correção de direção arquitetural — 24/11/2026

- Decisão aprovada: WhatsApp e Instagram devem usar o mesmo núcleo conversacional para mensagens comuns, com classificação, contexto, regras comerciais, prompt, Gemini, validação e handoff compartilhados.
- O Gemini Gateway sozinho não cumpre essa decisão. O PR #27 original foi limitado à chamada do provedor e precisa ser ampliado para um núcleo conversacional real.
- A classificação semântica local em policy.py não pode bloquear mensagens livres somente no Instagram. A Central mantém allowlist Testes, exclusões, handoff humano, janela, claim, origem webhook, conta correta e idempotência.
- Rotas específicas do WhatsApp (Avisaqui, comandos do proprietário, eco Evolution e áudio) permanecem no adaptador WhatsApp.
- Referências: ADR-001 e contrato v1.1 em mmcromero/n8n-plataforma; README e documento de integração n8n atualizados para registrar o desvio atual e o escopo correto.
- Esta rodada foi documental. Nenhum código de runtime, workflow ativo, credencial, configuração Meta, banco ou serviço foi alterado. Sem publicação/instalação.

# Registro operacional/documental — 24/11/2026 (sem alteração de código)

- Criado [IG-META-SETUP-001](../docs/IG-META-SETUP-001.md): roteiro reproduzível da configuração Meta para mensagens por perfil, incluindo as oito permissões do Login Unificado, o caminho correto de `pages_read_engagement` pelo caso de uso Messenger, a sequência segura de salvamento, OAuth, token de Página e assinatura `messages`.
- README atualizado com estado real de homologação e separação entre autorização OAuth, Page Token e webhook.
- Integração n8n atualizada: workflow Instagram ativo em Testes Restritos, Gemini Gateway compartilhado chamado pelo Instagram, roteador WhatsApp ativo com nó Gemini direto; os canais não usam o mesmo workflow completo.
- Execução real n8n 3275: Gemini `STOP`, Send API HTTP 200/`sent=true`, recebimento confirmado pelo proprietário para a mensagem elegível “Oi”. A execução não comprova classificação/envio da mensagem livre `teste 2`.
- Registrada como pendência a divergência do classificador local Instagram (`teste 2` → `human_review`, sem chamada ao Gemini), sem criar exceção artificial nem alterar código neste lote documental.
- Workflow Instagram `XkIn9QnqW6Tml5Ld` permanece ativo em **TESTES RESTRITOS**, versão `d185f9ef-0743-4d75-979c-25719cd27f43`; não é Produção.
- Limite multiconta: homologação cobre somente Umdoislab; segundo/terceiro perfil exigem OAuth, token de Página e assinatura por conta, além de suporte multi-conta de envio ainda não homologado.
- Nenhum token, segredo, cookie ou ID pessoal de remetente foi incluído na documentação. Nenhum código de runtime, configuração Meta, credencial, banco ou serviço foi alterado.

# 0.1.58 — Diagnóstico de token de Página e permissões Meta

- A consulta de diagnóstico verifica a Página vinculada à conta Instagram por `/me/accounts`, a tarefa `MESSAGING` e se a Meta retorna um token de Página, sem expor IDs, nomes ou tokens.
- O diagnóstico de token mostra separadamente `pages_read_engagement` (necessária para obter o token de Página com token de usuário do sistema), `pages_messaging` e `instagram_manage_messages`.
- A aba Atendimento diferencia permissão recusada, Página não vinculada, tarefa MESSAGING ausente, token não retornado e token não armazenado.
- Inclui os testes de diagnóstico de recebimento e metadados Meta no gate executado durante o build do add-on.

# 0.1.57 — Correção do gate de versão

- Corrige três expectativas de versão hardcoded nos testes HTTP que fizeram o build 0.1.56 falhar após o bump de versão. Os testes OAuth adicionados foram executados e passaram antes dessas falhas.

# 0.1.56 — Janela de autorização Meta (build rejeitado por expectativas HTTP antigas)

- Amplia o prazo do state/cookie OAuth de 10 para 30 minutos para comportar fluxos de autorização demorados, mantendo token aleatório, uso único, vínculo à conta/configuração e cookie Secure/HttpOnly/SameSite=Lax.
- Registra apenas metadados seguros de expiração do state quando o callback falha; nenhum state, código, cookie ou token é registrado.
- Inclui `test_oauth_meta.py` no gate de testes executado durante o build do add-on.

# 0.1.55 — Falhas de envio

- Exibe falhas de entrega sem transferir controle para atendimento humano.

# 0.1.54 — Controle de atendimento

- Agrupa mensagens por conta e remetente, destaca bloqueios e exibe histórico de controle.
- Registra origem e motivo quando disponíveis, preserva auditoria anterior.

# 0.1.53 — recuperação de sessão da interface

- Redireciona navegação protegida sem sessão para o login, preservando rota, conta e seção permitidas.
- Identifica a falta de sessão nas respostas HTTP da interface sem mudar o contrato JSON das APIs; fetch e upload retornam ao login sem repetir ações.
- Valida o destino de retorno no servidor; preserva CSRF, sessão, cookie, webhook, bridge e OAuth. Preserva a proteção de edições não salvas: se houver edição pendente, permite autenticar em outra aba antes de sair. Testes de regressão incluídos; execução no Supervisor pendente.

# 0.1.52 — alinhar smoke test ao gate de teste autorizado

- Corrige expectativa antiga de maySend no smoke test; mantém gate e testes de segurança.
- Build 0.1.51 falhou nessa asserção; versão anterior permanece instalada.

# 0.1.51 — envio automático exclusivo para testes

- Autoriza envio apenas em modo testes, com perfil explícito e não excluído, claim válido e decisão local favorável.
- Bloqueia envio automático no modo all; mantém proteções de janela e idempotência.
- Adaptador n8n exige autorização explícita e resposta Gemini STOP. Homologação real pendente.

# 0.1.50 — alinhar testes HTTP à versão do pacote

- Atualiza as três asserções de versão em `tests/test_http.py` para 0.1.50. O build real 0.1.49 revelou que os testes de health e interface ainda esperavam 0.1.47.
- Alinha `APP_VERSION` e o manifesto para 0.1.50.
- Preserva a correção POST-only do proxy, os blocos NGINX com quebras de linha reais e a regressão do arquivo distribuído.
- Nenhuma alteração em dados, opções, credenciais, Meta, webhook, n8n ou política de atendimento.
- A build anterior 0.1.49 falhou no estágio de testes; a suíte da 0.1.50 precisa ser executada novamente no Supervisor.

# 0.1.49 — alinhar versão interna com o pacote

- Alinha `APP_VERSION` da aplicação com a versão do manifesto após a revisão da instalação revelar identificação interna ainda em 0.1.47.
- Preserva as correções de rota POST-only, o fragmento NGINX com blocos válidos e os testes adicionados na 0.1.48.
- Não altera opções, bancos, credenciais, Meta, n8n, webhook ou comportamento de atendimento.
- Build e homologação desta versão ainda dependem da atualização no Home Assistant.

# 0.1.48 — corrigir rota de salvamento da política no proxy

- Inclui encaminhamento POST-only para `/panel/automation/policy` e para a variante com prefixo de conta no proxy dedicado.
- Corrige as quebras de linha do fragmento NGINX distribuído; as duas locations agora são blocos NGINX reais, não sequências de escape literais.
- Acrescenta testes de regressão para a geração e o arquivo distribuído, incluindo a rejeição de escapes literais e o bloqueio de GET.
- Inclui o novo teste na suíte executada durante o build do add-on pelo Supervisor.
- Mantém sessão, CSRF, validação de IDs e política Testes com lista vazia; não ativa automação nem altera credenciais, dados ou configurações Meta.
- Nenhuma alteração foi aplicada ao proxy ativo. Build ARM64 e homologação funcional permanecem pendentes.

# 0.1.47 — corrigir marcação da caixa de entrada

- Corrige o fechamento do atributo `class` no contêiner da caixa de entrada; HTML passa a renderizar `class="content ui-inbox-page"` corretamente.
- Atualiza os testes do webhook e da caixa de entrada para validar a contagem compacta `1 mensagem`, em vez do rótulo redundante antigo `Mensagens armazenadas`; a ausência do rótulo é verificada no conteúdo visível, não em mensagens de erro internas do JavaScript.
- Mantém as verificações de ausência de títulos redundantes, o layout compacto e o comportamento responsivo.
- Corrige a fixture de isolamento: usa uma mensagem sintética exclusiva e verifica que o conteúdo da mensagem aparece na caixa de entrada, mas não nas configurações. O ID do remetente não é usado como proxy de privacidade, pois pode aparecer legitimamente na lista de perfis de teste.
- Preserva as correções CSRF e Meta das versões anteriores.

# 0.1.46 — corrigir escopo das asserções do token Meta

- Move as asserções do `debug_token` para o teste de envio pela Send API, onde a consulta realmente ocorre.
- Remove referências indevidas ao resultado `debug` do teste de assinatura de webhook, que não consulta permissões.
- Mantém a verificação do Page Access Token como `input_token` e o app access token no cabeçalho de autorização.
- Mantém a correção CSRF da política de atendimento e o ajuste UX responsivo da caixa de entrada.

# 0.1.45 — corrigir sintaxe das regressões de versão

- Corrige três asserções de versão em `tests/test_http.py` que ficaram com aspas incompletas na atualização anterior.
- Preserva a correção funcional 0.1.44: ação `automation` permitida na allowlist CSRF.
- Mantém o teste explícito de geração e validação do token CSRF de automação.
- Incorpora também o ajuste responsivo da caixa de entrada já desenvolvido: título único, contagem compacta, conteúdo aproximado do cabeçalho e ausência de títulos redundantes; testes browser verificam hierarquia e espaçamento em larguras desktop e mobile.
- Nenhuma opção, credencial, banco ou dado de runtime foi alterado.

# 0.1.45 — hierarquia compacta da caixa de entrada e densidade editorial

- Remove a linha extensa de metadados do topo da caixa; a contagem passa a ser um indicador compacto ao lado do título único **Caixa de entrada**.
- Remove a redundância de títulos auxiliares e reduz o espaço entre cabeçalho global e início do conteúdo na caixa de entrada.
- Mantém a explicação da consulta manual à Meta sob demanda, sem esconder limitações operacionais.
- Compacta espaçamentos gerais de páginas e painéis do Editorial sem alterar campos, dados, rotas, fluxos de publicação ou ações.
- Acrescenta regressões para título único, ausência de rótulos repetidos e distância do conteúdo ao cabeçalho em larguras desktop e mobile.
- Nenhuma mudança em APIs, OAuth, Meta, webhook, recebimento, envio, n8n, Drive ou persistência.

# 0.1.44 — corrigir CSRF da configuração de atendimento

- Inclui a ação `automation` na allowlist de ações administrativas para token CSRF, mantendo o escopo restrito à sessão do painel e à conta principal.
- Corrige os dois testes de gravação da política de atendimento que recebiam HTTP 403 por token CSRF vazio.
- Mantém o padrão Testes com lista vazia; nenhum perfil é autorizado automaticamente.
- Nenhuma credencial, opção de runtime, banco ou configuração Meta é alterada.

# 0.1.43 — validação da permissão no token efetivamente usado

- Corrige a verificação pré-envio para consultar o token de acesso da Página que será usado na Send API, em vez do token de usuário do sistema que o obteve.
- Acrescenta regressão que comprova que o token da Página é o `input_token` enviado ao `debug_token`, enquanto o app access token permanece somente no cabeçalho.
- Mantém o bloqueio por padrão, a lista de testes vazia, as permissões `pages_messaging` e `instagram_manage_messages`, a janela Meta de 24 horas e a idempotência.
- Esta correção ainda requer build/testes no Supervisor e homologação real; não ativa o workflow n8n.

# 0.1.41 — hotfix dos testes de navegação da 0.1.40

- Corrige a asserção do teste de grupos de navegação: rótulo “Gestão” passa a ser codificado explicitamente em UTF-8, evitando SyntaxError em literal bytes não ASCII durante o build ARM64 do Supervisor.
- Mantém integralmente a reorganização UX da 0.1.40; nenhuma alteração de regra de negócio, API, integração, dados ou opções.
- A 0.1.40 foi publicada, mas o build do Supervisor falhou antes da instalação; a 0.1.41 contém a correção e será reconstruída no host.

# 0.1.42 — controle de atendimento automático restrito

- Adiciona modo Testes/Produção por conta, lista de perfis autorizados e lista de exclusão com precedência absoluta; padrão seguro: Testes com lista vazia.
- Aplica a política no backend antes de expor/claimar mensagens para o n8n e novamente antes de qualquer envio. A janela de 24 horas usa o timestamp original do evento Meta; eventos sem timestamp, mensagens manuais, remetentes excluídos e conversas sob controle humano falham fechados.
- Adiciona aba Atendimento nas Configurações Meta, protegida por sessão e CSRF, com IDs técnicos estáveis dos perfis.
- Adiciona envio Meta somente com token de Página vinculado à conta Instagram, tarefa MESSAGING e permissões `pages_messaging` + `instagram_manage_messages`; tokens ficam no armazenamento criptografado local. Idempotência por mensagem e bloqueio de repetição em falhas incertas.
- Cria workflow n8n separado e inativo, com triagem local, Gemini restrito e envio exclusivamente pela Central. Não ativar até configurar a credencial própria `X-Instagram-Bridge-Secret`, cadastrar o perfil do proprietário e validar a conexão de mensagens Meta.
- Testes dirigidos de política, isolamento, CSRF, claim, exclusão, handoff, janela de mensagens e Send API incluídos no build do Supervisor. A execução local integral e a homologação real ainda precisam ser concluídas.

# 0.1.40 — reorganização global da navegação e experiência móvel

- Reorganiza a navegação em Editorial, Atendimento e Gestão; remove a identificação redundante da conta da sidebar e preserva o seletor global no cabeçalho.
- Cabeçalho compacto com breadcrumb curto (Central / área atual), hierarquia de títulos e espaçamentos ajustados.
- Navegação móvel em gaveta modal sobreposta, com altura natural da sidebar, shell de contas em uma coluna, sem quebra do cabeçalho em telas estreitas.
- Gaveta com foco inicial, ciclo de Tab/Shift+Tab, fechamento por Escape, clique externo ou seleção e retorno do foco ao controle.
- Preserva rotas, contexto de conta, autenticação, APIs, mensagens, Editorial, Meta, Drive e n8n; não altera regras de negócio nem dados persistidos.
- Inclui testes dirigidos de renderização, seletor global, grupos, rotas e navegação móvel. O build do Supervisor executará os testes Python de interface como parte da atualização.

# 0.1.39 — autorização editorial multi-conta e Drive privado

- Chaves cei2 emitidas pelo administrador com escopo escolhido; listagem dinâmica, autorização transacional, recibos próprios por conta e conexão. Preserva cei1. Sem publicação direta nas novas conexões.
- Pasta exclusiva por conexão e subpasta por conta, Google Auth somente leitura, hash, tamanho, MIME, validação sem armazenar e transferência idempotente. Credenciais reais ainda não provisionadas. Testes específicos incluídos no build.

## 0.1.38 (candidata)

- Identificação visual dos remetentes: foto circular de 48 px, nome e @username quando disponibilizados pela Meta. ID técnico preservado nos detalhes e como fallback.
- Consultas opcionais somente para remetentes das últimas 50 mensagens da conta selecionada, ao exibir os cartões. Cache com limite por conta, expiração e intervalo de nova tentativa. Foto normalizada localmente; nenhum URL da Meta ou token chega ao navegador. Sem consulta adicional no receptor de webhook.
- Mantém ingestão, deduplicação, fila, ações, importação manual, Editorial e conexão existentes. Não habilita respostas nem altera autorizações. O endpoint de perfil é documentado com token de Página; compatibilidade com o token Unified salvo e identidade real ainda precisam ser homologadas.
- Testes dirigidos de cache, isolamento e fallback incluídos. Estado de testes e publicação será registrado separadamente.

## 0.1.37

- Corrige o acesso por links do ChatGPT que acrescentam `?utm_source=chatgpt.com`: ignora parâmetros UTM conhecidos na navegação da interface, preservando login, sessão e configurações da conta. Não altera webhook, OAuth, fila, dados, layout ou publicação editorial.
- Mantém validação dos parâmetros funcionais e acrescenta testes de regressão de navegação e autenticação. Teste isolado de decisão de rota: 18/18 PASS; testes HTTP integrais pendentes. Publicação para homologação real autorizada pelo proprietário em 22/11/2026.

## 0.1.36

- Corrige o layout das mensagens preenchidas: a tabela tinha oito colunas, mas as larguras de sete já consumiam 100%, comprimindo a coluna de ações e quebrando os rótulos letra por letra. Substitui a tabela por cartões responsivos com texto, estado/origem e ações em áreas próprias.
- Ações legíveis e contidas no cartão, com alvos de toque de pelo menos 44 px; links longos, quebras de linha, emojis e rascunhos não provocam rolagem horizontal. Mantém rascunhos existentes visíveis e fila/metadados sob demanda.
- Exibe a data/hora recebida em Brasília, preservando o timestamp armazenado. Mantém formulários, destinos, CSRF, regras de atendimento, dados, busca manual e webhook. Este pacote altera apresentação; não confirma nem altera a entrega real de DMs por webhook.

## 0.1.35

- Corrige a interrupção de Atualizar mensagens quando uma conversa não inclui a lista de mensagens na resposta expandida. Usa a leitura direta /CONVERSATION_ID/messages somente para IDs retornados pela consulta da conta verificada. Até seis GETs por clique, espaçados e com orçamento de tempo, sem paginação ou consulta periódica.
- Continua a busca nas conversas disponíveis quando outra fica inacessível, informando Busca parcial. Se nenhuma lista puder ser lida, mantém o erro e a caixa existente. Token inválido interrompe a leitura sem gravar resultados parciais.
- Limita localmente a amostra a cinco conversas e dez mensagens de cada se a Meta devolver mais que o solicitado, em vez de rejeitar dados válidos. Mantém confirmação do destinatário, identidade, texto e data, deduplicação e origem manual fora da fila automática.
- Registra apenas contagens e categorias fixas da estrutura recebida e das falhas, sem textos, IDs privados, tokens ou resposta bruta. Preserva as interfaces Mobile First, fotos e exclusão da 0.1.34. A entrega real de webhooks continua em investigação.

## 0.1.34

- Acrescenta ao modal Excluir as opções Somente da Central Editorial e Da Central Editorial e do Instagram. A segunda exige confirmação explícita da conta/publicação, verifica permissão e propriedade e só limpa o registro local após sucesso confirmado pela Meta. Recusa e resultado incerto preservam dados; recibos persistentes impedem repetição automática e reimportação indevida do histórico. Carrosséis são excluídos por inteiro.
- Mostra fotos, nome e @ no seletor comum de contas, com cache local, iniciais de reserva e navegação acessível. Integra a branch feat/account-profile-avatars, preservando as correções da 0.1.33.
- Amplia o limite local de IDs opacos de mensagens de 160 para 1.024 caracteres na busca manual, webhook e processamento local. Distingue falhas de estrutura, identidade, ID e data na busca manual, sem exibir respostas privadas. A causa do erro real informado e a entrega de DMs reais por webhook continuam sem confirmação.
- Aplica a organização Mobile First aprovada: Conexão/Diagnósticos/Ferramentas, lista de contas separada do cadastro e Conteúdo/Prévia no celular. Cartões resumidos com detalhes e métricas sob demanda, contexto da conta preservado, proteção contra perda de alterações, retomada de composição e navegação de retorno. Cabeçalho sem repetição no celular, alvos de toque e estados consistentes.

## 0.1.33

- Atualizar mensagens passa a buscar textos recentes na Meta por conta e gravar/exibir na caixa: até 5 conversas × 10 mensagens, em um GET explícito. Sem polling ou resposta automática. Espera, trava de duplicação, resultado/erro acessível e preservação da caixa.
- Identifica origem manual/webhook e deduplica pelos IDs existentes. Importação manual não entra na fila automática nem comprova recepção de webhook; webhook válido posterior promove o mesmo registro uma vez. Migração aditiva preserva dados existentes.
- Corrige a primeira conexão de contas novas: destaca Conectar Instagram pela Meta, explica cadastro/autorização, desabilita Verificar acesso Meta sem credencial e mantém consulta para credencial salva. Erros de autorização, token, consulta ou assinatura retornam à configuração da mesma conta com feedback fixo, sem JSON genérico ou nova autorização automática.
- Separa autorização da conta dos indicadores/configuração de webhook. Preserva credenciais por conta, sessões, CSRF e fluxo de publicação/integração genérica.
- Torna explícita a exclusão somente local no botão, modal e confirmação do Editorial. Exclusão remota não habilitada: o suporte ao BISU/Unified Login e a permissão específica ainda não foram confirmados. Nenhuma postagem real apagada.

## 0.1.32

- Consulta manual de controle e atividade em Configurações Meta, por conta, com uma única leitura de até cinco conversas usando `id,is_owner,updated_time`. Descarta IDs e não pede conteúdo nem participantes.
- Apresenta contagens de controle próprio/outro/não informado e atividade mais recente da amostra em Brasília. Ausência de `is_owner` e recusas da API permanecem inconclusivas; não comprovam falha de roteamento nem entrega da DM.
- Usa token salvo e sessão/CSRF por ação e conta, sem renovar credencial, assinar eventos, enviar mensagens ou alterar encaminhamento. Não grava o resultado nem consulta automaticamente ao abrir/recarregar.
- Botão com espera e bloqueio de repetição; falhas preservam o último resultado exibido. Mantém integração genérica, menu, Editorial, abertura externa, proxy e receptor da 0.1.31. Não declara corrigido o recebimento de DMs reais.

## 0.1.31

- Chaves por conta/ferramenta, com prazo de 90 dias, revogação e permissão opcional de publicação direta. Gerenciamento usa sessão administrativa e CSRF por ação/conta.
- Entrada JPEG/PNG/MP4 em estágio privado, commit atômico para revisão, recibos persistentes e proteção contra duplicação. Sem envio de versões não autorizadas. Cotas somam mídias temporárias e biblioteca.
- Publicação direta passa pelo executor da Central: autorização por conta/revisão, separada da transferência, sem novo envio na repetição do mesmo pedido. Falha de pré-requisitos mantém o conteúdo sem autorização de publicação.
- OpenAPI 3.1 e cliente Python genérico, sem dependência do ChatGPT. Prévia local sem rede por padrão; envio e publicação exigem opções explícitas.
- Menu aprovado em Editorial, Mensagens, Contas e Conexão Meta, sempre disponível; cabeçalho/seletor comuns, contexto por URL, Calendário e Histórico separados.
- Administração das conexões em Configurações Meta; preserva navegação e abertura externa da 0.1.30. Publicação direta recusa conteúdo editado após a transferência. Sem alteração do proxy ou credenciais Meta; instalação no HA é etapa posterior.

## 0.1.30

- Separa Mensagens e Configurações Meta em páginas por conta. Centraliza conexão, diagnóstico de recebimento e verificação de publicação nas configurações, com retorno das ações Meta/cadastro/OAuth para essa área. Mantém rotas existentes do proxy e sessão/CSRF por conta/ação.
- Retira do Editorial os avisos fixos de verificação e de funcionamento da agenda. Verificação manual de publicação mostra carregamento, bloqueia repetição, informa conclusão e preserva o resultado anterior em falhas. O executor continua verificando o acesso quando necessário; não exige consulta manual antes de cada publicação.
- Substitui Ingress pelo botão externo nativo do Home Assistant com template webui válido e remove o atalho lateral Ingress. Usa o HTTPS 8443 e GET já existentes para redirecionar à origem pública configurada; não expõe 8099, não cria mapeamento de portas nem exige alteração de proxy. Acesso ao HA pelo domínio habitual é necessário para o certificado HTTPS.
- Registra histórico carregado e algumas métricas reais confirmadas pelo proprietário na 0.1.29. Não altera receptor de DMs, publicação, histórico, mídias ou agenda. A reorganização geral do menu fica para discussão posterior.

## 0.1.29

- Importa histórico do Instagram por conta, paginado e em segundo plano, com progresso, cancelamento, persistência/reinício e deduplicação por ID remoto. Apenas consultas GET; não cria envios nem transforma histórico em rascunho.
- Inclui Histórico com filtros, ordenação por contagens/interações conhecidas e cobertura dos dados, além de publicações realizadas no Calendário com data original e seletor de mês.
- Baixa cópias de mídias para a biblioteca dentro das cotas, usando HTTPS/CDNs restritos, sem bearer no CDN ou redirecionamento. Valida/regrava como uploads, preserva metadados quando arquivos falham e identifica miniatura substituta de vídeo. Sincronização repetida reutiliza arquivos/IDs existentes.
- Acrescenta compartilhamentos/salvamentos quando a API permitir, com fallback para dados básicos e horários separados. Campo ausente não vira zero; interações conhecidas não são taxa de engajamento.
- Preserva autoria/local original, versões, sessões/CSRF por ação/conta, revisão e agendas existentes. Mostra texto alternativo retornado em detalhes de acessibilidade sem tratá-lo como legenda visível individual.
- Mantém exclusão local e proteção de registros durante sincronização, mesmos proxy/login/credenciais e build de sintaxe no HA. Stories antigos/arquivo privado e DMs continuam fora desta entrega; importação real ainda não homologada no HA.

## 0.1.28

- Acrescenta consulta manual de curtidas e quantidade de comentários por publicação e conta, usando somente GET na Meta e os campos id,like_count,comments_count. Não exige verificar a permissão de publicação para ler contagens e não envia conteúdo.
- Persiste contagens e horários separadamente da revisão editorial. Distingue zero de campo não retornado, preserva o último resultado em falhas e não presume que um erro de acesso prova exclusão no Instagram. Protege sessão/CSRF, conta, ID remoto, versão, consultas concorrentes e exclusão durante a leitura.
- Indica o link de Story como temporário e o retira após 24 horas da confirmação registrada, preservando histórico/prévia local. Não oferece link ao arquivo privado. Links de perfil deixam de ser apresentados como se fossem permalink de uma publicação.
- Confirmação operacional recebida: uma publicação e um Story reais funcionaram na 0.1.27. Carrossel, multicontas, DMs e as novas contagens reais continuam pendentes de confirmação.
- Mantém login Unified, tokens, permissões, proxy, isolamento, dados existentes, publicação e esteira rápida. Excluir continua sendo exclusão local; edição remota de legenda e republicação não foram incluídas neste lote.

## 0.1.27

- Corrige a sequência Meta 100 → indisponibilidade: o cache negativo guarda identidade e validade, preserva a causa específica, expira em 30 segundos e pode ser renovado pelo botão. Troca de credencial/conta invalida o resultado anterior.
- Retira account_type da consulta IGUser do Facebook Login; usa id,username. Elegibilidade desconhecida de Stories não é tratada como inelegibilidade confirmada; a Meta valida a operação. Recusas identificam a etapa sem revelar respostas privadas.
- Criar publicação inicia sempre uma composição vazia; edição só ocorre por Editar. Verificação mostra progresso, trava repetição e informa conclusão mesmo com resultado igual.
- Acrescenta exclusão local de publicações e de mídias, com confirmação, controle de versão, CSRF específico e isolamento por conta. Mídias compartilhadas são preservadas, agendamento pendente é cancelado e envios em andamento ou incertos ficam protegidos. Não remove posts no Instagram.
- Registra limpeza de arquivos em fila durável, retoma interrupções e contabiliza bytes pendentes na cota; informa espaço liberado e pendências.
- Unifica o menu em Contas, Conteúdo, Atendimento e Configuração. Acrescenta skeleton, carregamento de mídias por visibilidade, progresso real de upload, estados ocupados e transições curtas com suporte a teclado/movimento reduzido, usando Design Motion Principles.
- Preserva portas, proxy, credenciais, dados existentes, receptor de DMs e esteira rápida de sintaxe no build do HA. Publicação real segue aguardando confirmação do operador.

## 0.1.26

- Implementa publicação editorial por conta: imagem no feed, carrossel de imagens, Reel e Story, com confirmação imediata ou agendamento persistente no horário de São Paulo.
- Usa credencial e armazenamento da conta selecionada, confere instagram_content_publish e mantém sessão/CSRF por ação e conta. Cadastro e retorno OAuth incluem acesso direto ao Editorial correto.
- Acrescenta executor com reserva transacional, contêiner/progresso persistidos e consulta de resultado após perda de resposta. Uma tentativa ambígua não é repetida automaticamente; o painel permite verificar, corrigir ou autorizar nova tentativa com o mesmo contêiner.
- Entrega somente a mídia do post autorizado por link temporário de uma hora, vinculado a conta, revisão e execução. Reutiliza o GET público do callback existente; não abre a biblioteca nem requer nova rota no proxy. Converte imagens para JPEG, com fundo branco na transparência; suporta HEAD e faixas de bytes.
- Preserva rascunhos/mídias/agendas anteriores. Agendamentos criados sem executor não passam a publicar após atualizar: exigem confirmação. Edição/cancelamento revogam autorização. Falha de conexão de uma conta não publica pela credencial de outra.
- Exibe acesso de publicação, andamento, sucesso/link quando disponível e erros saneados com códigos numéricos. Mantém os limites de upload/biblioteca, o build de sintaxe no HA e o receptor IPv4/IPv6. DMs reais e recebimento de secundárias continuam pendentes; não foram alterados nesta entrega.

## 0.1.25

- Corrige incompatibilidade entre o proxy interno com destino IPv6 e o receptor que aceitava somente IPv4: uma única porta interna passa a aceitar IPv4/IPv6 quando o sistema oferece dual stack, mantendo IPv4 em sistemas sem esse suporte.
- Registra prontidão somente após abrir a porta, incluindo transporte ipv4_ipv6 ou ipv4. Mantém porta 8099, proxy, URLs, opções, dados, validação HMAC e isolamento por conta.
- Não declara que a entrega da DM foi resolvida: as recusas IPv6 foram confirmadas, mas não foi possível correlacioná-las à DM real. Build leve da 0.1.24 preservado.

## 0.1.24

- Mostra Verificando… ou Solicitando assinatura… imediatamente ao enviar uma ação Meta, com aviso de espera acessível e bloqueio de novos envios na mesma tela enquanto a navegação está pendente.
- Preserva POST/CSRF e retorno normal do servidor; restaura controles ao voltar pelo histórico em cache. Script fixo autorizado por hash CSP, sem liberar scripts inline arbitrários.
- Registra a chegada de POST ao caminho do webhook antes de analisar tamanho, assinatura ou corpo, com categorias e booleanos fixos. Não inclui conteúdo, IP, URL/query, cookies ou assinatura; chegada não equivale a autenticidade.
- Reduz o build no HA à checagem de sintaxe dos módulos de execução. Testes de comportamento são feitos no desenvolvimento conforme a alteração; a suíte completa deixa de rodar a cada atualização do dispositivo.

## 0.1.23

- Amplia Verificar acesso Meta com leitura do token já salvo: validade, app emissor e concessão das permissões de perfil/mensagens, sem expor token, segredos ou identificadores pessoais.
- Consulta metadados de assinatura do app: quando Instagram é retornado, mostra ativação, messages e destino público sem parâmetros/fragmentos. A ausência na API genérica é inconclusiva, não prova ausência no portal.
- Não infere Standard/Advanced Access nem bloqueio de produção a partir dos escopos. Mantém as consultas anteriores de assinatura da conta e acesso às conversas.
- Recusa redirecionamentos HTTP do Graph para evitar encaminhar credenciais a outro destino. Novas rotas Graph permitem somente GET com parâmetros fixos.
- Preserva opções, dados, URLs, proxy, manifesto e publicação do app. Sem envio de DM, novo OAuth, alteração de assinatura ou exigência de verificação empresarial nesta atualização.

## 0.1.22

- Documentação pública: política de privacidade com o escopo completo condicionado aos recursos ativados, termos de uso e instruções de exclusão pelo contato informado. Documentos publicados separadamente, sem alterar a versão ou exigir atualização do aplicativo instalado.
- Verificar acesso Meta consulta a assinatura efetiva do app/conta e acesso às conversas, usando o token cifrado já salvo e apenas GETs com campos limitados.
- Exibe diagnóstico com horário, estados independentes e erros fixos/códigos numéricos; não consulta conteúdo nem armazena IDs de conversas/respostas privadas.
- Mostra confirmação das ações; falha de identidade não renova a verificação anterior. Assinar mensagens não é confundido com entrega real e invalida diagnóstico anterior.
- Preserva isolamento, sessão/CSRF, opções, dados, manifesto, proxy e URLs. Não ativa envios, automações ou publicação nem altera ManyChat/roteamento.

## 0.1.21

- Reconhece eventos de texto em entry[].changes[] / field=messages do login unificado; preserva entry[].messaging[] e deduplicação entre formatos.
- Mantém assinatura HMAC obrigatória e filtro pelo destinatário, sem fallback para a principal nem ativação de secundárias/comentários/envios.
- Acrescenta logs de webhook com motivos fixos/contagens, sem conteúdo, IDs ou credenciais, para distinguir entrega/rejeição/reconhecimento/gravação.
- Mantém manifesto válido da 0.1.20, dados, opções, proxy e URLs; não requer reconectar a conta.

## 0.1.20

- Corrige a exclusão da Central da loja pelo Supervisor: removido `webui` com hostname/porta fixos, que viola o formato exigido `[HOST]:[PORT:...]`.
- Restaura a configuração Ingress e o ícone de painel da 0.1.18; mantém slug, opções, dados, credenciais, multicontas e ícones oficiais.
- Acrescenta regressão do contrato `webui` do Supervisor. Acesso externo dedicado continua pela URL própria; abertura externa automática pelo botão do HA não está disponível nesta correção.
- Nenhuma mudança no proxy, certificado, rede, OAuth, webhook ou recebimento/envio de mensagens.

## 0.1.19 — multicontas operacional e abertura externa direta — 21/11/2026

- Adiciona tela Contas com cadastro por nome/usuário, seleção e painéis isolados, usando o mesmo administrador. ID oficial é confirmado no OAuth, sem copiar token ou segredo por conta.
- OAuth resolve o contexto do retorno pelo state armazenado, valida a conta pretendida e guarda credenciais em diretório próprio. Abas de contas diferentes não compartilham seleção; descoberta de ativos paginada e limitada.
- Isola mensagens/handoff, mídia/rascunhos/agenda e CSRF por conta; credenciais não usam fallback. Preserva conta/token/chave/dados da principal, conectada pelo operador na 0.1.18. Registro recebe marcador operacional aditivo; cadastros internos antigos não são ativados.
- Compartilha somente campos necessários do mesmo app Meta nos cadastros explícitos do administrador; bridge/verify token/webhook da principal não são herdados pelas secundárias.
- Desativa Ingress e define webui HTTPS externa direta para a instalação Romeropi, sem nova porta. Adiciona rotas explícitas de Contas ao proxy e retorno correto de Verificar acesso Meta ao painel correspondente.
- Não ativa webhook, bridge secundária, envios, postagem ou automações. Atualização exige substituir somente o arquivo adicional Instagram do NGINX; callback/certificado/credenciais globais permanecem.
- Testes novos cobrem concorrência, identidade errada, callbacks paralelos, isolamento e preservação da principal; evidências completas no relatório/Issue #1. Casos de teste usam contas sintéticas, sem autorização real adicional.

## 0.1.18 — hostname exclusivo no proxy existente — 21/11/2026

- Substitui a recomendação 0.1.17 de abrir 9443: remove listener TLS da aplicação, mapeamento de porta pública, webui 9443 e montagem `/ssl`. A Central atende somente HTTP interno 8099 com Ingress preservado.
- Adiciona gerador/candidata NGINX para hostname exclusivo no listener HTTPS existente: rotas/métodos explícitos, Host/SNI, limite de login por IP, limites de corpo, sem bridge/health/Supervisor/webhook ou logs de URLs OAuth nesse host.
- Preserva login, dados, flags e vínculo de origem do OAuth; opções antigas certfile/keyfile são aceitas mas ignoradas pela aplicação. Nenhuma ativação Meta.
- Guia detalhado de certificado wildcard DuckDNS preservando o domínio atual, instalação de somente um arquivo adicional e rollback. Certificado informado cobre apenas o HA; novo host não deve ser ativado antes da emissão/cobertura correta.
- 201 testes Python PASS, Chromium PASS em hostname separado na mesma porta, build Docker amd64 com 198 testes PASS e validação NGINX real local PASS. Nenhuma instalação/alteração no HA ou roteador foi executada; não declara homologação.

## 0.1.17 — HTTPS independente da origem do HA — 21/11/2026

- Adiciona listener TLS 1.2+ em 9443 com certificado/chave de `/ssl` montado somente para leitura; ativado ao preencher `public_base_url`. Certificados são relidos em novas conexões. Falhas não abrem HTTP público e preservam o listener interno 8099.
- Declara porta HTTPS e webui; mantém Ingress opcional e acrescenta links para janela própria no login/painel. Reutiliza Handler, autenticação, sessão, CSRF e `/data`, sem migração de dados nem segunda conta.
- Reconhece TLS nativo sem depender de X-Forwarded-Proto, mantendo Secure/HttpOnly/SameSite=Strict na sessão e SameSite=Lax nos cookies OAuth.
- Bloqueia OAuth se `meta_oauth_redirect_uri` divergir da origem independente; recusa Host antigo antes de iniciar/consumir autorização ou trocar código. Não altera Meta, webhook, NGINX, service worker do HA ou outros aplicativos.
- Chromium inclui worker sintético ativo na origem antiga e acesso na nova porta sem bypass, login real local, probe e autorização simulada. Instruções de certificado, porta/NAT e callback no README. Infraestrutura/Meta reais não foram alteradas nem homologadas.

## 0.1.16 — não perder cookies em campos HTTP separados — 21/11/2026

- Corrige perda comprovada de cookies quando um intermediário envia múltiplos cabeçalhos Cookie: o servidor lia só o primeiro. Agora reúne todos os pares antes de sessão, CSRF, probe e callback OAuth.
- Rejeição de cookie de state duplicado é mantida, inclusive entre campos separados; não escolhe arbitrariamente primeiro/último valor do state.
- Acrescenta à tela flags de cookie OAuth presente e múltiplos campos; log inclui somente contagem limitada, sem valores/nomes/nonce/state/códigos.
- Testes: 189 Python PASS; Chromium com nove cenários de probe, incluindo fragmentação no proxy, e regressões de abas concorrentes/configuração PASS. Provedor e infraestrutura simulados, sem Meta/HA real.
- Sem mudança em dados, esquema, tokens, atributos/path/TTL do cookie, Ingress/NGINX, opções ou demais add-ons. O teste real da 0.1.15 não provou fragmentação no HA; esta versão corrige a falha de parser reproduzida e permite verificar se ela explica o caso do operador.

## 0.1.15 — diagnóstico seguro e vínculo da configuração OAuth — 21/11/2026

- Sincroniza na fonte privada o probe e os testes da distribuição 0.1.14, preservando cookies por tentativa e identificação de versão.
- Diferencia ausência de cabeçalho Cookie de nome esperado ausente; mostra resultado e versão na tela do probe. Logs de emissão/retorno contêm somente flags, atributos fixos e contagem limitada, sem cookies, nonce, state, códigos OAuth, tokens, URLs ou segredos.
- Separa falhas HTTP, TLS, DNS, timeout, rede e JSON em `exchange_code`; registra apenas status e códigos/subcódigos inteiros saneados, descartando mensagens/corpos/cabeçalhos remotos. Preserva `redirect_uri` idêntico e resposta pública genérica.
- Adiciona fingerprint de configuração pública em `meta_oauth_states.authorization_context`, migração aditiva. Tentativa emitida com outro app/redirect/versão/negócio/conta é recusada antes do exchange; estados antigos em voo são invalidados, sem alteração de tokens, contas ou dados existentes.
- Testes locais: 185 Python PASS; Chromium com 8 cenários de cookie, duas abas concorrentes e config drift PASS. Sem Meta real, Actions ou build/instalação no HA nesta execução.
- Publicação autorizada pelo proprietário pela esteira rápida P0, somente `instagram-central/`, preservando slug, opções, arquitetura, Ingress, ícones oficiais e demais add-ons. O Supervisor executará o build durante a atualização do operador.
- Não declara a causa do transporte no HA corrigida nem OAuth homologado. Primeiro teste do operador: **Testar navegador e proxy (sem Meta)** na versão 0.1.15; nenhuma ativação de Meta/webhook/DM/posts integra esta entrega.

## Evidência de homologação — probe 0.1.14 falhou no navegador — 21/11/2026

- O Home Assistant mostra a versão `0.1.14` em execução.
- O proprietário executou **Testar navegador e proxy (sem Meta)**. O navegador chegou a `/oauth/meta/callback?probe=...`, mas recebeu `Cookie não retornou corretamente. Verifique navegador e proxy antes da autorização Meta.`
- No código, essa resposta é emitida quando `check_cookie_probe()` lança `OAuthError`; ainda não distingue, na tela, cookie ausente, duplicado, divergente ou nonce inválido.
- O log registra a causa fixa (`OAuth cookie probe failed: ...`) e `host_ok`/`https_ok`, sem registrar nonce ou valor do cookie. A linha do log ainda não foi coletada.
- A falha mostra que o teste automatizado anterior não reproduziu o transporte real do navegador: o teste HTTP injeta manualmente o cabeçalho `Cookie`, em vez de validar que o navegador armazenou e devolveu o `Set-Cookie` após o redirecionamento 302.
- **Próxima ação:** coletar a linha `OAuth cookie probe failed` nos logs do add-on e corrigir o ponto comprovado. Não alterar NGINX/Ingress nem opções por tentativa. Não repetir OAuth real. Mensagens e Editorial permanecem preservados.
## 0.1.14 — probe usa o mesmo cookie de estado do OAuth — 21/11/2026

- **Incidente:** após a atualização relatada para 0.1.13, o callback real continuou falhando em `parse_callback` com `OAuth browser state mismatch`, embora `redirect_authority_match=True` e `forwarded_https=True`.
- **Falha de cobertura identificada:** o teste `probe=1` ainda usava cookie fixo `ig_oauth_probe`, diferente do cookie derivado de `state` usado pelo OAuth 0.1.13. Portanto, o PASS anterior validava host/HTTPS/escopo genérico, mas não validava o mecanismo de cookie que falhava no callback.
- **Correção de diagnóstico:** o probe passa a emitir e validar `ig_oauth_state_<hash>` com valor sintético de 256 bits, usando exatamente `_state_cookie_name` e o mesmo leitor de cookie do callback. Não grava estado OAuth no SQLite e não acessa a Meta.
- **Identificação da versão:** `/health` passa a retornar `version: 0.1.14`; a página de probe informa a versão em execução, para confirmar que o Supervisor carregou a candidata.
- **Testes:** acrescentada cobertura unitária e HTTP para nome/valor derivados do state, cookie de outra tentativa, valor divergente, atributos e marcador de versão.
- **Segurança e escopo:** mantém `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/oauth/meta/callback`; sem mudança de NGINX, Ingress, opções, credenciais, banco, webhook, Direct, respostas automáticas ou publicações.
- **Publicação:** PR #67 mesclado em `main` em 21/11/2026, commit `418ca163c7534273c5d4ed906c835ac424d47d8b`.
- **Instalação:** tela de informações do Home Assistant consultada em 21/11/2026 mostra `Versão atual: 0.1.14` e estado `Em execução`. O manifesto não declara imagem pré-compilada; o Supervisor constrói pelo Dockerfile, que executa `py_compile` e `unittest` antes do runtime. O serviço em execução confirma que o gate de build foi ultrapassado; os logs individuais dos testes não foram capturados nesta consulta.
- **Homologação restante:** executar no navegador autenticado **Testar navegador e proxy (sem Meta)**. Não repetir OAuth real.
- **Consulta Supervisor via n8n:** workflow de leitura recebeu HTTP 401 com as credenciais disponíveis; não foi usado para confirmar a instalação. A confirmação foi feita pela tela Info do add-on no Home Assistant.

## 0.1.13 — isolamento do cookie de estado OAuth por tentativa — 20/11/2026

- Cada início OAuth gera um cookie com nome próprio derivado do SHA-256 do `state`; a callback valida somente o cookie correspondente ao estado recebido.
- Evita que duas tentativas/abas simultâneas sobrescrevam o mesmo cookie global. O log real anterior comprova um cookie presente e divergente, mas não comprova que concorrência foi a causa.
- Mantém o `state` aleatório de 256 bits, expiração de 10 minutos, consumo único no SQLite, comparação constante e atributos `Secure`, `HttpOnly`, `SameSite=Lax` e `Path=/oauth/meta/callback`.
- Sem alteração de NGINX, Ingress, opções, banco, credenciais, slug, porta, interface Mensagens/Editorial ou outros add-ons.
- Testes do módulo OAuth: 18/18 passaram em execução offline isolada com os arquivos do SHA de origem. Build do Dockerfile pelo Supervisor e teste real no HA ainda pendentes.
- Não repetir autorização Meta nem habilitar webhook, assinatura, envio de Direct, respostas automáticas ou publicações nesta etapa.

## 0.1.12 — diagnóstico de cookie OAuth e contexto do proxy — 20/11/2026

- **Distribuição:** versão 0.1.12 publicada em `mmcromero/hassio-addons:main/instagram-central/` em 20/11/2026. O build do Supervisor, a suíte integral do Dockerfile, a instalação e a homologação real continuam pendentes. A publicação não altera o Raspberry, NGINX ativo, opções ou credenciais.
- Inclui as correções já publicadas em 0.1.11: `redirect_uri` na troca do código, armazenamento por `account_registry.credential_root`, tratamento de erro de verificação e testes de regressão.
- Distingue no callback três situações sem registrar valores: cookie `ig_oauth_state` ausente, duplicado ou divergente do `state`.
- Adiciona teste de navegador e proxy **sem Meta**: `/oauth/meta/start?probe=1` exige a mesma autenticação administrativa, emite cookie temporário (60 s) com o mesmo escopo do OAuth e redireciona à rota pública existente de callback. A callback confirma cookie, host e HTTPS sem criar estado OAuth, trocar token ou abrir o Facebook.
- Exibe **Testar navegador e proxy (sem Meta)** na Central, em nova aba; nenhuma rota pública nova nem alteração de NGINX exigida.
- Registra apenas indicadores booleanos `redirect_authority_match` e `forwarded_https` para separar origem/Host e encaminhamento HTTPS do NGINX.
- Mantém `Path=/oauth/meta/callback`, `Secure`, `HttpOnly` e `SameSite=Lax`; não amplia o escopo do cookie sem evidência.
- Não altera configuração ativa do NGINX, Ingress, opções do Home Assistant ou painel da Meta. Não habilita mensagens, webhook, envio ou publicação.
- Testes dirigidos adicionados; execução ainda não comprovada nesta etapa.

## 0.1.11 — correção da troca de código OAuth Meta (redirect_uri obrigatório) — 20/11/2026

- **Diagnóstico da causa raiz (P0):** a requisição de troca de código por token de acesso (`oauth_meta.exchange_code`) para a Meta Graph API (`https://graph.facebook.com/{version}/oauth/access_token`) omitia o parâmetro `redirect_uri`. Conforme a especificação OAuth 2.0 (RFC 6749 §4.1.3) e as regras da Meta Graph API, quando `redirect_uri` é informado na autorização inicial (`/dialog/oauth`), o mesmo valor idêntico é obrigatório na requisição de troca do código. A ausência causava rejeição pela Meta (HTTP 400), levantando `OAuthError("Meta authorization exchange failed")` na etapa `exchange_code` e retornando ao navegador `{"error":"OAuth refused or expired"}`.
- **Correção da troca de código:** inclusão explícita de `"redirect_uri": cfg["meta_oauth_redirect_uri"]` nos parâmetros de `oauth_meta.exchange_code`, alinhado à documentação e ao endpoint de autorização.
- **Isolamento de credenciais multi-contas:** padronização da gravação de tokens criptografados (`store_token`) em `server.py` utilizando `account_registry.credential_root(...)`, assegurando compatibilidade retroativa para a conta primária `umdoislab` (`/data`) e isolamento nativo para futuras contas secundárias (`/data/accounts/<business_id>`).
- **Diagnóstico ampliado de conexão:** tratamento específico de `instagram_connection.ConnectionError` no callback para registro seguro do motivo da rejeição da conta Instagram nos logs sem expor tokens ou segredos.
- **Testes de regressão:** adicionados testes em `test_oauth_meta.py` e `test_http.py` comprovando envio do `redirect_uri` correto na chamada Graph API e sucesso de autenticação no fluxo ponta a ponta.
- **Compatibilidade:** preservados slug (`umdoislab_instagram`), SQLite, dados em `/data`, Ingress, portas, Editorial, Mensagens e arquitetura multi-contas. Sem migrações destrutivas.

## 0.1.10 — diagnóstico seguro de retorno OAuth e nova aba — 20/11/2026

- **Correção de experiência:** o link `Conectar Instagram pela Meta` abre em nova aba com `target="_blank"` e `rel="noopener noreferrer"`, evitando que a interface incorporada do Home Assistant tente abrir a autorização Meta dentro de iframe.
- **Diagnóstico de falha real:** a Meta retornou a `/oauth/meta/callback`, mas a Central exibiu `OAuth refused or expired`; a conta permaneceu não verificada. O callback agora registra **somente a etapa interna** de falha (`parse_callback`, `consume_state`, `exchange_code`, `verify_instagram_account` ou `store_credential`) e uma razão interna segura. A resposta pública continua genérica e não expõe credenciais.
- **Teste de regressão adicionado:** valida presença de nova aba e mensagem de etapa `exchange_code` sem imprimir state ou código OAuth. O teste foi incluído na suíte de build do Supervisor, mas sua execução ainda precisa ser comprovada no hardware alvo.
- **Compatibilidade:** preservar slug, nome da loja, `ingress`, portas, opções, chaves, credenciais, bancos, mídias, Mensagens, Editorial e demais add-ons. Sem migração destrutiva. Não habilita publicações externas nem respostas automáticas.
- **Esteira:** procedimento `hassio-addons/CONTRIBUTING.md` P0. Sem Actions. Publicação no catálogo e instalação no Supervisor são fases separadas.

## 0.1.9 — correção de falha de compilação no Supervisor (hotfix) — 20/11/2026

- **Erro real confirmado:** a atualização 0.1.8 falhou no passo Dockerfile `python3 -m py_compile`, em `tests/test_http.py:224`: `SyntaxError: bytes can only contain ASCII literal characters`. Nenhum teste da 0.1.8 foi executado pelo Supervisor após essa falha.
- **Correção restrita:** troca `b'aria-label="Módulos"'` por `'aria-label="Módulos"'.encode("utf-8")`, mantendo a verificação exata do cabeçalho. A origem foi inspecionada nos 22 arquivos Python da candidata; não foram encontrados outros literais bytes com caracteres não ASCII pelo verificador textual (não equivale ao `py_compile` integral).
- **Identidade e compatibilidade:** incremento de versão 0.1.8 → 0.1.9; sem alteração nos módulos de execução, Dockerfile, login, bancos, dados persistidos, SVG/PNG, slug, arquitetura, opções ou Meta.
- **Esteira:** seguir `hassio-addons/CONTRIBUTING.md` P0; sem GitHub Actions ou build ARM64 externo obrigatório. A prova final será o build e suíte no Supervisor durante a atualização autorizada.

## 0.1.8 — patch privado de UX e legendas locais (NÃO PUBLICADO/INSTALADO) — 20/11/2026

- **Publicação no feed:** uma única opção visível; 1 foto gera `feed`, 2 a 20 fotos geram `carousel` automaticamente. O formato interno e rascunhos anteriores continuam compatíveis.
- **Legendas:** escolha de uma legenda geral ou texto separado para cada imagem de carrossel. Persistência local aditiva no SQLite e na API privada (`captionMode`, `slideCaptions`); rascunhos 0.1.7 são preservados com modo geral por padrão. Nenhuma legenda individual é enviada à API Meta; publicação externa segue desativada.
- **Prévia de celular:** navegação anterior/próxima e indicador de posição em carrossel, incluindo texto da imagem selecionada.
- **Aprovações:** miniatura da primeira mídia, título derivado do início da legenda, resumo curto, tipo e estado nessa ordem. Clique na miniatura ou descrição abre modal central com celular grande, prévia completa e navegação apenas para leitura. Botões Editar/Aprovar/Agendar/Cancelar agenda preservados.
- **H11 — falha intermitente de mídia após sessão longa:** H11 passou por relato do proprietário depois de F5 (Story com MP4 já existente, prévia, reprodução, salvamento e aprovação), mas antes de recarregar a aba o MP4 não carregou e operações de upload/salvar produziram erro técnico de JSON. O patch passa a destacar mídia não carregada diretamente na miniatura/prévia, apresentar erro persistente junto ao formulário/Biblioteca quando uma operação falha e explicar resultados HTTP não confirmados sem afirmar que algo foi gravado ou descartado. **Causa HTTP exata ainda não identificada; não houve logs do HA.**
- **H10 — agendamento contextual:** janela de agendamento mostra a **primeira mídia**, um título derivado do início da legenda, um resumo da legenda e o tipo da publicação, sem alterar o esquema de dados. Data anterior à atual (horário de São Paulo) é recusada com mensagem clara dentro do modal, imediatamente acima de **Confirmar agenda**. Em falhas HTTP/servidor, a janela e o horário digitado permanecem, o erro fica visível e o sistema não exibe texto técnico de parsing JSON. Backend continua validando e recusando datas vencidas.
- **H09 — aviso persistente de conflito:** a API já rejeita versão antiga com HTTP 409, preservando a edição mais recente. O feedback antigo usava toast temporário, na mesma aparência de sucesso, e o proprietário não percebeu uma recusa. A candidata mostra agora **erro destacado e permanente junto ao formulário**, mantém o texto não salvo no campo, e orienta reabrir a publicação antes de tentar novamente. Os toasts de outros erros passam a ter apresentação distinta dos sucessos; contrato de versionamento e dados não foi alterado.
- **Visual unificado da Central:** Mensagens usa o tema escuro aprovado do Editorial (paleta, marca, menu lateral, topo conciso, painéis de conexão e tabela responsiva), sem trocar HTML do login nem ações internas de handoff/Meta. Ambos os módulos agora exibem botão **Sair** no cabeçalho, usando o mesmo `POST /auth/logout` existente; sem autenticação adicional.
- **Calendário após edição:** reserva anterior de data/hora é preservada em campo não executável; a publicação aparece no calendário com destaque **Aguardando nova aprovação** e botão **Aprovar** direto na lista. Reaprovação restaura automaticamente o horário se ainda futuro; se passou, mostra horário expirado e permite reagendar. Cancelar agenda continua limpando a reserva.
- **Persistência e segurança:** migração sem exclusão de dados, CSRF e mesma sessão administrativa, arquivos de mídia privados, nenhuma porta ou serviço novo. Limite de JSON de rascunho de 256 KiB para até 20 legendas de 2.200 caracteres; demais ações permanecem limitadas a 16 KiB.
- **Testes direcionados adicionados:** migração de base anterior, rascunhos persistentes, validação de payloads/limites, fluxo HTTP e roteiro Chromium de carrossel/modal. **Ainda não executados nesta conversa:** não declarar PASS, build de imagem ou homologação 0.1.8.
- **Situação:** desenvolvimento em branch privada `feat/instagram-editorial-ux-patch-001`, sem merge, publicação, atualização Home Assistant, ativação Meta ou GitHub Actions. A 0.1.7 foi publicada no catálogo (commit `b39f9edf2772f295d13180b456ff040271071329`), instalada e teve abertura visual e H01 aprovados **por relato do proprietário**; H02 passou por relato, com falha de preservação da agenda registrada.
- **Navegação após F5 no Ingress:** o retorno à tela de Mensagens foi relatado como não bloqueante. Não foi identificado mecanismo do wrapper HA que explique a troca; nenhuma mudança especulativa de roteamento/Ingress foi feita neste patch.

## 0.1.7 — Central Instagram unificada: Mensagens + Editorial (CANDIDATA PRIVADA, NÃO PUBLICADA/INSTALADA) — 20/11/2026

- Entrega a Central Editorial **dentro do mesmo add-on, painel e sessão administrativa** já usados por Mensagens, sem segundo aplicativo, login ou autenticador Meta.
- Integra a interface Editorial privada (biblioteca, upload, rascunhos, revisão, aprovação, agendamento, edição e cancelamento) ao backend HTTP e SQLite persistente. **Agenda não publica posts**; não existe executor de publicação Meta nesta candidata.
- Armazena o Editorial Umdoislab em `/data/editorial/editorial.sqlite3` e mídia em `/data/editorial/media/`. Preserva Mensagens em `/data/instagram.sqlite3`, dados existentes, sessão, chaves e credenciais legadas.
- Adiciona base multicontas com `business_id` interno separado do identificador Instagram. As rotas administrativas e de Mensagens desta entrega continuam limitadas à Umdoislab; **não ativa segunda conta real** nem herda segredos entre negócios.
- Reforça sessão e autorização, CSRF por ação/negócio, validação de upload, CSP, mídia privada, limites, versionamento transacional e bloqueio de reenvio após resultado ambíguo.
- Mantém `slug: umdoislab_instagram`, `arch: [aarch64]`, Ingress/porta interna 8099, padrão `backup: cold` e as opções `ingress_enabled:false`, `drafts_enabled:false`, `meta_oauth_enabled:false`. Não altera a Central WhatsApp, n8n, Gemini ou o NGINX.
- Atualiza Dockerfile com os módulos, interface, Pillow/tzdata e testes do add-on embutidos no build. Preserva a marca pública existente (mesmos `icon.png`/`logo.png` do catálogo).
- **Evidência de código já existente, sem repetição após alteração só documental/versionamento:** Python offline **152/152 PASS**, Chromium E2E PASS; build complementar Alpine **linux/amd64** **149/149 PASS** com CA TLS temporária do executor. O build original no executor falhou por confiança TLS, exit 1; o teste não foi feito em ambiente Codex integralmente independente. Ver [IG-PR7-GATE-001](https://github.com/mmcromero/instagram-automacoes/blob/d4a885460635d5930b8c8a1e4875e94918816dae/docs/evidence/IG-PR7-GATE-001-20261120/RELATORIO.md) e [parecer Issue #1](https://github.com/mmcromero/instagram-automacoes/issues/1#issuecomment-7040960917).
- **Status:** apenas branch privada de candidata 0.1.7, não distribuída, sem merge, Actions, publicação, instalação, ativação OAuth/webhook Meta, recebimento de DM real, envio Direct ou publicação de post. A 0.1.6 do catálogo é o pacote anterior e não inclui Editorial integrado.

## 0.1.6 — Lote 1: conexão oficial Meta e primeira DM (candidata experimental; NÃO ATIVADA) — 20/11/2026
- Corrige troca de código do Login Unificado para o contrato GET da Meta. Valida identidade da conta `@umdoislab` (ID exato) e portfólio antes de armazenar token.
- Adiciona diagnóstico visual de conexão no painel autenticado: configurações faltantes, conta verificada, webhook habilitado, assinatura solicitada, mensagens armazenadas e última entrada.
- Ações administrativas reais `Verificar acesso Meta` e `Assinar mensagens na Meta`; assinatura opt-in só do campo `messages`, nunca envia Direct. Protegidas por sessão e CSRF.
- Integra os testes de contrato Graph, OAuth e HTTP ao Dockerfile. Não altera o esquema existente nem apaga histórico do SQLite.
- Prepara fragmento HTTPS de três rotas exatas no NGINX existente, arquivado somente no repositório privado; **nenhuma alteração aplicada no Raspberry nesta branch**.
- Graph API padrão documentado `v27.0`; entradas OAuth e webhook continuam **false** por padrão. Mantém HTML login, Chrome, senha, marca e slug da 0.1.5.
- Testes locais comprovados: 9/9 Graph, 12/12 OAuth, 9/9 sessão-CSRF; hashes dos arquivos exatos conferidos. Sintaxe NGINX equivalente aprovada isoladamente. Suíte HTTP inteira e execução no Supervisor **pendentes**, sem alegar primeira DM real.
- Requer HTTPS público validado, autorização Meta, assinatura do campo messages e teste com outra conta, com segurança e revogação documentadas em `docs/IG-LOT1-REAL-001.md`.

## Em desenvolvimento — login HTML para Chrome (NÃO PUBLICADO) — 20/11/2026
- Troca a janela HTTP Basic do painel por um formulário HTML com campos `autocomplete=username` e `autocomplete=current-password`.
- Reutiliza `admin` e `panel_password` existentes; não grava nem expõe senha no código.
- Armazena apenas digest HMAC do token aleatório da sessão em SQLite; sessão expira em 12 horas e pode ser encerrada por **Sair**. Alterar senha invalida sessões antigas.
- Limite de tentativas incorretas e testes de login/logout, cookies, segurança e fluxo HTTP adicionados ao build do Supervisor.
- Mantém OAuth Meta, webhook, rascunhos e mensagens automáticas desativados; sem alteração no WhatsApp ou n8n.
- **Ainda não é uma versão de catálogo nem está instalada no Home Assistant**. Depende de revisão e autorização específica antes de publicar ou atualizar o Raspberry.

## 0.1.2 — OAuth Meta unificado (experimental, desativado por padrão) — 20/11/2026
- Adiciona login unificado Meta com `config_id`, `state` descartável, callback HTTPS e troca de código no servidor.
- Armazena credenciais cifradas no volume local do aplicativo; mantém os tokens fora da interface e dos logs.
- Todos os novos campos opcionais ficam vazios ou desativados por padrão; sem mensagens automáticas e sem ações no WhatsApp.
- Preserva painel Ingress, banco SQLite, slug e credenciais da versão 0.1.1; não muda a porta do aplicativo.
- Adiciona o pacote `py3-cryptography` e integra 4 testes de smoke + 11 testes OAuth no build local do Supervisor.
- **A publicação não configura o NGINX nem habilita o OAuth.** Instalação e homologação exigem autorizações próprias.

# Histórico — Central Instagram

## 0.1.1 — padronização da distribuição Home Assistant

- Nome público: `Fábrica de Softwares - Central Instagram`.
- `icon.png` e `logo.png` oficiais do catálogo compartilhado (mesmos blobs Git de Kanban e dos outros add-ons), inseridos na distribuição pública.
- Mantidos `slug: umdoislab_instagram`, dados SQLite, `panel_icon` interno, integração desativada e versão anterior imutável.
- Correção exclusiva de marca e versão; não instalada, nem homologada.

## 0.1.0 — primeira candidata de teste para Home Assistant (não instalada)

- Add-on experimental aarch64 com Dockerfile e Ingress.
- SQLite independente, deduplicação, fila de mensagens com reserva/ACK e handoff.
- Painel HTML autenticado, CSRF, auditoria e visualização de rascunhos.
- API interna de classificação; decisões sem envio e sem Gemini.
- Webhook Meta com HMAC-SHA256 desativado por padrão.
- Quatro verificações dirigidas sem rede executadas **durante futuro build do Supervisor**.
- Nenhum workflow n8n ou integração WhatsApp incluído na distribuição.
- Estado: preparação de candidata; sem instalação e sem homologação.


## Histórico do desenvolvimento — OAuth Meta Unified Login

- Endpoints internos de início e callback OAuth, com `state` de 10 minutos e cookie HTTPS seguro.
- Troca de código por Graph API (inativa até autorização), e token cifrado em arquivo restrito no volume `/data`.
- Metadados `meta_app_id`, `meta_login_config_id` e URL de retorno configuráveis; `meta_oauth_enabled:false` por padrão.
- 11 testes OAuth offline dirigidos, além dos testes HTTP criados para o callback; não ativa webhooks ou mensagens automáticas.
- **Não foi publicado/instalado na versão 0.1.1**. Nenhum arquivo do catálogo público modificado.
