# Fábrica de Ideias - SSH MCP Forja

Candidata ARM64: **0.1.0-test.6**. Cliente MCP SSH dedicado à Forja 01.

## Fronteira de uso

- Este add-on é executado no Home Assistant/Raspberry Pi, mas seu destino SSH é exclusivamente a **Forja 01**.
- Não é o acesso SSH ao Raspberry Pi ou ao Home Assistant. Para administrar esses ambientes, use o **Advanced SSH & Web Terminal**.
- Não é um MCP para conectar ao Muse. O Muse recebe o Publicador OCI por seu endpoint Streamable HTTP independente.
- O SSH MCP Forja é a ferramenta operacional do ChatGPT para operações restritas na Forja 01.

## Implementação e limites

- SSH MCP MIT: https://github.com/n0madic/ssh-mcp/tree/abd195efc633d6b61891be00b28c1e07c2e60098
- Secure MCP Tunnel: https://github.com/openai/tunnel-client/releases/tag/v0.0.22
- Transporte: STDIO privado entre o cliente de túnel e o servidor original; nenhuma porta publicada, nenhuma API Supervisor ou acesso geral ao Docker/host.
- Exposição MCP: exatamente quatro ferramentas upstream: `ssh_connect`, `ssh_execute`, `ssh_disconnect` e `ssh_list_sessions`.
- Perfil ativo: um único IPv4 privado/Tailscale e allowlist exata `hostname|id|uname -m|publisher-inspect|publisher-upgrade`.
- Sem shell arbitrário, PTY, SFTP, forwarding ou sudo administrativo. Comandos administrativos são helpers fixos, sem argumentos, instalados e controlados no host de destino.
- `publisher-inspect` é somente leitura. `publisher-upgrade` executa a qualificação/atualização controlada do Publicador OCI e reinicia somente `forja-oci-publisher.service`; não atualiza este add-on nem abre shell genérico.
- O helper `publisher-upgrade` foi instalado e qualificado na Forja 01 em 06/12/2026, com `SSH_MCP_PUBLISHER_UPGRADE_INSTALL=PASS` e `FR_CONTROL_PLANE_UPDATE=PASS`, para o SHA fixado `a372bbbbb49e2341021cdf173f1f59facce41d2b`.

## Inicialização e credenciais

- O modo padrão não inicia túnel. A chave SSH Ed25519 dedicada é criada em `/data/ssh-home/.ssh`; somente a chave pública é exibida.
- A ativação exige conta SSH dedicada sem privilégios administrativos no destino, chave pública autorizada, chave de host confirmada por fonte independente em `known_hosts`, Tunnel ID próprio e credencial de runtime restrita.
- Não reutilizar credenciais de outros MCPs. Não armazenar segredos em opções, Git, logs ou chat.
- A credencial de runtime deve ser fornecida em arquivo privado conforme `DOCS.md`; proprietário root e permissões 0600 ou mais restritas.
- A viabilidade e o custo de ativação do túnel precisam ser confirmados antes de ativá-lo.

A publicação no catálogo não comprova build, instalação ou homologação. A ativação remota exige teste de acesso real, rejeição de operações fora do grant e homologação ChatGPT web/Android.

**Identidade técnica preservada:** slug `ssh_mcp` e nome interno do servidor MCP `ssh-mcp`. A alteração para **SSH MCP Forja** é o nome visível do add-on e da documentação.

## Metadados do túnel OpenAI

O nome visível do add-on e o nome do túnel hospedado na OpenAI são metadados distintos. Renomear este add-on não altera o objeto de túnel nem o nome que o tunnel-client recebe do control plane. O túnel existente deve ser renomeado separadamente para **SSH MCP Forja**, mantendo o mesmo ID e sem criar outro túnel. Essa operação exige permissão **Tunnels Read + Manage** na OpenAI Platform; a credencial de runtime do add-on é destinada a Read + Use e não deve ser substituída por uma chave administrativa.
