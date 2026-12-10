# Changelog

## 0.1.41 — 2026-12-09
- Download original binário de fotos da biblioteca Produtos, com nome e MIME, via autenticação existente.
- Filtro opcional por categoria na API v2 de itens; prévias, classificação e vídeo preservados.
- Testes de autorização, escopo e integridade adicionados.

## 0.1.40 — 2026-12-04
- Adiciona checkbox Autoplay ao visualizador da Galeria, desligado por padrão.
- Quando ativado, inicia a reprodução de vídeos ao navegar para outra mídia de vídeo por botões ou setas do teclado; imagens não são reproduzidas.
- O primeiro vídeo aberto não inicia sozinho. O autoplay só é acionado por uma ação explícita de navegação, respeitando a política de reprodução do navegador.
- Se o navegador bloquear a reprodução automática, informa o usuário para iniciar pelo controle do player.
- Preferência mantida enquanto a página estiver aberta; não é persistida entre recargas.

## 0.1.39 — 2026-12-04
- Expande a visualização da Galeria para quase toda a área útil da tela, mantendo os controles de fechar e navegar.
- Pausa e cancela a geração de miniaturas de vídeo enquanto o visualizador está aberto, evitando concorrência com a reprodução.
- Antecipação limitada aos vídeos imediatamente anterior e próximo, carregando somente metadados e reutilizando o elemento preparado ao navegar.
- Reutiliza o player ao voltar para a mídia imediatamente anterior; libera os vídeos antecipados que saem da vizinhança.
- Não baixa vídeos inteiros antecipadamente nem altera originais; mantém streaming HTTP Range e fallback de codec.

## 0.1.38 — 2026-12-04
- Amplia o preview do Tinder de Categorias em telas desktop.
- Adiciona espaçamento entre os filtros e a grade da Galeria.
- Amplia a modal de mídia, adiciona botão X e navegação anterior/próxima por botões e setas esquerda/direita do teclado, respeitando os filtros ativos.
- Mantém a versão mobile responsiva e interrompe o vídeo anterior ao navegar.
- Não altera API, banco, classificações, arquivos originais ou permissões.

## 0.1.37 — 2026-12-02
- Perfil integrado PORTAL-TOOL-STD-001: mesma UI, API e dados; allowlist exclusiva v2, health autenticado e bloqueio de limpeza/reset no contexto integrado.

## 0.1.36 — 2026-12-02
- Sondagem do comprimento lógico do download autenticado com Range 0-0; validação estrita da representação e intervalos. Não usar tamanho indexado para reprodução.

## 0.1.35 — 2026-12-02
- Vídeos anuais lidos na mesma API FileBrowser autenticada dos metadados, com Range verificado e fallback de leitura sequencial sem cópia; não usar a montagem divergente.

## 0.1.34 — 2026-12-02
- Vídeos do acervo anual em biblioteca própria e Galeria original, sem alterar a limpeza de fotos.
- Filtros por tipo, player com duração e tela cheia, miniaturas de vídeo sob demanda no navegador.
- Streaming Range, fallback com download original para codecs incompatíveis, sem transcodificação ou cópias persistentes.

## 0.1.33 — 2026-12-02
- Bibliotecas por pasta mapeada em /media ou /share, sem copiar mídias; montagem somente leitura.
- Tinder de Categorias único com cadastro, renomeação e arquivamento de categorias, Voltar e destaque da decisão anterior.
- Catálogo SQLite independente e compatível com decisões existentes; Galeria e limpeza original preservadas.
- Fotos e vídeos em novas bibliotecas, com reprodução conforme suporte do navegador.

## 0.1.32 — 2026-12-01
- Tinder de Produtos com seis categorias persistidas separadamente da triagem original e filtros na Galeria.
- Marca as 20 fotos pendentes somente após plano exato e confirmação, sem exigir prévia.
- Limpeza física seletiva com plano de arquivos, confirmação literal, verificação da decisão, quarentena, purga e auditoria por foto; falhas interrompem o lote.
- Contadores refletem somente fotografias ainda presentes no inventário.

