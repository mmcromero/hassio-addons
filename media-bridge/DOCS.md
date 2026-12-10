## 0.1.41 — Download original de Produtos (09/12/2026)

Na Galeria da biblioteca Produtos, abra uma foto e selecione **Baixar original**. A rota autenticada `GET /v2/asset?library=products&path=<caminho-codificado>&download=1` transmite os bytes do FileBrowser com MIME e nome originais, sem recompressão, cópia persistente ou novo login. O servidor verifica a classificação atual, o escopo anual e os metadados; as demais bibliotecas não ganham download de fotos. O parâmetro opcional `category` em `/v2/items?library=products&category=PORTA_BECK_SLICK` limita a resposta ao filtro solicitado. O download de vídeos e as prévias permanecem inalterados. A homologação do transporte binário pelo assistente exige captura integral e SHA-256 independente; resposta textual do proxy não comprova isso.

## 0.1.40 — Autoplay opcional na Galeria (04/12/2026)

- Checkbox Autoplay na barra superior do visualizador, desligado por padrão.
- Ao ativar, vídeos começam a reproduzir quando o usuário navega para eles usando os botões anterior/próxima ou as setas do teclado. Imagens continuam sem reprodução.
- A abertura inicial do visualizador não inicia vídeo automaticamente. O acionamento ocorre na mesma interação explícita que troca a mídia, permitindo ao navegador reconhecer o gesto do usuário.
- Se a política do navegador bloquear a reprodução, uma mensagem orienta iniciar pelo controle do vídeo. A preferência permanece somente enquanto a página está aberta; não é gravada no armazenamento local.
- Mantidos o prefetch limitado de metadados, streaming HTTP Range e a liberação dos players vizinhos.

## 0.1.39 — Visualizador amplo e carregamento otimizado (04/12/2026)

- Modal da Galeria ocupa praticamente toda a área útil da janela; a mídia usa o espaço restante com `object-fit: contain`, preservando proporção e controles.
- Ao abrir o visualizador, a geração de miniaturas de vídeo da grade é pausada; a extração em andamento é cancelada e a fila pendente é descartada. Ao fechar, a observação das miniaturas é retomada.
- O visualizador antecipa somente os metadados do vídeo imediatamente anterior e do próximo, no máximo dois elementos preparados. Ao navegar, reutiliza o elemento já carregado e preserva a mídia imediatamente anterior para retorno rápido.
- A antecipação usa `preload=metadata`, não baixa o vídeo inteiro nem cria cópia persistente. Mantém o endpoint `/v2/asset`, streaming HTTP Range e reprodução nativa.
- Nenhum original, classificação, categoria, banco, permissão ou API é alterado.

## 0.1.38 — Ajustes de UX na Galeria e no Tinder

- A visualização da Galeria ganhou modal maior, botão X, navegação anterior/próxima por botões e setas do teclado, respeitando os filtros ativos; vídeos são interrompidos ao trocar de mídia.
- O preview do Tinder ganha mais altura no desktop; a versão mobile mantém seu dimensionamento próprio.
- A Galeria separa visualmente os filtros da grade de mídias.
- Mantidos a mesma API, o mesmo catálogo, o acesso independente e as permissões existentes; nenhuma mídia ou classificação é alterada.

## 0.1.37 — Perfil integrado v1.0

A mesma UI e o mesmo catálogo SQLite estão em `/embedded/`, com handshake autenticado `/embedded/health` (service, contract, mode, ready). O prefixo é normalizado pelo servidor, com lista explícita GET/POST v2; qualquer rota v1 no modo integrado é negada. Limpeza/reset browser exigem referrer exato da página independente, além dos controles existentes. API key interna permanece como antes. Não é sandbox de origem: a autorização real continua no Supervisor Ingress e o usuário admin mantém acesso direto independente. Nunca encaminhar credenciais do Portal. Testar com sessão HA real antes de considerar a incorporação homologada.

## 0.1.36 — Tamanho lógico do streaming

O tamanho usado na reprodução anual é obtido da resposta HTTP autenticada do FileBrowser: sondagem Range bytes=0-0, total Content-Range; fallback Content-Length de 200 integral sem Content-Range. A transmissão seguinte precisa confirmar o mesmo tamanho e intervalo. Não confiar no tamanho indexado nem na montagem divergente. Nenhuma cópia persistente ou alteração de arquivo.

