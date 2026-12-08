# Proveniência — Central Editorial MCP 0.1.16

- Fonte privada: `mmcromero/instagram-automacoes`, branch `release-candidate`.
- Commit da fonte: `b9bbf1f1e2d61e948b93fb7d009f1b3a6f4371c9`.
- Árvore da fonte: `c41d62bcf1d5f5979ad38471993e2a506ad27787`.
- Versão e slug: `0.1.16`, `editorial_mcp_universal`.
- Catálogo público: `mmcromero/hassio-addons:main`, estado do pacote no commit `497d52eb312dbdb37cd204bf708b5638f8b8a799` (antes deste registro de proveniência).
- Escopo: `scheduledAt` opcional em RFC 3339 com offset explícito nos três fluxos de transferência; validação de formato/futuro; horário incluído na idempotência; recibos/consulta expõem agendamento, autorização, aprovação, publicação e motivo. O MCP transfere e consulta, mas não publica nem recebe permissão Meta de publicação.

## Arquivos exportados/atualizados

| Arquivo | Git blob SHA da fonte |
|---|---|
| `editorial-mcp/CHANGELOG.md` | `aa244344b74c7a96f17f6e6c56d02069e0412619` |
| `editorial-mcp/DRIVE-QUEUE-001.md` | `14b8f2cc99783b8cc50981e53109df64efac792b` |
| `editorial-mcp/README.md` | `6b2a53830f7b6e20cebc097e0a43c2fb6f5329b0` |
| `editorial-mcp/config.yaml` | `ff942c3f49df053739b8d4c548dde14c6519e870` |
| `editorial-mcp/server.py` | `524f66cc508ea543dfe85f7ded878eded79fd6fe` |
| `editorial-mcp/test_multi_server.py` | `68626215aa36fe34ae722cba0e16fe7aaa40f6e0` |
| `editorial-mcp/test_server.py` | `93a332bdef308431c06ca8552d1c9342b01593e4` |

## Integridade do pacote

- Os 132 arquivos de código/teste dos diretórios Central e MCP no catálogo correspondem exatamente aos arquivos da RC; os 32 arquivos adicionais do catálogo (proveniências anteriores e assets) foram preservados.
- Assets oficiais verificados: `icon.png` blob `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a`; `logo.png` blob `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- `name` usa o prefixo obrigatório `Fábrica de Ideias - `; `image:` não está declarado, portanto o Supervisor executou build local ARM64.
- `ingress: false`; a homologação específica de Ingress não se aplica.
- Nenhum novo MCP, túnel, porta, container ou credencial foi criado. O app/slug existente foi atualizado.

## Plano C — build e instalação no Home Assistant

- Plano A indisponível: Forja 01 falhou ao consultar manifesto GHCR com HTTP 403 / `proxy_forbidden`; depot local ausente.
- Plano B indisponível: Factory Runner add-on instalado em modo de planejamento somente leitura; execução/publicação desabilitadas.
- GitHub Actions e Codex não são executores permitidos nesta missão. O proprietário solicitou o Plano C em 07/12/2026.
- Supervisor ARM64: `Build 45c28620/aarch64-addon-editorial_mcp_universal:0.1.16 done` às 22:15:03 -03.
- Supervisor confirmou atualização às 22:15:06 e 22:15:11 -03.
- Estado final consultado: versão `0.1.16`, `started`, sem atualização pendente.
- Logs preservam o túnel Tailscale existente; `external_tls=verified` e `Funnel started and running in the background`. Nenhuma configuração do túnel foi alterada.

## Testes e limites

- O gate completo de testes do Dockerfile concluiu com sucesso; build ARM64 terminou sem erro.
- Os testes cobrem schema, encaminhamento de `scheduledAt`, validação, idempotência e transferência multi-conta/Drive.
- O estado do add-on foi confirmado como `started`. O handshake externo MCP `initialize/tools` não foi exercitado por um cliente MCP nesta sessão.
- Nenhuma publicação real, nenhum agendamento real e nenhuma alteração de credencial Meta foram executados.
