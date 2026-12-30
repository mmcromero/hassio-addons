## 0.5.0-rc.12 — comando de autoatendimento dentro da conversa

- O proprietário escreve `desativar autoatendimento` na conversa, pelo WhatsApp da loja, e aquele contato entra nas exceções. `ativar autoatendimento` tira das exceções. Maiúsculas, acento, hífen e ponto final não importam; a mensagem inteira precisa ser o comando.
- Só vale para mensagem enviada pela própria conta e confirmada na Evolution autenticada. O texto é lido desse registro, nunca do webhook. Cliente, grupo e resposta do robô não disparam o comando.
- Depois de gravar, a Central apaga a mensagem do comando para todos. Se não conseguir apagar, a regra continua gravada.
- Os dois comandos encerram a pendência da conversa. Nenhuma mensagem é enviada.

## 0.5.0-rc.11 — Retomada do Pinkman no WhatsApp

- Uma mensagem enviada pela conta já não pausa a conversa inteira. A Central cancela respostas automáticas anteriores ainda pendentes.
- Uma conversa bloqueada pela regra antiga volta ao fluxo quando chega um novo texto elegível com horário posterior à saída registrada.
- O atendimento humano, os pedidos de transferência e as exclusões continuam valendo. A atualização não envia mensagens.

## 0.5.0-rc.10 — relatório operacional diário

- Relatório read-only por conta, janela de 24 h, entradas observáveis, respostas aceitas, fila humana e cobertura explícita. Sem conteúdo de mensagem; histórico anterior à medição pode não estar disponível.
- Preserva apresentação e frase humana da versão instalada anterior, regras autoritativas da Central, exclusões, handoff, claim e idempotência. Não altera modo ou envia mensagens.

# Histórico da Central Umdoislab — fonte de desenvolvimento