## 0.1.31 — 2026-11-29
- Adiciona Pular foto: não grava decisão, mantém a imagem sem classificação e avança; itens pulados podem ser revistos após finalizar a fila ou reabrir o painel.
- Corrige sobreposição de ações quando a prévia falha (ex.: DNG com HTTP 415).
- Buffer mantém três próximas fotos e não interrompe antecipação por uma prévia indisponível. Contador separa fotos puladas de classificadas.

## 0.1.30 — 2026-11-29
- Tinder usa prévia pequena, decodificada antes da exibição, com buffer temporário de três próximas fotos e uma requisição antecipada por vez.
- Atualiza contadores e fila localmente após confirmação de gravação; elimina nova varredura do acervo a cada decisão.
- Preserva layout, categorias, dados, Galeria e segurança; sem ampliação por toque no Tinder.

## 0.1.29 — 2026-11-29
- Ajusta a experiência mobile do Tinder: os três botões existentes ficam sobre a parte superior da fotografia, sem criar controles novos.
- Oculta o cabeçalho global somente no painel Tinder; as abas Tinder manual e Galeria permanecem no topo.
- Move título, contador e caminho da imagem para abaixo da fotografia; ao abrir a Galeria, o cabeçalho global volta a aparecer.
- Mantém `bridge/web/index.html` e `addon/web/index.html` sincronizados; testes estáticos correspondentes acompanham a interface.

## 0.1.28 — 2026-11-29
- Ao abrir o app, inicia automaticamente o Tinder manual (antes o painel ficava em estado de carregamento até clicar novamente na aba Tinder).
- Mantém a Galeria completa acessível pela aba própria; o Tinder continua restrito às fotografias sem classificação.
- Teste estático garante o acionamento automático de `tinderLoad()` no carregamento inicial.


## 0.1.27 — 2026-11-29
- Restaura a navegação entre Tinder Manual e Galeria completa; remove a ocultação global que escondia galeria, modal e indicadores.
- Galeria lista o inventário integral das quatro pastas anuais, independentemente de classificação, com filtros para sem classificação e cada uma das três categorias manuais.
- Cabeçalho apresenta total, classificadas, sem classificação e contagem individual das três categorias.
- Endpoint local `/v1/media` fornece inventário e decisões locais; o Tinder continua usando `/v1/tinder`, que retorna exclusivamente imagens sem classificação.
- Classificar no Tinder remove a foto da fila e atualiza os indicadores; a foto permanece na Galeria com sua categoria.
- Adiciona teste HTTP garantindo que a Galeria contém todas as fotos enquanto o Tinder contém apenas as sem classificação.
- Sincroniza `bridge/` (fonte canônica) com `addon/` (pacote espelhado) para serviço, testes e interface; ambos passam a carregar a mesma implementação 0.1.27.
- Corrige teste estático legado que ainda exigia `MINIATURAS_3D`, removido do fluxo atual; passa a validar os três rótulos aprovados.


## 0.1.26 — 2026-11-29
- Introduz catálogo local persistente em `/data/media_inventory.json`, gerado diretamente do FileBrowser e restrito às quatro pastas anuais aprovadas.
- O endpoint do Tinder atualiza e grava esse inventário local antes de calcular pendências; não lê manifesto, sugestões ou Data Tables do n8n.
- Adiciona teste de persistência do inventário local e identifica a interface como Tinder Manual.


## 0.1.25 — 2026-11-29
- Oculta a Galeria antiga baseada em manifesto n8n, seus filtros, contadores e modal. O Tinder manual passa a ser a única interface visível, evitando exibir sugestões/classificações legadas.


## 0.1.24 — 2026-11-29
- Move o inventário Tinder para a classe MediaBridge, usando seu cliente FileBrowser; corrige a referência que causava falha de build/teste nas versões 0.1.21–0.1.23.
- Mantém teste de integração com cliente simulado compatível com o contrato da ponte.


