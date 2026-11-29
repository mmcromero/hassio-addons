# Configuração e operação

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

A porta 8090/tcp não é publicada no host. O agente acessa a ponte pela rede interna do Home Assistant MCP. Todas as rotas operacionais exigem `X-Bridge-Key`.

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

## Estado da versão 0.1.1

A candidata contém a rota de purga restrita. A suíte e o `py_compile` são executados no Dockerfile durante o build do Supervisor no Raspberry Pi. Até a conclusão desse build, não declarar os testes como PASS. A purga ainda não deve ser usada no acervo real antes da homologação da versão instalada.


## Compatibilidade de metadados FileBrowser
O campo `type` retornado por `/api/resources` contém MIME type para arquivos (por exemplo `image/jpeg`, `application/json`) e `directory` para pastas. A ponte deve rejeitar somente `directory` nas rotas que exigem arquivos individuais; não comparar com o literal `file`.


## Galeria visual — candidata 0.1.5\n\n- Interface servida pelo próprio add-on via Home Assistant Ingress na porta 8090; ingress_entry omitido para entrada na raiz.\n- Peer de Ingress validado como 172.30.32.2; X-Ingress-Path validado e usado para aceitar caminho com ou sem prefixo dinâmico.\n- A interface lista pastas diretamente pela ponte e busca miniaturas sob demanda. Não usa n8n para visualizar ou revisar fotos.\n- Decisões humanas são registradas em /data/reviews.jsonl, sem alteração de arquivos. 1-2_LAB exige grupo principal MINIATURAS_3D, BRINCOS ou INSTITUCIONAL; NAO_INTERESSA não dispara exclusão.\n- A API de revisão valida que o caminho é uma imagem e aceita apenas os três estados aprovados. A galeria não expõe operações de arquivo; rotas mutáveis continuam exigindo X-Bridge-Key.\n- O Dockerfile copia web/index.html e executa py_compile e a suíte unitária no build ARM64 do Supervisor.\n\n## Busca indexada — candidata 0.1.3
- `GET /v1/search?path=...&query=type:image&limit=...`: consulta somente leitura ao índice FileBrowser Quantum.
- `path` é relativo à raiz autorizada; vazio significa a raiz da cópia.
- `query` aceita filtros de busca do FileBrowser, por exemplo `type:image`, `type:video` ou `type:file`.
- `limit` aceita 1–1000; filtros opcionais `newerThan` e `olderThan` recebem Unix timestamp em segundos.
- O resultado é uma lista de metadados (path, size, created, modified, type, source, hasPreview), sem download do conteúdo.
- A rota existe somente no branch `desenvolvimento` nesta candidata. Não está disponível na versão instalada 0.1.2 até build/publicação/instalação autorizados.


## Correções após build 0.1.4
A primeira tentativa de build da galeria falhou: 5 testes falharam e 1 apresentou erro. Foram corrigidos a validação da busca na camada de serviço, o separador de linha do JSONL e a resposta de modo seguro. A nova versão é 0.1.5; não considerar homologada até o build ARM64 concluir.


## Correção de listagem — candidata 0.1.7
O FileBrowser Quantum 2.1.0 retorna a listagem de /api/resources/items como objeto com a propriedade files, contendo nomes de arquivos (strings), não objetos com name/type. A galeria normaliza esses nomes e filtra imagens pela extensão antes de solicitar miniaturas. O endpoint de preview continua fornecendo MIME e bytes reais pela ponte. A validação da galeria deve confirmar contagem de imagens e miniaturas visíveis numa pasta conhecida.


## Integração n8n da galeria — versão 0.1.8

- GET interno `/v1/suggestions` consulta o workflow autenticado `UmDoisLab — API da Galeria e Manifesto` e apresenta os resultados da Data Table `UmDoisLab_Acervo_Manifesto`.
- As sugestões são agrupadas por caminho de arquivo e as decisões já confirmadas são exibidas como estado humano, sem sobrescrever os campos originais da IA.
- POST interno `/v1/decision` encaminha a decisão humana e os IDs pendentes ao n8n. O n8n atualiza cada registro pelo ID interno, nunca usa o caminho como chave de atualização.
- A Fase 1 não exige top_group. As sugestões de grupo da IA aparecem apenas como informação não confirmada.
- A chave de autenticação fica na ponte/add-on; o navegador nunca recebe a chave do n8n.
- Conteúdo que pareça conter dados de documentos pessoais é mascarado na resposta da API antes de chegar ao navegador.
- O workflow de triagem automática permanece desativado; esta integração não dispara chamadas de IA nem reclassificação em massa.


## Correção de rede interna — 0.1.9
A ponte usa o endereço do container n8n na porta interna 80 (`a0d7b954-n8n:80`), não a porta 5678 publicada no host. Isso mantém a comunicação na rede interna entre add-ons e permite aplicar a lista de IPs autorizados do webhook sem passar pelo NAT do host. A lista do webhook permite somente o IP interno atual do Media Bridge (`172.30.33.27`).


## 0.1.10 — confiança no Ingress
A ponte encaminha `X-Hass-Source: core.ingress` à API n8n somente quando a solicitação original foi validada pelo Ingress do Home Assistant. O n8n continua restrito ao IP interno do Media Bridge (`172.30.33.27`). A chamada não reutiliza a credencial `X-Bridge-Key` inválida nem expõe segredo ao navegador.
