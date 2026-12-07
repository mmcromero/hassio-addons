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

## Leitura do quadro com credenciais no cofre (desativada por padrão)

`vault_read_enabled` é um modo isolado de consulta da interface, não ativa MCP, G6, poller, configuração de credenciais ou movimentação. Requer um único alvo em `targets_json` e os dois campos PAT do Supervisor vazios. Não reutiliza a identidade do piloto G6. A rota de detalhes de card permanece indisponível nesse modo.

A provisão autorizada é separada da instalação. No diretório privado `/data/central-kanban/vault-read`, provisionar a identidade de consumidor própria (`client.pem`, `client-key.pem`), a CA confiável (`ca.pem`), a origem HTTPS do serviço existente (`origin`) e `binding.json` contendo `projectId`, `repository`, `boardId`, `audience` e dois objetos `repositoryRead` e `projects`, cada um com `profile` (ID opaco distinto) e `scope` (lista exata autorizada). Arquivos privados do usuário de runtime, sem symlinks; nenhum PAT no manifesto ou disco do consumidor. Cada consulta pede os dois perfis em memória, não faz fallback para PAT manual e não segue redirecionamentos. O campo `vault_read_configured` do health indica configuração carregada, não prova que o cofre liberou os perfis nem que o quadro abriu.

**Pré-condição de homologação:** um registro no inventário do proprietário que já esteja `stored` não é, por si só, um perfil de entrega autorizado para este consumidor. Antes de ativar o modo, é necessário ligar os dois registros existentes aos perfis de consumo aprovados no OpenBao, com autorização separada e sem trocar a identidade que mantém o inventário, regravar os segredos ou reutilizar o contrato de teste. Até concluir esse vínculo, a prova é apenas local, com credenciais sintéticas.

### Credenciais compartilhadas (leitura)

O modo de leitura também reconhece `binding.json` com `source: "shared-v1"`,
`app` (identidade autorizada na Central), `projectId`, `repository`, `boardId`,
`repositoryRead` e `projects` (nomes de cadastro, não valores) e
`serverFingerprint` (SHA-256 do certificado do endpoint privado).
A origem HTTPS e os arquivos mTLS continuam locais ao aplicativo, no diretório
privado de leitura do cofre. O formato antigo permanece disponível quando
configurado explicitamente; uma falha do contrato novo não recorre ao antigo.

Use o mesmo nome nos dois campos apenas se as permissões efetivas do token
também atenderem aos dois usos. Nesse caso uma consulta lê o valor uma vez;
a próxima consulta busca novamente no cofre. O cliente não altera credenciais,
grants, quadro, poller nem endpoint de MCP. O cliente TLS compartilhado foi
reutilizado da Central de Credenciais, commit
`3848e26418c3e9f0e675200da94fb7ab2fb2dae6`.

### Credenciais compartilhadas e MCP de operação

Para o fluxo definitivo, `shared_credentials_enabled` habilita o Kanban de
leitura e escrita com credenciais consultadas pelo nome no OpenBao. Não
combine esse modo com o vínculo legado de leitura ou tokens nas opções.
O diretório privado `/data/central-kanban/shared-credentials` contém
`binding.json` (`app`, `repositoryRead`, `projectsWrite`, `serverFingerprint`),
`origin`, `ca.pem`, `client.pem` e `client-key.pem`. Os campos de
credencial são nomes, jamais valores. Configure os alvos de operação em
`targets_json` usando os projetos já existentes. O poller legado permanece
separado; não é ativado por esse corte.

`shared_mcp_enabled` habilita, na porta privada 8444,
`/internal/kanban-mcp-shared`, para o gateway OAuth existente, sem outro
intermediário. O diretório `/data/central-kanban/mcp-shared` contém
`server.pem`, `server-key.pem`, `gateway-ca.pem` e `grant.json`.
O grant fixa o certificado do gateway, o repositório com seu node ID, o quadro,
as operações e o vencimento. O MCP chama o mesmo domínio de escrita já existente
e mantém as checagens de autorização, conflito e idempotência. O consentimento
OAuth é vinculado a esse grant; mudar o grant exige novo consentimento.
Não salve chaves, tokens ou grants operacionais no Git.
