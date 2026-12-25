# Operação e configuração

## Opções do add-on

As opções são mantidas pelo Supervisor em `/data/options.json`; não devem ser versionadas no Git.

| Opção | Uso |
|---|---|
| `source_url` | URL HTTPS privada do Tailscale Serve do Factory Runner Agent, no domínio `.ts.net`, sem caminho ou query |
| `source_ip` | IPv4 Tailscale privado da origem (100.64.0.0/10), obrigatório; não usa DNS público |
| `source_token` | Token exclusivo servidor-a-servidor, com pelo menos 32 caracteres |
| `admin_user_ids` | IDs de usuários administradores do Home Assistant, separados por vírgula |

A Central não gera nem cria credenciais. O valor real de `source_token` só será configurado em uma etapa operacional autorizada, fora do Git.

## Identidade e Ingress

- Add-on com `ingress: true` e `panel_admin: true`.
- O backend aceita somente conexões cujo endereço remoto seja o proxy Ingress documentado do Supervisor (`172.30.32.2`).
- Exige o cabeçalho de identidade `X-Remote-User-Id`.
- `panel_admin` controla a exibição do painel; a aplicação também exige correspondência explícita com `admin_user_ids` antes de permitir catálogo e downloads.
- `GET /api/whoami` expõe somente o ID do usuário autenticado pelo Ingress e o estado da lista de administradores, para facilitar a configuração inicial. Não expõe dados de artefatos.
- Lista vazia de administradores bloqueia catálogo e downloads (fail closed).

## Comunicação com o Agent

- A Central envia `Authorization: Bearer <token>` somente no backend.
- O cabeçalho `Tailscale-App-Capabilities` é fornecido pelo Tailscale Serve; a Central não o fabrica nem o encaminha a partir do navegador.
- O TCP usa apenas o IPv4 Tailscale explícito; o hostname HTTPS original é mantido em Host/SNI e validado pelo certificado TLS. Sem fallback público.
- Redirecionamentos HTTP são recusados.
- O destino precisa ser HTTPS em domínio `.ts.net`; proxies HTTP(S) herdados do ambiente são desabilitados.
- O proxy valida status, `Content-Length`, `Content-Type`, `ETag`, `Accept-Ranges` e `Content-Range`.
- Downloads são transmitidos em blocos limitados; a Central não mantém cópia permanente.
- Somente uma transferência simultânea é aceita nesta primeira versão.
- Timeout inicial de conexão upstream: 30 segundos. Deve ser reavaliado com medições na homologação real.

## Rotas locais

- `GET /` — interface.
- `GET /api/whoami` — identidade recebida do Ingress e estado da allowlist.
- `GET /api/health` — verificação da origem.
- `GET /api/artifacts` — catálogo e filtros.
- `GET /api/artifacts/{job_id}/{artifact_id}` — metadados.
- `GET /api/artifacts/{job_id}/{artifact_id}/download` — download binário.
- `HEAD /api/artifacts/{job_id}/{artifact_id}/download` — cabeçalhos do download.

Não existem rotas de upload, exclusão, execução de jobs, shell ou administração do Agent.

## Limites de infraestrutura

O add-on não declara:
- `host_network`;
- `privileged`;
- Docker API;
- Supervisor API;
- Home Assistant API;
- Auth API;
- host mounts;
- portas publicadas no host.

A instalação, publicação, configuração real de Tailscale, criação de token e homologação no HA permanecem fora da implementação de código e exigem autorização operacional separada.

