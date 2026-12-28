# Fábrica de Ideias - SSH MCP Forja

Versão **0.1.1-rc.6**: modo administrativo com opção "Indefinido", que sobrevive a reinícios, e tela do proprietário. Ver `DOCS.md`.

## Candidata operacional 0.1.1-rc.1 — transporte MCP Universal

Modo `universal`: HTTP MCP nativo na rede bridge privada do HA, porta interna 8791, sem mapeamento público. Autenticação MCP_SSH_HTTP_TOKEN por arquivo root-only `/config/universal-http-token`; fornecido localmente pelo operador de implantação. Chave SSH e known_hosts existentes são preservados. Mantém quatro ferramentas e allowlist anteriores, sem modo administrativo. O modo `active` e o túnel legado são mantidos apenas para rollback; nenhuma credencial OpenAI é lida no modo universal. O build ainda inclui o binário legado até retirada após paridade. Ver [Issue #18](https://github.com/mmcromero/portal-governanca/issues/18). A seção abaixo documenta a versão histórica test.6, não a configuração atual do Universal.

# Fábrica de Ideias - SSH MCP Forja

Candidata ARM64: **0.1.0-test.6**. Cliente MCP SSH dedicado à Forja 01.

## Fronteira de uso

- Este add-on é executado no Home Assistant/Raspberry Pi, mas seu destino SSH é exclusivamente a **Forja 01**.
- Não é o acesso SSH ao Raspberry Pi ou ao Home Assistant. Para administrar esses ambientes, use o **Advanced SSH & Web Terminal**.
- Não é um MCP para conectar ao Muse. O Muse recebe o Publicador OCI por seu endpoint Streamable HTTP independente.
- O SSH MCP Forja é a ferramenta operacional do ChatGPT para operações restritas na Forja 01.
- Antes de pedir ao proprietário um comando no terminal da Forja, agentes ChatGPT devem verificar a conexão disponível e seguir a [GOV-STD-001 §5.2.1](https://github.com/mmcromero/fabricacao_e_orcamentos/blob/main/docs/operacao/GOV_STD_001.md). Não solicitar execução manual por esquecimento do MCP.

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

O nome visível do add-on e o nome do túnel hospedado na OpenAI são metadados distintos.

**Estado confirmado em 06/12/2026:** o objeto de túnel existente já aparece como **SSH MCP Forja** na OpenAI Platform. O mesmo Tunnel ID foi preservado e nenhum túnel duplicado foi criado. A descrição ainda estava genérica (`conexão ChatGPT ↔ SSH MCP.`); isso não altera o destino nem o funcionamento do acesso.

A credencial de runtime continua limitada a **Tunnels Read + Use**. Não a substituir por uma chave Tunnels Manage. Algumas sessões ChatGPT podem ainda mostrar o namespace legado `SSH_MCP___Raspberry_Pi`; conferir host e usuário configurados, sem inferir o destino pelo rótulo antigo.