# 0.1.34 — Vídeos

A biblioteca Acervo original — Vídeos usa a listagem FileBrowser das quatro pastas anuais, e lê o vídeo pela mesma API de download FileBrowser autenticada; Range validado contra os metadados. Se a origem ignora Range, o prefixo é descartado por streaming sem escrever no disco. A montagem física divergente não é usada para vídeos anuais. A Galeria original inclui vídeos; /v1/media e limpeza permanecem somente fotos. Filtros de tipo no Tinder e Galeria. Miniaturas JPEG em memória do navegador, uma extração por vez, apenas itens visíveis; duração pelo player. Reprodução nativa depende de codec, sem transcodificação no servidor; download do original somente após clique. Tela cheia pelo navegador. Arquivos originais nunca são modificados; categoria de vídeo é evento SQLite separado. Vídeos incompatíveis podem ser classificados pelo nome ou reproduzidos externamente. 

# Operação vigente — 0.1.33

Bibliotecas: escolha uma pasta acessível em /media ou /share, sem copiar. O app monta somente leitura; não monta configurações, backups ou discos inteiros. O catálogo privado /data/libraries.sqlite3 registra bibliotecas, categorias com IDs estáveis e eventos de classificação. Os arquivos JSONL anteriores não são apagados; Produtos usa as decisões antigas como base, com correções em SQLite. A biblioteca Institucional inicia sem categorias personalizadas. Acervo original — Galeria e limpeza preserva a triagem e o procedimento de limpeza anterior. Não há exclusão física nas novas bibliotecas. O editor arquiva em vez de apagar categorias. Voltar usa o histórico da sessão; Revisar classificadas permite corrigir decisões de sessões anteriores. Para categorias diferentes em uma subpasta, cadastre essa pasta como biblioteca. Novas bibliotecas usam imagens e vídeos suportados pelo navegador; RAW e codecs incompatíveis podem não ter prévia. Prévia de arquivos mapeados usa o arquivo original, não gera cópia nem miniatura no servidor. A interface limita antecipação; o acervo anterior mantém miniaturas FileBrowser e buffer de três.

# Configuração e operação — versão 0.1.32

## Fluxo vigente

- Inventário: Fotos de 2023, Fotos de 2024, Fotos de 2025 e Fotos de 2026.
- Triagem manual: /data/reviews.jsonl. Segunda dimensão: /data/product_reviews.jsonl. Não limpar nenhum dos registros para iniciar a segunda etapa.
- Galeria > Limpeza de arquivos: Marcar as 20 fotos pendentes (confere a lista atual, exige exatamente 20, valida MIME real, grava o lote de forma atômica); Conferir arquivos para excluir; Excluir definitivamente (digitar EXCLUIR). A lista é formada pelo servidor a partir das decisões atuais, não de caminhos arbitrários enviados pelo navegador.
- A limpeza processa um arquivo por vez enquanto a tela fica aberta, com confirmação de identidade, última decisão, metadados, SHA-256, quarentena e purga. A purga compara o hash da quarentena com o hash verificado na movimentação. O acervo original no Windows está fora do escopo. Falha interrompe o lote; verificar /data/audit.jsonl e a quarentena antes de retomar. As pastas de operação da quarentena podem permanecer vazias. O plano fica em memória e expira ao reiniciar ou gerar novo plano; não há retomada automática. O histórico de decisões não é apagado.
- Tinder de Produtos: somente fotos cuja decisão original seja UM_DOIS_LAB_PRODUTOS e que não tenham categoria de produto. Pular foto não grava decisão. Categorias e filtros constam no README.
- Não executar reset, integração n8n ou IA nesta etapa.
- Rotas /v1/products e /v1/cleanup/{pending-plan,mark-pending,prepare,step}: POST autenticado pelo Ingress real com same-origin ou X-Bridge-Key. A limpeza não aceita proxy diagnóstico sem chave. Sem credenciais, modo seguro.
- /v1/media entrega somente revisões de caminhos atuais e categorias de produto associadas a fotos de produtos; histórico permanece em disco.

## Configuração técnica vigente e rotas restritas

## Escopo de trabalho

