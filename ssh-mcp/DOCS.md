# SSH MCP Forja — configuração e operação

## Finalidade e fronteira

O add-on roda no Home Assistant/Raspberry Pi como cliente de túnel de saída, mas seu destino SSH é exclusivamente a **Forja 01**.

- **SSH MCP Forja:** acesso operacional do ChatGPT à Forja 01.
- **Advanced SSH & Web Terminal:** acesso administrativo ao Raspberry Pi/Home Assistant.
- **Muse:** não usa o SSH MCP Forja. A conexão do Muse ao Publicador OCI é feita pelo endpoint Streamable HTTP próprio do Publicador.
- Agentes ChatGPT devem consultar as ferramentas disponíveis e seguir a [GOV-STD-001 §5.2.1](https://github.com/mmcromero/fabricacao_e_orcamentos/blob/main/docs/operacao/GOV_STD_001.md). Não solicitar ao proprietário que execute comandos manualmente quando o MCP estiver disponível e autorizado.

O slug `ssh_mcp`, o nome interno `ssh-mcp`, o Tunnel ID e as credenciais atuais permanecem inalterados. Não reinstalar nem criar um segundo túnel para habilitar o perfil administrativo.

## Configuração

O modo inicial `qualification` não abre conexão externa. Para ativar o cliente, configure host (IPv4 privado/Tailscale), usuário SSH dedicado, porta, `known_hosts` validado independentemente, Tunnel ID e credencial de runtime em `/config/tunnel-api-key`. Mude `mode` para `active` somente após a homologação do perfil restrito.

### Perfil restrito

É o padrão e permanece disponível quando o seletor administrativo está desligado.

- Ferramentas: `ssh_connect`, `ssh_execute`, `ssh_disconnect`, `ssh_list_sessions`.
- Comandos exatos: `hostname`, `id`, `uname -m`, `publisher-inspect`, `publisher-upgrade`.
- Sem argumentos adicionais, encadeamento, shell arbitrário, upload/download, edição/leitura de arquivos, PTY, SFTP ou túneis.
- Destino fixado a um único IPv4 privado/Tailscale; host-key checking obrigatório.
- Sem port forwarding, agent forwarding ou X11 forwarding.

### Perfil administrativo temporário

Nas configurações do add-on:

- Ative **Acesso administrativo temporário**.
- Escolha 15, 30 ou 60 minutos.
- O perfil administrativo só é iniciado após o host Forja 01 confirmar um lease root-owned.
- O helper do host valida o lease em cada comando/sessão. A execução como root passa por um único helper root-owned; não há `NOPASSWD: ALL` permanente.
- O lease não é estendido por reinício do add-on. O estado local é reconciliado com o estado remoto; divergência, falha de rede ou estado inválido desativa o perfil.
- Ao desligar o seletor, o add-on solicita revogação imediata, encerra o cliente de túnel e volta ao perfil restrito.
- Ao expirar, um timer no host encerra sessões e comandos, o add-on volta ao perfil restrito e solicita ao Supervisor que desligue o seletor.
- Se o add-on parar abruptamente, o timer do host continua responsável pela expiração.
- O acesso administrativo não habilita túneis SSH, port forwarding, agent forwarding, X11 ou conexões a outros hosts.
- Alterar a duração durante um lease ativo não o estende; desligue e ative novamente para iniciar outro lease.

O helper root-owned no host deve ser instalado e qualificado antes de ativar o seletor. Se o helper estiver ausente ou indisponível, o add-on falha fechado e mantém o perfil restrito.

## Segurança e auditoria

- O estado do lease é root-owned, modo 0600, em diretório root-only sob `/run`.
- Durações aceitas: 15, 30 ou 60 minutos.
- Um timer systemd independente expira o lease e encerra processos associados.
- O sudoers da conta dedicada permite somente o helper administrativo; o helper valida a operação, o usuário de origem, o lease e o tempo restante.
- Os logs registram ações, resultado, identificador do lease e hash do comando; não registram segredos nem o conteúdo dos comandos.
- O perfil restrito não muda quando o perfil administrativo é ativado ou revogado.
- A comunicação do add-on com o Supervisor usa somente os endpoints de auto-operação `/addons/self/options`; não concede acesso amplo à API do Supervisor.

## Homologação

Antes de publicar uma versão candidata:

1. Build ARM64 do add-on.
2. Qualificação offline dos perfis restrito e administrativo e da lista exata de ferramentas.
3. Host allowlist e host-key checking em ambos os perfis.
4. Testes do helper: ativação, idempotência, TTL, status, revogação, encerramento de processos e falhas.
5. Testes negativos: sem lease, lease expirado, estado corrompido, helper ausente, host incorreto e tentativa de forwarding.
6. Homologação real na Forja 01, incluindo ativar, executar operação root controlada, desligar e comprovar revogação.
7. Confirmar que o perfil restrito continua funcional e que o Raspberry Pi/Home Assistant não recebeu permissões extras.

A publicação no catálogo não comprova build, instalação ou homologação. Não publicar nem instalar antes das evidências PASS.
