# Configuração e operação

## Pré-condições

A transferência foi confirmada como concluída pelo proprietário. A pasta final é `MIDIAS2/UMDOISLAB-ACERVO`; o escopo lógico na fonte Default é `/MIDIAS2/UMDOISLAB-ACERVO`.

## Conta técnica FileBrowser

Criar uma identidade técnica separada `catalogo-bridge` no FileBrowser Quantum, não administradora, com um único escopo na fonte `Default` apontando para a pasta final:

```
/MIDIAS2/UMDOISLAB-ACERVO
```

Permissões globais:
- admin: false
- api: true
- share: false
- realtime: false

Permissões do único escopo:
- view: true
- download: true
- modify: true
- create: true
- delete: true

O campo `scope` da API é o caminho indexado dentro da fonte, não o caminho físico absoluto do host.

Não criar uma conta humana operacional `catalogo-operador` como dependência do fluxo. A identidade técnica `catalogo-bridge` executa todas as operações, inclusive exclusões automatizadas já decididas segundo a política do catálogo.

## Token e chave

1. Na conta técnica `catalogo-bridge`, abrir Settings → API Management.
2. Criar token de API para essa conta, limitada à permissão global `api`.
3. Guardar o token apenas no campo protegido `filebrowser_api_token` do add-on.
4. Definir `bridge_api_key` como segredo aleatório com pelo menos 32 caracteres. Não inserir valores reais no Git, Issues ou documentação.

## Opções do add-on

- `filebrowser_url`: manter `http://db21ed7f-filebrowser-quantum:8072`. A ponte descobre o prefixo Ingress dinâmico a partir do redirect da raiz; não fixar token nem chamar Supervisor API.
- `filebrowser_api_token`: token API da conta técnica.
- `filebrowser_expected_username`: `catalogo-bridge`.
- `filebrowser_expected_scope`: `/MIDIAS2/UMDOISLAB-ACERVO`.
- `filebrowser_source`: `default`.
- `bridge_api_key`: segredo exclusivo da ponte.
- `audit_log`: `/data/audit.jsonl`.
- `port`: `8090`.

## Modo seguro antes da configuração

Com token, escopo ou chave vazios:
- `GET /health` retorna `configured=false`.
- Todas as rotas operacionais retornam HTTP 503.
- O serviço não consulta nem altera o FileBrowser.

## Acesso interno

A porta 8090/tcp não é publicada no host. O agente chama o add-on pelo proxy interno Home Assistant MCP, especificando a porta 8090. As rotas operacionais exigem o cabeçalho `X-Bridge-Key`.

## Rotas

- `GET /health`: saúde e estado de configuração.
- `GET /v1/items?path=...`: lista arquivos e pastas.
- `GET /v1/metadata?path=...`: metadados.
- `GET /v1/preview?path=...&size=small|large`: preview JPEG/PNG, limite 5 MiB.
- `POST /v1/folders`: criar pasta; dry-run por padrão; aplicar com `apply=true` e `confirmation=CRIAR_PASTA`.
- `POST /v1/move`: mover arquivo; dry-run por padrão; aplicar com `apply=true` e `confirmation=MOVER`.
- `POST /v1/quarantine`: mover arquivo para `_QUARENTENA/<operation-id>/`; dry-run por padrão; aplicar com `apply=true` e `confirmation=QUARENTENA`.
- **A IMPLEMENTAR:** operação de descarte/purga automatizada para itens já classificados e decididos como descartáveis, com retenção, verificação de hash, write-ahead audit e sem confirmação manual item a item.

Todas as rotas operacionais exigem `X-Bridge-Key`.

## Limites e garantias

- Esta versão move apenas arquivos individuais; não move diretórios.
- A versão instalada 0.1.0 não possui purga. O código-fonte em desenvolvimento já inclui a rota restrita `/v1/purge-quarantine`, mas ela ainda não foi executada em testes nem instalada/homologada. Não considerar a capacidade disponível no Home Assistant até a publicação e validação da versão 0.1.1.
- Antes e depois de cada movimentação, calcula SHA-256 por streaming (1 MiB por bloco). Se divergir, registra falha e mantém o item no destino para inspeção; não faz rollback automático.
- A exclusão automatizada deverá usar quarentena/retention e purga pela própria ponte; não transferir ao proprietário a execução manual de exclusões já decididas.
- Toda escrita registra intenção (`started`) antes de executar e resultado (`success`/`failed`) depois, em JSONL com permissão 0600.
- O container não monta `/media` nem qualquer pasta do host.
- O HD original do Windows nunca é acessado.


## Correção de requisito — autonomia da automação
A identidade técnica `catalogo-bridge` precisa ter `delete=true` no escopo. A organização do acervo é automatizada e não depende de conta humana para mover, renomear ou excluir itens já decididos. A conta admin do FileBrowser fica reservada à manutenção. A versão instalada 0.1.0 ainda não implementa purga. O código em desenvolvimento inclui a operação restrita, mas falta executar testes, publicar 0.1.1 e homologar no Home Assistant.