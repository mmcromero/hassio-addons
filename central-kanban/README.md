# Central Kanban — pacote Home Assistant

Este diretório é a raiz do add-on central_kanban.

## Desenvolvimento

- Interface: Vite + TypeScript; UI do GitHub Projects portada do Portal.
- Backend: Node.js 22, GitHub Projects V2, MCP e poller.
- Testes: Vitest, com regressões portadas do Portal.
- Build: npm ci, npm test e npm run build.
- Runtime: Home Assistant Ingress na porta 8099; endpoint MCP mTLS opcional na porta interna 8444.

## Configuração

O add-on recebe opções pelo Supervisor:

- github_read_token: leitura do marcador de projeto, repositório e comentários de Issue.
- github_projects_token: token GitHub Projects V2 com permissões/scopes project e repo exigidos pelo cliente atual. Pode ser o mesmo valor de github_read_token quando o mesmo PAT atende às duas finalidades.
- targets_json: allowlist JSON de projectId e repository.
- event_sync_enabled: permanece false durante instalação paralela e até o corte controlado.
- kanban_mcp_enabled e kanban_mcp_grants_json: canal MCP comum, desativado por padrão.
- credential_admin_enabled, kanban_mcp_tls_enabled e kanban_g6_mcp_enabled: preservam o transporte OpenBao G6 existente; exigem os materiais mTLS privados no diretório de dados do add-on.

Nenhum segredo pertence ao repositório. Não habilite o poller novo enquanto o poller antigo do Portal estiver ativo para o mesmo alvo.

## Contrato de contexto do Portal

A UI independente e a UI incorporada são a mesma aplicação. O Portal pode enviar postMessage com:

- type: portal-tool-context
- contractVersion: 1.0
- toolId: central-kanban
- projectId e repository

O app valida event.source, event.origin, versão, ferramenta e correspondência exata com a allowlist. A mensagem apenas seleciona contexto; não concede autorização. Cada endpoint de backend valida novamente o projeto autorizado.
