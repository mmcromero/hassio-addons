# Fábrica de Ideias - SSH MCP Forja — candidata 0.1.1-dev.2

**Desenvolvimento; não publicada nem instalada.** Componente ARM64 de transporte nativo privado da Forja 01 para o MCP Universal. Baseline operacional 0.1.1-rc.1. O build agora usa somente as imagens Go/Alpine, código upstream pinado e dependências do próprio SSH; não carrega executável ou imagem de túnel OpenAI. Não solicita credencial de túnel. O rollback é a versão rc.1 anterior, preservada no Git e na instalação até homologação.

- Modo universal: HTTP interno na bridge do HA, porta 8791, sem publicação de portas; token local em /config/universal-http-token, dedicado root-only. Chave SSH existente, conta não-root, known_hosts e verificação do host preservados. Sem gerar chave substituta automaticamente.
- Modo qualification: nenhum acesso SSH remoto ou listener persistente; em instalação nova, cria uma chave dedicada somente se ausente. A chave pública pode ser obtida localmente pelo operador, nunca a privada.
- Exatamente quatro ferramentas: ssh_connect, ssh_execute, ssh_disconnect e ssh_list_sessions. Allowlist do rc.1: hostname, id, uname -m, publisher-inspect, publisher-upgrade; sem shell/sudo genérico, terminal, arquivos, forwarding ou túneis. publisher-upgrade requer autorização específica de Marco.
- O modo administrativo temporário histórico da dev.1/test.7 não era autorizado no rc.1 operacional Universal e não é exposto pela candidata. Não remover helpers/receipts históricos da Forja; antes da ativação, verificar lease inativo. Administração ampla, se ainda necessária, requer decisão e homologação específica em rota independente; não habilitar por implicação.
- Alteração controlada: confirmar opções atuais (sem valores de credencial), build ARM64 + NATIVE_HTTP_SMOKE (nega anônimo/token incorreto, catálogo quatro); backup/receipt; confirmar modo universal, configuração migrada e destino preservado; homologar pela identidade Dot no Universal com hostname/id, disconnect, revogação/isolation e restart. Não revogar legado antes de H1/H3. Em falha, restaurar versão e opções anteriores, sem alterar chaves SSH.

Referências: [Issue #18](https://github.com/mmcromero/portal-governanca/issues/18) e [documentação rc.1 congelada](https://github.com/mmcromero/hassio-addons/blob/d67d2a14e21e17ea172414aeecbbdb1ad0bb6d90/ssh-mcp/README.md). A seção seguinte é **histórico do desenvolvimento legado**, não instruções para esta versão.

---

# SSH MCP Forja — configuração e operação

## Finalidade e fronteira

O add-on roda no Home Assistant/Raspberry Pi como cliente de túnel de saída, mas seu destino SSH é exclusivamente a Forja 01.

- **SSH MCP Forja:** acesso operacional à Forja 01.
- **Advanced SSH & Web Terminal:** acesso administrativo ao Raspberry Pi/Home Assistant.
- **Muse:** não usa o SSH MCP Forja. A conexão do Muse ao Publicador OCI é feita pelo endpoint Streamable HTTP próprio do Publicador.

O slug ssh_mcp e o nome interno de protocolo ssh-mcp permanecem inalterados. A identificação visível é **Fábrica de Ideias - SSH MCP Forja**.

## Perfil restrito

O modo inicial qualification não abre conexão externa e não requer credencial de túnel. O perfil restrito ativo mantém exatamente as ferramentas e comandos homologados:

- hostname
- id
- uname -m
- publisher-inspect
- publisher-upgrade

Não há shell arbitrário, argumentos, encadeamento de comandos, PTY, SFTP, forwarding ou sudo administrativo.

## Perfil administrativo temporário

Nas configurações do add-on:

- admin_access: habilita ou desabilita o acesso administrativo; padrão false.
- admin_access_duration: duração do lease: 15, 30 ou 60 minutos; padrão 30.

Ao ativar, o cliente solicita um lease ao host Forja 01. O host cria estado root-owned, concede sudo apenas enquanto o lease estiver ativo e mantém um timer independente do add-on. O perfil administrativo habilita ssh_execute com sudo, terminal PTY, leitura/edição/upload/download de arquivos. Forwarding e ferramentas de túnel continuam bloqueados.

Ao desativar, o host revoga o lease, remove a regra sudoers temporária e encerra sessões SSH do usuário dedicado. Ao expirar, o timer do host faz a mesma revogação. O add-on consulta o estado do host, troca para o perfil restrito e atualiza sua própria opção para false.

O add-on usa somente POST /addons/self/options do Supervisor para atualizar sua própria configuração. Não habilita hassio_api, hassio_role manager ou admin, nem acessa opções de outros add-ons.

Reiniciar ou interromper o add-on não renova o lease. Um recibo local root-owned é comparado ao lease do host. Sem recibo, com divergência, perda de estado, erro de rede ou lease expirado, o comportamento é fail-closed: o acesso administrativo é revogado e a opção retorna a desligado. Para iniciar uma nova janela após revogação/expiração, desligue e ligue novamente o seletor.

**Limite inerente do perfil root:** enquanto o acesso administrativo está ativo, comandos root podem criar alterações persistentes. O encerramento da janela revoga novas sessões e encerra sessões do MCP, mas não reverte alterações feitas durante a janela.

## Configuração inicial

Para ativar o perfil restrito:
1. Autorize somente a chave pública em uma conta dedicada no host aprovado.
2. Verifique a chave pública do host por fonte confiável independente e deposite o known_hosts validado em /config/known_hosts.
3. Configure um túnel dedicado no OpenAI Platform, associado à conta ChatGPT pessoal. Use chave de runtime com escopo mínimo de túnel; não envie segredos no chat, Git ou logs.
4. Deposite a credencial em /config/tunnel-api-key por mecanismo seguro local, proprietário root e permissões 0600 ou mais restritas.
5. Preencha host (IPv4 privado/Tailscale), ssh_user, ssh_port e tunnel_id. Mude mode para active somente após as condições anteriores e revisão.
6. Homologue initialize, tools/list, hostname, id, uname -m e a rejeição de host/comando não autorizado.

## Estado de implantação da candidata 0.1.0-test.7

A candidata implementa o seletor, os perfis locais, o recibo de lease e o auto-desligamento pelo endpoint self-scoped do Supervisor. A ativação real permanece bloqueada até o helper root-owned, o guard remoto, a regra sudoers temporária e o timer serem instalados e homologados na Forja 01. Não marque a funcionalidade como entregue antes de evidência de host.

## Atualização controlada do Publicador OCI

publisher-inspect é somente leitura. publisher-upgrade é uma operação administrativa com efeito no Publicador OCI: executa o qualificador fixado, cria backups e reinicia somente forja-oci-publisher.service. Não é um teste exploratório e não atualiza este add-on.

## Referências

- SSH MCP upstream (MIT): https://github.com/n0madic/ssh-mcp/tree/abd195efc633d6b61891be00b28c1e07c2e60098
- Secure MCP Tunnel: https://github.com/openai/tunnel-client/releases/tag/v0.0.22
- Supervisor self options endpoint: https://contributors.home-assistant.io/apps/supervisor-api/apps/
