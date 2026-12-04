# Portal de Governança — add-on Home Assistant

**Candidata:** 0.1.0-dev.112.

Add-on independente para Home Assistant OS, acessado exclusivamente pelo Ingress. Esta pasta é o pacote de distribuição gerado a partir do repositório-fonte mmcromero/portal-governanca; não é uma segunda fonte de código.

## Segurança

- Arquitetura aarch64, alvo Raspberry Pi 4.
- Ingress obrigatório, painel restrito a administradores e sem portas publicadas.
- O servidor aceita somente conexões do proxy Supervisor em 172.30.32.2 e exige X-Ingress-Path válido.
- Sem login Basic duplicado no Ingress.
- GitHub é opcional; token Fine-grained somente leitura permanece no servidor.
- Cadastro controlado de projetos usa credencial Fine-grained separada, opcional, para criar somente o marcador .portal-governanca.json.
- Kanban usa `github_projects_token` opcional e separado, com escopo `project` para GitHub Projects V2; a leitura do conteúdo das Issues continua usando o token read-only existente.
- Ações Kanban incluem mover e reordenar cards, gerenciar colunas com proteção contra remoção de colunas ocupadas e criar rascunhos no Project V2; edição de título/descrição de Issues continua no GitHub.
- A integração Supervisor usa exclusivamente hassio_api com hassio_role default e um bridge isolado que consulta slugs allowlisted por GET. Não usa manager/admin, homeassistant_api, Docker API, host network ou portas públicas.
- O token Supervisor permanece isolado no processo bridge; o processo Node principal não recebe SUPERVISOR_TOKEN, HASSIO_TOKEN ou SUPERVISOR_API.
- Integração n8n é somente leitura e não executa nem ativa workflows.
- Sincronização evento→card permanece opt-in e exige allowlist explícita de pares `projectId + repository`; padrão vazio/fail-closed. Eventos owner-authored podem incluir a Issue no quadro existente quando ausente e então mover o card; não criam quadros nem colunas.
- O health check local /healthz não retorna configuração nem credenciais.

## Histórico dos projetos

- Coleta GitHub incremental de commits, Issues, Pull Requests e releases.
- Evidências são persistidas no ledger append-only, com hash encadeado, deduplicação, fonte, link e confiança.
- Dias ativos são dias distintos com commits observados no fuso America/Sao_Paulo; não representam horas trabalhadas.
- O início não é inferido da data de criação do repositório.
- Encerramento depende de registro explícito do proprietário; o contador congela nessa data.
- A coleta e o build/testes são executados no ambiente de destino pelo Supervisor durante a instalação/atualização. A preparação do pacote não exige checkout Git limpo nem Codespaces; a proveniência identifica o HEAD de referência e os hashes do conteúdo efetivamente distribuído.

## Inventário manual de credenciais (Issue #19)

- A página Credenciais oferece cadastro geral de tokens, API keys, PATs, senhas técnicas e identificadores/seriais de uma linha.
- O valor é enviado pelo BFF do Portal ao OpenBao pela conexão mTLS administrativa já existente; o catálogo do Portal conserva somente metadados e referência/versão.
- O intake é manual e owner-only. Não depende de consumidores, MCP, agentes ou distribuição automática.
- O OpenBao cria identidade de intake write-only com ACL no caminho KV v2 exato e CAS=0; o valor não é retornado ao Portal, listado ou registrado em logs.
- O formulário só habilita gravação quando o namespace está preparado e o OpenBao responde inicializado e deslacrado.
- O monitor de memória/swap permanece ativo. Se detectar swap, o Portal mostra aviso de risco residual, mas não bloqueia o cadastro manual autorizado pelo proprietário. O DirectRiskGate continua aplicado às operações de grants/consumidores.
- Nesta primeira entrega, valores multilinha (por exemplo, chaves privadas PEM) não são aceitos. Não cadastrar root token ou material de recuperação do próprio OpenBao.

## Instalação e homologação

O build multi-stage ocorre no próprio Home Assistant aarch64: npm ci, build do Design System vendorizado, suíte Vitest e build TypeScript/Vite. A homologação funcional deve ocorrer pelo botão Abrir interface, com inspeção de assets, APIs, navegação, Ingress e logs do app/Supervisor. Publicação no catálogo não equivale a instalação nem homologação.

## Preparação sintética do canal de credenciais (Entrega 3)

`credential_qa_prepare` é opt-in, desativado por padrão, incompatível com os opt-ins de administração e MCP. Gera certificados descartáveis em diretório exclusivo e publica somente os certificados públicos/fingerprints no log. As opções `credential_qa_peer_cert` e `credential_qa_peer_sha` aceitam exclusivamente o certificado público do servidor OpenBao e seu SHA-256; nunca inserir segredos. O probe mTLS usa um nonce, não executa operações administrativas e não altera o Ingress. Desativar e reiniciar encerra a preparação. A validade é de dois dias; não é mecanismo de custódia definitiva.