## 0.1.23 — 2026-11-29
- Corrige o endpoint do Tinder para chamar a enumeração de imagens no cliente FileBrowser, onde o método está implementado.
- Corrige o teste de inventário para invocar o método no objeto correto.


## 0.1.22 — 2026-11-29
- Ajusta os testes legados do Tinder para validar o novo inventário direto das quatro pastas anuais e as três categorias; elimina asserções antigas vinculadas ao manifesto n8n.
- Adiciona teste HTTP de persistência/retomada e de reset das classificações locais, fila e cache legado.


## 0.1.21 — 2026-11-29
- Tinder manual independente do manifesto e da classificação automática: inventaria recursivamente somente Fotos de 2023, Fotos de 2024, Fotos de 2025 e Fotos de 2026.
- Três decisões: Não interessa, Um Dois Lab Produtos e Um Dois Lab Institucional.
- Interface com botão vermelho grande à esquerda e dois botões empilhados à direita; nome da marca sempre por extenso, sem numerais.
- Reset explícito das classificações locais, fila de decisões e cache legado; originais preservados.
- Testes cobrem as três decisões, reset, inclusão exclusiva das quatro pastas anuais e exclusão de sidecars/vídeos.


## 0.1.20 — 2026-11-29
- Exclui vídeos, áudio e documentos da fila manual do Tinder; somente extensões de imagem/fotografia entram na revisão.
- O contador passa a considerar somente imagens do manifesto, não todos os ativos mistos.
- Teste de regressão inclui MP4 pendente e garante que não apareça na fila.


## 0.1.19 — 2026-11-29
- Corrige a quebra de linha do teste dirigido que impedia a compilação ARM64 da candidata 0.1.18.


## 0.1.18 — 2026-11-29
- Restringe o Tinder às fotografias pendentes do manifesto (600 ativos), sem varrer outras 5 mil mídias do diretório.
- Exclui as classificações automáticas aceitas, decisões humanas e itens já enfileirados.
- Teste dirigido garante que imagens fora do manifesto não entrem na fila.


## 0.1.17 — 2026-11-29
- Adiciona Tinder manual independente do n8n, com decisões locais append-only e retomada após gravação.
- Exclui da fila decisões humanas já registradas e sugestões automáticas aceitas no manifesto.
- Preserva arquivos originais; permite classificar 1-2_LAB sem exigir grupo nesta primeira etapa.
- Testes dirigidos cobrem persistência e exclusão/retomada da fila.


## 0.1.16 — 2026-11-29
- A galeria exibe o estado real do snapshot (SYNCED/aguardando) e o horário da última sincronização.
- Contador e filtro de pendentes excluem decisões já enfileiradas ou confirmadas, evitando contagem incorreta durante o ciclo de sincronização.

## 0.1.15 — 2026-11-29
- Inverte a sincronização: n8n envia o snapshot do manifesto para cache persistente do Media Bridge; o navegador não chama webhooks do n8n.
- Decisões humanas entram em fila JSONL persistente com permissão 0600; n8n busca a fila, atualiza a Data Table e só confirma após releitura positiva.
- Adiciona endpoints autenticados para sincronização do manifesto, consulta de decisões pendentes e ACK; a galeria consulta o cache local e mostra decisões aguardando/confirmadas.
- Remove dependência de comunicação Media Bridge → n8n e elimina os webhooks experimentais.
- Testes dirigidos cobrem persistência, idempotência, autenticação, fila e confirmação.

## 0.1.14 — 2026-11-29
- Preserva no log/resposta sanitizada o status HTTP e o detalhe retornado pelo n8n quando o manifesto recusa a chamada, facilitando diagnóstico sem expor credenciais.
- Adiciona teste unitário para resposta HTTP 403 e garante que a chave não apareça na mensagem de erro.

