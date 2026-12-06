# Fábrica de Ideias - SSH MCP

Candidata ARM64: 0.1.0-test.5. Empacotamento do servidor upstream, com perfil de execução restrito.

- SSH MCP MIT: https://github.com/n0madic/ssh-mcp/tree/abd195efc633d6b61891be00b28c1e07c2e60098
- Secure MCP Tunnel: https://github.com/openai/tunnel-client/releases/tag/v0.0.22
- Transporte: STDIO privado entre o cliente de túnel e o servidor original; nenhuma porta publicada, nenhuma API Supervisor ou acesso geral ao Docker/host. Sem shell arbitrário, PTY, SFTP, forwarding ou sudo administrativo.
- A qualificação inicial executa o handshake real e lista exata de quatro ferramentas, testa uma leitura de sessões e a rejeição de host fora da lista. Nenhum servidor real é contatado nessa etapa.
- O modo padrão não inicia túnel. A chave SSH Ed25519 dedicada é criada em /data/ssh-home/.ssh; somente a chave pública é exibida.
- A ativação exige conta SSH dedicada sem privilégios administrativos no destino, chave pública autorizada, chave de host confirmada por fonte independente em known_hosts, Tunnel ID próprio e credencial de runtime restrita, sem reusar credenciais dos MCPs existentes. A conta de destino deve impor seus próprios limites; a detecção automática de características do host feita pelo upstream não é controlada pela lista de comandos do tool ssh_execute.
- O perfil ativo restringe o destino a um único IPv4 privado/Tailscale e aceita somente os comandos exatos `hostname`, `id`, `uname -m`, `publisher-inspect` e, na candidata 0.1.0-test.5, `publisher-upgrade`. `publisher-inspect` é somente leitura. `publisher-upgrade` é uma preparação de comando fixo, sem argumentos; ainda não está operacional porque o helper correspondente e a regra sudoers no host não foram instalados. Não instalar esta candidata no HA antes da homologação da extensão no host.
- Nenhum segredo em opções, Git, logs ou chat. A credencial de runtime deve ser fornecida de forma segura em arquivo privado conforme DOCS.md. A viabilidade e o custo de ativação do túnel precisam ser confirmados antes de ativá-lo.
- Publicação no catálogo não comprova build, instalação ou homologação. A ativação remota exige teste de acesso real e rejeição de operações fora do grant, e homologação ChatGPT web/Android.

Missão: https://github.com/mmcromero/central-skills/issues/4 (dependência temporária de MUSE-MCP-PARITY-001).