A cópia de trabalho está em `MIDIAS2/UMDOISLAB-ACERVO`; na fonte FileBrowser `default`, o escopo esperado é `/MIDIAS2/UMDOISLAB-ACERVO`. O HD original do Windows permanece fora do escopo.

## Identidade técnica FileBrowser

A identidade operacional única é `catalogo-bridge`, não administradora:
- admin=false; api=true; share=false; realtime=false.
- Escopo único: `/MIDIAS2/UMDOISLAB-ACERVO`.
- Permissões do escopo: view/download/modify/create/delete=true.

A automação executa as operações, inclusive a purga dos itens já classificados e decididos como descartáveis. Não depende de conta humana `catalogo-operador` nem de exclusão manual item a item. Casos ambíguos permanecem em REVISAR.

## Segredos

Criar token API para `catalogo-bridge` e armazená-lo somente no campo protegido `filebrowser_api_token`. Definir `bridge_api_key` como segredo aleatório com pelo menos 32 caracteres. Nunca inserir valores reais no Git, Issues ou documentação.

## Opções

- `filebrowser_url`: `http://db21ed7f-filebrowser-quantum:8072`.
- `filebrowser_api_token`: token API da conta técnica.
- `filebrowser_expected_username`: `catalogo-bridge`.
- `filebrowser_expected_scope`: `/MIDIAS2/UMDOISLAB-ACERVO`.
- `filebrowser_source`: `Default` (nome exato da fonte exibida pelo FileBrowser Quantum; diferencia maiúsculas/minúsculas).
- `bridge_api_key`: segredo exclusivo da ponte.
- `audit_log`: `/data/audit.jsonl`.
- `port`: `8090`.

## Modo seguro

Com token, escopo ou chave vazios, `GET /health` retorna `configured=false` e as rotas operacionais retornam HTTP 503. O serviço não consulta nem altera o FileBrowser.


## Acesso

A porta 8090/tcp não é publicada no host. O agente acessa a ponte pela rede interna do Home Assistant MCP. As rotas genéricas de arquivo exigem X-Bridge-Key; o Ingress autenticado aceita as rotas manuais e a limpeza seletiva nos limites acima.

## Rotas

- `GET /health`: saúde e estado de configuração.
- `GET /v1/items?path=...`: lista arquivos e pastas. Respostas muito grandes podem exceder o limite do proxy; usar `python_transform` para resumir a listagem.
- `GET /v1/metadata?path=...`: metadados.
- `GET /v1/preview?path=...&size=small|large`: preview JPEG/PNG, limite 5 MiB.
- `POST /v1/folders`: criar pasta; dry-run por padrão; aplicar com `apply=true` e `confirmation=CRIAR_PASTA`.
- `POST /v1/move`: mover arquivo; dry-run por padrão; aplicar com `apply=true` e `confirmation=MOVER`.
- `POST /v1/quarantine`: mover arquivo para `_QUARENTENA/<operation-id>/`; dry-run por padrão; aplicar com `apply=true` e `confirmation=QUARENTENA`.
- `POST /v1/purge-quarantine`: excluir definitivamente um único arquivo diretamente dentro de `_QUARENTENA/<operation-id>/`; dry-run por padrão; aplicar com `apply=true` e `confirmation=PURGAR_QUARENTENA`.

## Garantias e limites da purga

- A purga rejeita diretórios, caminhos fora da quarentena e arquivos que não estejam diretamente dentro de uma quarentena identificada por UUID.
- Antes do DELETE, registra `started`, verifica que o recurso é arquivo e calcula SHA-256; após o DELETE, confirma ausência via metadados e registra `success` ou `failed`.
- Não há endpoint de exclusão genérica, overwrite ou acesso direto ao filesystem do host.
- A rota permite que o orquestrador automatize a purga após a classificação e decisão de descarte. **Não existe ainda agendador/temporizador de retenção**: a política e o momento de disparo são responsabilidade da etapa de orquestração.
- Movimentações calculam SHA-256 antes/depois por streaming (1 MiB por bloco). O FileBrowser retorna MIME types para arquivos (ex.: image/jpeg, application/json) e `directory` para pastas; operações de arquivo rejeitam somente diretórios. Divergência gera falha auditada e mantém o item no destino para inspeção; não há rollback automático.
- Toda escrita registra intenção e resultado em JSONL com permissão 0600.
- O HD original do Windows nunca é acessado.