## 0.1.13 — 2026-11-29
- Mantém X-Bridge-Key no tráfego servidor-servidor e remove o encaminhamento de X-Hass-Source para o n8n; esse marcador identifica a origem no proxy HA e não deve ser retransmitido entre serviços.
- Teste unitário garante que GET/POST usem X-Bridge-Key sem encaminhar X-Hass-Source.

## 0.1.12 — 2026-11-29
- Corrige a integração com o manifesto n8n: o Media Bridge envia X-Bridge-Key exclusivamente no tráfego servidor-servidor.
- Webhooks da galeria passam a exigir Header Auth com a credencial X-Bridge-Key; removida a dependência de whitelist de IP de containers.
- A chave permanece no ambiente do add-on e nunca é enviada ao navegador ou registrada em URLs.
- Teste unitário verifica o envio do cabeçalho privado em GET e POST.

## 0.1.0 — 2026-11-28
- Primeira versão do add-on interno Media Bridge.
- Modo seguro de inicialização sem credenciais.
- Integração FileBrowser Quantum com descoberta dinâmica do prefixo Ingress.
- Listagem, metadados, previews, criação de pastas, movimentação de arquivos e quarentena.
- SHA-256 antes/depois de movimentações.
- API interna protegida por chave dedicada; sem publicação de porta no host.

## 0.1.1 — 2026-11-28
- Na configuração instalada, o identificador de fonte FileBrowser foi confirmado como `Default` (sensível a maiúsculas/minúsculas); o valor inicial `default` foi corrigido no branch `desenvolvimento` para a próxima candidata.
- Exige identidade técnica não-administradora `catalogo-bridge` com permissões view/download/modify/create/delete no escopo exclusivo da cópia de trabalho.
- Adiciona `POST /v1/purge-quarantine`, restrita a arquivos individuais diretamente dentro de quarentena identificada.
- Registra intenção antes da exclusão, calcula SHA-256 e confirma ausência do arquivo após DELETE.
- Mantém sem endpoint de exclusão genérica, sem overwrite e sem acesso direto ao filesystem do host.
- Build ARM64 do Supervisor concluído; `py_compile` e suíte unitária executados com sucesso no Dockerfile.

## 0.1.2 — 2026-11-29
- Corrige a validação de tipo de recurso: o FileBrowser Quantum retorna MIME types para arquivos (`image/jpeg`, `application/json`) e `directory` para pastas; a ponte agora rejeita somente diretórios nas operações que exigem arquivo.
- Sincroniza o pacote add-on com os arquivos canônicos `bridge/service.py` e `bridge/test_service.py`.
- Mantém o identificador da fonte FileBrowser como `Default`.
- Sem mudanças no contrato de API, escopo, permissões ou política de quarentena/purga.
- Build ARM64 e suíte unitária pelo Supervisor: pendentes nesta candidata.


## 0.1.2 — 2026-11-29
- Corrige validação dos MIME types FileBrowser em movimentação e purga: arquivos usam MIME type; somente `directory` é rejeitado.
- Corrige valor padrão da fonte FileBrowser para `Default`.
- Build ARM64 e 25 testes executados com sucesso no Supervisor.
- Teste real de movimentação e restauração aprovado com SHA-256 idêntico; nenhuma mídia excluída.


## 0.1.3 — candidata em desenvolvimento (29/11/2026)
- Adiciona `GET /v1/search`, consulta somente leitura ao índice do FileBrowser Quantum, limitada ao escopo autorizado da identidade técnica.
- Retorna resultados com caminho, tamanho, datas, tipo MIME e disponibilidade de preview, permitindo inventário em páginas pela interface HA MCP.
- Limite por consulta: 1–1000 resultados; consultas que atingirem 1000 devem ser subdivididas para não omitir itens.
- Não altera arquivos do acervo, não calcula hashes em lote e não executa movimentações.
- **Ainda não publicada nem instalada.** `py_compile`, suíte unitária (29 testes definidos) e build ARM64 do Supervisor pendentes.


