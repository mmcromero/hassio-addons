# Fábrica de Ideias - SSH MCP Forja

Candidata ARM64: **0.1.0-test.7**. Cliente MCP SSH dedicado à Forja 01.

## Fronteira de uso

- Este add-on é executado no Home Assistant/Raspberry Pi, mas seu destino SSH é exclusivamente a Forja 01.
- Não é o acesso SSH ao Raspberry Pi ou ao Home Assistant. Para administrar esses ambientes, use o Advanced SSH & Web Terminal.
- Não é um MCP para conectar ao Muse. O Muse recebe o Publicador OCI por seu endpoint Streamable HTTP independente.
- O SSH MCP Forja é a ferramenta operacional do ChatGPT para operações na Forja 01.

## Perfis de acesso

- **Restrito (padrão):** mantém os quatro comandos e as quatro ferramentas já homologados.
- **Administrativo temporário:** habilita comandos, sudo, terminal e operações de arquivo por 15, 30 ou 60 minutos.
- O acesso administrativo é concedido e validado no host Forja 01 por lease root-owned; a opção local, isoladamente, não concede privilégios.
- O vencimento revoga sudo, encerra sessões e atualiza a própria opção do add-on para desligado.
- Reiniciar ou interromper o add-on não renova um lease existente. Para uma nova janela, desligue e ligue novamente a opção.
- Túneis e forwarding SSH permanecem desabilitados nos dois perfis.

**Atenção:** o perfil administrativo concede controle root enquanto estiver ativo. Uma operação root pode criar alterações persistentes; a expiração revoga novas sessões e encerra as sessões do MCP, mas não desfaz alterações realizadas durante a janela.

## Implementação e limites

- SSH MCP MIT: https://github.com/n0madic/ssh-mcp/tree/abd195efc633d6b61891be00b28c1e07c2e60098
- Secure MCP Tunnel: https://github.com/openai/tunnel-client/releases/tag/v0.0.22
- Transporte: STDIO privado entre o cliente de túnel e o servidor original; nenhuma porta publicada ou host networking.
- Host allowlist e verificação de chave de host permanecem obrigatórios.
- O perfil administrativo não habilita ferramentas de túnel nem forwarding.
- A opção de expiração usa somente o endpoint /addons/self/options do Supervisor; não habilita hassio_api nem o papel manager/admin.

A candidata .7 prepara os dois perfis e o ciclo local do lease. **Ela ainda não libera acesso administrativo na Forja 01:** a ativação exige a instalação e qualificação do helper root-owned, do guard remoto, da regra sudoers temporária e do timer de expiração. Não instalar como funcional antes dessa homologação.

## Inicialização e credenciais

- O modo padrão não inicia túnel. A chave SSH Ed25519 dedicada é criada em /data/ssh-home/.ssh; somente a chave pública é exibida.
- A ativação exige conta SSH dedicada, chave pública autorizada, chave de host confirmada por fonte independente em known_hosts, Tunnel ID próprio e credencial de runtime restrita.
- Não reutilizar credenciais de outros MCPs. Não armazenar segredos em opções, Git, logs ou chat.
- A credencial de runtime deve ser fornecida em arquivo privado conforme DOCS.md; proprietário root e permissões 0600 ou mais restritas.
- A viabilidade e o custo de ativação do túnel precisam ser confirmados antes de ativá-lo.

**Identidade técnica preservada:** slug ssh_mcp e nome interno do servidor MCP ssh-mcp. O nome visível do add-on é **Fábrica de Ideias - SSH MCP Forja**.

## Metadados do túnel OpenAI

O nome visível do add-on e o nome do túnel hospedado na OpenAI são metadados distintos. Renomear este add-on não altera o objeto de túnel nem o nome que o tunnel-client recebe do control plane. O túnel existente deve ser renomeado separadamente para **SSH MCP Forja**, mantendo o mesmo ID e sem criar outro túnel. Essa operação exige permissão **Tunnels Read + Manage** na OpenAI Platform; a credencial de runtime do add-on é destinada a Read + Use e não deve ser substituída por uma chave administrativa.
