# Fábrica de Ideias - SSH MCP Forja

Candidata ARM64: **0.1.0-test.7**. Cliente MCP SSH dedicado à Forja 01.

## Fronteira de uso

- O add-on roda no Home Assistant/Raspberry Pi, mas seu destino SSH é exclusivamente a **Forja 01**.
- Não é o acesso SSH ao Raspberry Pi ou ao Home Assistant. Para administrar esses ambientes, use o **Advanced SSH & Web Terminal**.
- Não é um MCP para conectar ao Muse. O Muse recebe o Publicador OCI por seu endpoint Streamable HTTP independente.
- O perfil padrão é restrito. O proprietário pode ativar temporariamente o perfil administrativo nas configurações do add-on.
- Antes de pedir ao proprietário um comando no terminal da Forja 01, agentes ChatGPT devem verificar a conexão disponível e seguir a [GOV-STD-001 §5.2.1](https://github.com/mmcromero/fabricacao_e_orcamentos/blob/main/docs/operacao/GOV_STD_001.md). Não solicitar execução manual por esquecimento do MCP.

## Perfis

- **Restrito (padrão):** quatro ferramentas MCP, allowlist exata de comandos e sem arquivos, terminal ou túneis.
- **Administrativo temporário:** shell e operações de arquivo durante um lease de 15, 30 ou 60 minutos. O host Forja 01 valida o lease e concede root somente pelo helper administrativo. Ao desligar o seletor ou expirar o lease, sessões são revogadas.
- Não existe `NOPASSWD: ALL` permanente. O sudoers permite somente o helper root-owned, que valida o lease em cada operação.
- Túneis, port forwarding, agent forwarding e acesso a outros hosts continuam bloqueados nos dois perfis.

## Transporte e identidade

- SSH MCP MIT: https://github.com/n0madic/ssh-mcp/tree/abd195efc633d6b61891be00b28c1e07c2e60098
- Secure MCP Tunnel: https://github.com/openai/tunnel-client/releases/tag/v0.0.22
- Transporte: STDIO privado entre o cliente de túnel e o servidor original; nenhuma porta publicada, nenhuma API Supervisor ampla ou acesso geral ao Docker/host.
- O add-on usa somente os endpoints Supervisor `/addons/self/options` para desligar o seletor após a expiração; não solicita `hassio_api` nem permissões de gestão do Supervisor.
- O slug `ssh_mcp`, o nome interno do servidor MCP `ssh-mcp`, o Tunnel ID e as credenciais existentes são preservados.

## Inicialização e credenciais

- O modo padrão não inicia túnel. A chave SSH Ed25519 dedicada é criada em `/data/ssh-home/.ssh`; somente a chave pública é exibida.
- A ativação exige conta SSH dedicada, chave pública autorizada, chave de host confirmada por fonte independente em `known_hosts`, Tunnel ID próprio e credencial de runtime restrita.
- Não reutilizar credenciais de outros MCPs. Não armazenar segredos em opções, Git, logs ou chat.
- A credencial de runtime permanece limitada a **Tunnels Read + Use**; não é substituída por uma chave Tunnels Manage.

A publicação no catálogo não comprova build, instalação ou homologação. A ativação administrativa exige helper root-owned instalado e qualificado na Forja 01, teste de acesso real, revogação e homologação ChatGPT web/Android.