**Fonte:** repositório privado `mmcromero/whatsapp-automacoes`.
**Distribuição:** `mmcromero/hassio-addons/umdoislab-central/`.
**Publicação:** somente pelo procedimento universal [`hassio-addons/CONTRIBUTING.md`](https://github.com/mmcromero/hassio-addons/blob/main/CONTRIBUTING.md), complementado por [`DISTRIBUICAO-HA.md`](DISTRIBUICAO-HA.md).

## 0.5.0-rc.9 — apresentação do Pinkman e pedido de pessoa (26/12/2026)

- Regra de apresentação (decisão do Marco): o Pinkman se apresenta na primeira conversa, depois de 24 h sem mensagens e quando volta a responder depois de um atendimento humano (Concluir no painel ou pelo agente). No meio de conversa ativa não repete. Só o recibo já aceito é esquecido; reservas em andamento ficam intactas. Data ilegível não repete a apresentação.
- Quando o cliente pede uma pessoa (pelo núcleo, pelo adaptador ou com "sim" à oferta), o aviso passa a ser "Beleza! Vou chamar o Marco pra falar com você. Assim que possível ele te responde.". Falhas técnicas e conversas vagas continuam com o aviso padrão. A mensagem pronta do Instagram mantém o próprio aviso.
- Sem mudança em modo, listas, exclusões, janela, claim ou idempotência.

## 0.5.0-rc.8 — atendimento por agente autorizado (26/12/2026)

- Nova API interna `/agente/v1/` para o MCP Universal: consultar estado, regras e resumo de uma conversa; alterar estado (assumir, aguardar, resolver, retomar automático), adicionar ou remover um contato de teste ou exclusão e trocar o modo da conta.
- Escopos separados por credencial: `agent_read_secret` (leitura) e `agent_write_secret` (escrita), opcionais. Sem credencial, o escopo fica desligado. Credencial igual à da ponte ou da Evolution é recusada.
- Escritas usam as mesmas funções do painel (extraídas sem mudança de comportamento), sob a trava da conta, com idempotência por `operacao_id`, verificação opcional do estado ou modo esperado e auditoria sem telefone, texto ou token.
- Nenhuma rota envia mensagem, chama a Evolution, dispara IA, cria atendimento ou reprocessa eventos. Modo `new` continua exigindo baseline real.

## 0.5.0-rc.7 — reconciliação da fonte com o catálogo instalado (26/12/2026)

- As versões 0.5.0-rc.6 (apresentação do Pinkman em teste restrito) e 0.5.0-rc.7 (passagem do Instagram para o WhatsApp) foram publicadas direto no catálogo `mmcromero/hassio-addons` (commits `31cf38d` e `f249c59`), sem passar por esta fonte.
- Esta reconciliação importa os blobs exatos da pasta instalável rc.7 (`f249c59`) sobre a rc.5 desta fonte (`b5eb12d`). Todos os arquivos de runtime e de teste ficam idênticos ao catálogo; a documentação exclusiva da fonte é preservada. `config.yaml` passa a usar o nome com prefixo "Fábrica de Ideias - ", igual ao instalado.
- Nenhum comportamento novo. Detalhe por arquivo em `docs/RECONCILIACAO-RC7.md`.

## 0.5.0-rc.5 — alinhar regressões multicontas à regra RC3 (24/11/2026)

- Build ARM64 RC4: 241 testes raiz executados, duas falhas em expectativas antigas de estado human para origem incerta. A suíte dirigida separada não foi alcançada.
- Corrige exclusivamente duas expectativas históricas: pending/origin_review, envio automático e oferta de escolha bloqueados, motivo origin_unverified. Mantém prova de isolamento, classificação uncertain e ausência de replay.
- Nenhum código de runtime alterado; gate integral permanece obrigatório. RC3 continuou instalada após build recusado.

## 0.5.0-rc.4 — candidata Etapa 2, somente fonte privada (24/11/2026)

- API Stage 2 restrita ao modo tests, admissão de curta duração, vínculo à mensagem original e revogação por estado humano ou política; handoff sem novo inbound, envio no máximo uma tentativa.
- Compatível com adapter candidato do PR #30 de n8n-plataforma; rotas legadas e workflows ativos inalterados. A versão instalada e publicada permanece 0.5.0-rc.3.
- Dockerfile com validação obrigatória dos 16 módulos de teste raiz e teste dirigido da ponte, antes de gerar imagem final; não importa os testes ou bancos temporários para runtime. Se faltar um arquivo ou houver falha, build não produz imagem candidata.
- Evidência executada: 9/9 testes Python/SQLite dirigidos (módulo e teste exatos), 21 cenários e 153 assertions do grafo offline do adapter/núcleo com serviços simulados. Seis novos testes HTTP do servidor real incluídos, ainda não executados. Suíte integral e build ARM64 pendentes de execução em ambiente isolado; não declarar homologação.
- Nenhuma publicação, instalação, alteração de credenciais, worker ou catálogo nesta preparação.

## 0.5.0-rc.3 — revisão segura de origem incerta sem assumir atendimento humano (20/11/2026)

- Corrige `observe_outgoing()`: eco `fromMe=true` comprovado na Evolution, mas sem correspondência em `bot_outbound_ids`, permanece `classification=uncertain` e **não cria nem promove `status=human`**.
- Contato de origem incerta entra em quarentena como `status=pending` e `choice_state=origin_review`; a Central bloqueia respostas automáticas, ofertas e recuperação até revisão explícita. Atendimento humano realmente confirmado permanece `human`, sem alteração.
- Preserva `last_message` e `last_message_id` em conversas existentes e mantém observações idempotentes; `resolve` no painel Ingress já existente libera uma conversa após revisão, sem criar endpoint novo.
- Mantém `bot` para eco cujo ID pertence a `bot_outbound_ids`, sem bloquear o contato. O Gateway n8n aprovado e o workflow Comercial não são alterados por este pacote.
- **Testes:** 7 novos testes de regressão versionados em `test_central.py`. Em ensaio isolado de SQL/estado, 7 PASS; a suíte integral da branch ainda não foi executada e não recebe status PASS nesta versão.
- Sem mudança de esquema SQLite, slug, opções/segredos, UI, worker, webhook, outros add-ons ou dados persistentes. Estados `human` já presentes **não são convertidos automaticamente**, pois podem representar atendimentos humanos legítimos. O operador deve usar `Resolver` na conversa de teste identificada após a atualização e revisão.

## 0.5.0-rc.2 — vínculo PN/LID na resposta do sendText (20/11/2026)

- Corrige o reconhecimento do ID retornado pela Evolution quando `key.remoteJid` é um LID numérico com `key.remoteJidAlt` igual ao PN destinatário; conserva a aceitação PN direta.
- A validação exige `fromMe is True`, ID sintaticamente válido e vínculo PN exato. Não converte grupos, LID sem mapeamento, número divergente nem eco sem prova em mensagem do robô.
- A resposta `/bridge/send-auto` continua `accepted_not_confirmed`, sem expor o ID do destinatário. O ID comprovado é persistido na tabela `bot_outbound_ids` da mesma conta.
- Roteamento de eco no Gateway n8n corrigido/publicado em versão `8fe90509-1af2-4936-852a-817c5a842578`; essa alteração é independente do pacote da Central.
- Teste dirigido executado localmente: **16/16 PASS** do helper isolado com a implementação idêntica à fonte; dois testes de regressão no módulo de outbox e um fluxo `sendText` simulado → SQLite → eco incluídos na fonte para execução posterior no ambiente de suíte. Não declarar a suíte completa nova como executada.
- Sem migração, sem novos segredos, sem instalação, sem habilitar worker e sem alteração do slug, UI ou dos workflows Comerciais.

## 0.5.0-rc.1 — candidata multicontas para a Central WhatsApp original (20/11/2026)

- Versão definida no manifesto da **fonte privada**, commit de código M002 testado `33ea55f67f94c21b5b61ed80abbfdc72bd39f3bd`; identificação `umdoislab_central` preservada, nome exibido `Fábrica de Softwares - WhatsApp Umdoislab`.
- Única conta real ativa: `acct_001`/Umdoislab, persistência legada `/data/central.sqlite3`; estrutura pronta para contas isoladas futuras, sem abas novas.
- Verificação PN/LID autenticada, política, observação de saídas, idempotência, outbox e recuperação isoladas por conta. **Worker permanece desligado** e o webhook ativo do n8n/Evolution não é modificado.
- Testes relatados pelo Codex: **225 Central + 5 ferramentas = 230 PASS, 0 FAIL/ERROR/SKIP** (código no SHA citado); revisão estática posterior concluída. Build, instalação e homologação reais no Raspberry **ainda não realizados** nesta entrada.
- A candidata deve ser distribuída somente em `hassio-addons/umdoislab-central/` pela norma P0. Não criar novo add-on LAB. O corte/publicação e a atualização no Home Assistant são etapas distintas.

## WA-MULTI-001 / M002 — correção PN/LID, 20/11/2026 (somente branch)

- Prova autenticada de saída por PN com fallback LID somente após ausência comprovada; vínculo PN exato, LID/ID/direção/timestamp válidos e duplicatas SQL não conflitantes.
- Falha fechada em 401/timeout, dados malformados, paginação parcial e conta/credencial divergente; nenhuma alteração na classificação bot/uncertain ou autorização de replay.
- 22 regressões novas; suíte completa: **225 Central + 5 tools = 230 PASS**, zero FAIL/ERROR/SKIP. [Relatório/recibo M002](../docs/WA-MULTI-001-M002-RELATORIO.md).
- **Registro histórico do lote M002:** naquele momento não havia nova versão de pacote. A candidata 0.5.0-rc.1 foi definida posteriormente; sem migração de banco ou ativação de worker.

## WA-MULTI-001 — preparado no PR #10, 20/11/2026

- Registro interno de contas, resolução segura por instância e configuração isolada; somente Umdoislab ativa (`acct_001`).
- SQLite por conta preservando o arquivo legado, rotas administrativas/bridge com contexto explícito e prefixo de extensão, sem alteração da UI.
- Fila, consulta autenticada Evolution e recuperação vinculadas ao banco, instância e credenciais corretos; worker permanece desligado.
- Testes sintéticos de autenticação, isolamento, recuperação e concorrência; ver contagens reais no [relatório](../docs/WA-MULTI-001-RELATORIO.md).
- Retirada do LAB preparada em branch separada do catálogo. Destino único é o slug original. **Nota histórica:** nessa entrega ainda não havia nova versão de pacote; posteriormente foi definida a candidata 0.5.0-rc.1.

## Histórico anterior da preparação — PR #10 (ainda não homologado no HA)

- **Histórico de nomenclatura:** o nome intermediário foi **Fábrica de Softwares - Umdoislab Central de Atendimento**; a candidata 0.5.0-rc.1 fixa **Fábrica de Softwares - WhatsApp Umdoislab**. Slug preservado.

- Registro idempotente de eventos, outbox de mensagens e cancelamento em tomada humana.
- Bloqueio de recuperação quando houve resposta manual, saída automática anterior, mensagem posterior ou histórico incompleto.
- Reconciliação das partições WhatsApp PN (`remoteJid`) e LID (`remoteJidAlt`) com validação de identidade e duplicidade.
- Pré-teste de autenticação Evolution e observação de `fromMe` com confirmação via API.
- Testes locais de regressão e integrações de laboratório do n8n realizados em separado. **Não confundir com instalação da branch no Raspberry.**
- **Histórico superado:** antes do corte, o manifesto da branch registrava `version: 0.4.0`. Isso foi corrigido na candidata 0.5.0-rc.1, mantendo o mesmo slug.
- LAB separado **publicado** em `hassio-addons:main/umdoislab-central-lab/`, versão `0.4.1-rc.1`, slug `umdoislab_central_lab` e registro único no catálogo, commit `d73cebc3504d0f800501bcb6a30e92db7d98dd9e`. Sem publicação da implementação do PR #10 na pasta `umdoislab-central/` atual, sem instalação nem homologação no Raspberry.

## 0.4.0 — versão do pacote versionado no catálogo

- Manifesto `name: "Fábrica de Softwares - 12Labs Central de Atendimento"`, `slug: umdoislab_central`, `arch: [aarch64]`, Ingress porta `8099`.
- Ícones `icon.png` e `logo.png` idênticos aos do catálogo público, pelos hashes Git. Nenhuma alteração de identidade visual ou slug neste PR.
- A versão do pacote no catálogo **não comprova** o número instalado no HA.

### Observação de histórico

O README e INSTALACAO.md contêm documentação histórica das versões 0.1.0–0.3.0. Regras atuais de publicação seguem o P0 do catálogo, não gates antigos de QEMU/Actions.