## 0.1.4 — candidata Galeria visual (29/11/2026)
- Interface visual mobile-first integrada ao próprio Gerenciador de Mídias via Ingress do Home Assistant.
- Navegação pelas nove pastas do acervo, miniaturas sob demanda, busca local, filtros de revisão e visualização ampliada.
- Registra decisões humanas append-only em /data/reviews.jsonl: 1-2_LAB, NAO_INTERESSA e REVISAR.
- Para 1-2_LAB, exige grupo MINIATURAS_3D, BRINCOS ou INSTITUCIONAL.
- Não move, renomeia, coloca em quarentena ou exclui fotos; operações de arquivo continuam protegidas pela chave privada da ponte.
- Valida peer e cabeçalho dinâmico do Ingress; não expõe segredos no navegador.


## 0.1.5 — candidata de correção (29/11/2026)
- Corrige validação de parâmetros da busca na camada MediaBridge, para que testes com cliente simulado e clientes reais apliquem os mesmos limites.
- Corrige persistência JSONL das decisões da galeria, gravando separadores de linha reais para permitir leitura do histórico.
- Corrige resposta de modo seguro: rotas operacionais retornam 503 quando não há configuração, sem exigir chave antes de informar o estado.
- Build 0.1.4 falhou em 5 testes e 1 erro; correções registradas antes de nova tentativa. Build 0.1.5 pendente.


## 0.1.6 — candidata de integração HA-MCP (29/11/2026)
- Confia no proxy interno HA-MCP somente quando o peer é 172.30.32.1 e X-Hass-Source é core.ingress; mantém a validação do X-Ingress-Path.
- Build ARM64 concluído; app instalado e iniciado. A página HTML respondeu HTTP 200 pelo proxy Ingress.
- A leitura da pasta retornou 2.950 nomes em files[]; a interface esperava objetos e não renderizava fotos. Correção preparada em 0.1.7.

## 0.1.7 — candidata de compatibilidade da listagem (29/11/2026)
- Normaliza FileBrowser /api/resources/items: o Quantum retorna {files: [nomes]} e a galeria agora converte cada nome em item de interface antes de filtrar imagens.
- Mantém preview real pela ponte, classificação humana e persistência append-only.
- Build ARM64 e homologação visual pendentes.


## 0.1.8 — Galeria integrada ao manifesto n8n (29/11/2026)
- Apresenta sugestões já persistidas na Data Table do n8n junto às miniaturas, com confiança, justificativa e notas visuais.
- Registra decisões humanas diretamente no manifesto, por IDs únicos e com trilha de auditoria.
- Preserva os campos originais de classificação da IA; não cria histórico paralelo como fonte de verdade.
- Retira a seleção de grupo da confirmação inicial de pertencimento.
- Mantém imagens sem sugestão identificadas como aguardando IA, sem iniciar classificação em massa.
- Adiciona cliente HTTP interno autenticado entre Media Bridge e n8n; a chave não é enviada ao navegador.


## 0.1.9 — corrigir porta interna do n8n (29/11/2026)
- Corrige o destino interno da API n8n para `a0d7b954-n8n:80`, respeitando a porta do container indicada pelo Supervisor (80/tcp → 5678 no host).
- Mantém a API protegida por allowlist do IP interno do Media Bridge; nenhuma chave de autenticação adicional é exposta.


## 0.1.10 — encaminhar contexto de Ingress à API n8n (29/11/2026)
- A ponte encaminha `X-Hass-Source: core.ingress` somente quando a chamada original foi validada pelo Home Assistant Ingress.
- O n8n mantém o allowlist de IP do Media Bridge; não depende da credencial X-Bridge-Key, que foi comprovada inválida para a instância n8n.


## 0.1.11 — diagnóstico da resposta da API n8n (29/11/2026)
- Preserva código e mensagem estruturados retornados pelo endpoint n8n quando há HTTP 4xx/5xx, para diagnóstico preciso sem registrar chaves ou tokens.
