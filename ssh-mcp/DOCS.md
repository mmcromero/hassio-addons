# SSH MCP Forja — modo administrativo (desde 0.1.1-rc.4)

Abra **Abrir interface web** e escolha 15, 30, 60 minutos ou **Indefinido**. Também vale pela configuração do app (`admin_access`, `admin_access_duration`, `admin_access_indefinite`), sem precisar reiniciar.

- **Quem guarda a escolha:** a opção do próprio app no Supervisor. `/data/owner-window.json` guarda só desde quando, até quando e a autorização em uso na Forja.
- **Quem aplica:** a Forja, a cada comando, pelo `ssh-mcp-admin-lease`. Sem autorização válida ela recusa, mesmo com o app no perfil administrativo.
- **Reinícios:** do app, do Raspberry ou da Forja, o app pede uma autorização nova para a mesma janela. O início e o fim não mudam.
- **Forja ou Supervisor sem resposta:** a escolha fica como está e o app tenta de novo. A tela avisa.
- **Supervisor sem resposta logo depois de um reinício:** o app segue com a janela que já estava aberta, pelas opções com que o Supervisor o iniciou. Nunca abre, troca ou encerra uma janela assim.
- **Como testar o acesso:** `whoami; id` deve dar root. `id`, `hostname` e `uname -m` sozinhos são comandos fixos da Forja e respondem sempre como `ssh_mcp`, mesmo com o modo ligado.
- **Desligar:** o servidor volta ao perfil restrito, a autorização é revogada e os comandos em andamento são encerrados. Se a Forja não responder, o acesso já está cortado no app e a revogação é repetida.
- **Renovação sem prazo:** faltando menos de 30 minutos, o app pausa o servidor por um instante, troca a autorização e retoma. Se houver comando em andamento, espera.
- **Log:** `SSH MCP ADMIN_WINDOW=<situação> <prazo> <problema>`.

Testes: `python3 -m unittest test_universal_http test_independent_runtime test_admin_access test_owner_window`. Com processos, SSH e o auxiliar reais da Forja: `operator/test_reinicio.py` e `operator/test_painel.mjs` (ver `operator/bancada.py`).

Volta: ramo `reversao-ssh-forja-rc3`, versão 0.1.1-rc.7, com o código da rc.3. O modo volta desligado.

# SSH MCP Forja — configuração e operação

## 0.1.1-rc.1: modo Universal

Migração do complemento existente, slug inalterado. Preserve `/data/ssh-home/.ssh/id_ed25519` e `/config/known_hosts`, destino e conta restrita. Arquivo `/config/universal-http-token`: token aleatório 43 caracteres, root:root 0600, sem valores no Git/logs/chat. Configure `mode=universal`; não use `active` para o Universal. Não mapeie porta 8791 no host. O gateway autenticado é o único ponto externo. O schema de catálogo não expõe opção admin; a modalidade native rejeita admin. Valide catálogo quatro ferramentas, `hostname`, `id`, desconexão e negações. `publisher-upgrade` nunca é usado para teste. Legacy `active` e instruções históricas a seguir ficam apenas para rollback, não criar outro túnel.

# SSH MCP Forja — configuração e operação

## Finalidade e fronteira

O add-on roda no Home Assistant/Raspberry Pi como cliente de túnel de saída, mas seu destino SSH é exclusivamente a **Forja 01**.

- **SSH MCP Forja:** acesso operacional restrito do ChatGPT à Forja 01.
- **Advanced SSH & Web Terminal:** acesso administrativo ao Raspberry Pi/Home Assistant.
- **Muse:** não usa o SSH MCP Forja. A conexão do Muse ao Publicador OCI é feita pelo endpoint Streamable HTTP próprio do Publicador.
- **Agentes ChatGPT:** antes de solicitar ao proprietário um comando no terminal da Forja 01, consultar as ferramentas disponíveis e seguir a [GOV-STD-001 §5.2.1](https://github.com/mmcromero/fabricacao_e_orcamentos/blob/main/docs/operacao/GOV_STD_001.md). Se o SSH MCP Forja estiver disponível e autorizado, usá-lo dentro da allowlist; não transferir o comando por esquecimento.

O slug `ssh_mcp` e o nome interno de protocolo `ssh-mcp` permanecem inalterados. Apenas a identificação visível do add-on foi renomeada para **Fábrica de Ideias - SSH MCP Forja**.

## Configuração inicial

O modo inicial **qualification** não abre conexão externa e não requer nenhuma credencial de túnel. Consulte os logs do app para verificar QUALIFICATION PASS e a chave pública dedicada.

Para ativar:
1. Autorize somente a chave pública em uma conta dedicada, sem sudo administrativo, no host aprovado. A política do destino deve limitar o acesso e desabilitar forwarding; não use uma conta administrativa existente. Uma exceção NOPASSWD só pode delegar um helper root-owned, sem argumentos, a uma identidade de serviço não privilegiada; não conceda shell ou sudo geral.
2. Verifique a chave pública do host por uma fonte confiável independente. Deposite o known_hosts validado no diretório de configuração exclusivo do app (montado somente leitura em /config).
3. Configure um túnel dedicado no OpenAI Platform, associado à conta ChatGPT pessoal. Confirme condições de uso/custos e permissões. Use chave de runtime com escopo mínimo de túnel; não envie segredos no chat, Git ou logs. Deposite a credencial em /config/tunnel-api-key por mecanismo seguro local, proprietário root e permissões 0600 ou mais restritas. Não use a chave de um serviço existente.
4. Preencha host (IPv4 privado/Tailscale), ssh_user (conta dedicada), ssh_port e tunnel_id. Mude mode para active somente após as condições anteriores e revisão de segurança.
5. Descubra o túnel no ChatGPT e configure o conector privado correspondente. Homologue initialize, tools/list, `hostname`, `id`, `uname -m` e a rejeição de comando/host não autorizado. Confirme reconexão após reinício do app e acesso no Android.
6. Para conter o serviço: parar somente este app e retornar mode para qualification; não remover volume/chave nem alterar outros apps. Revogar somente o grant dedicado se necessário.

Configuração não contém senhas, tokens ou chaves privadas. A comunicação é de saída, sem portas do host, sem host_network, sem montagens de configuração de outros apps e sem permissões Supervisor.

## Perfil de comandos restritos

O perfil ativo restringe o destino a um único IPv4 privado/Tailscale e aceita somente os comandos exatos:
- `hostname`
- `id`
- `uname -m`
- `publisher-inspect`
- `publisher-upgrade`

Não há shell arbitrário, argumentos, encadeamento de comandos, PTY, SFTP, forwarding ou sudo administrativo.

**Limite de chamadas observado em 07/12/2026:** o conector recusou novas chamadas ao host após atingir **10 requests/min**. Ao receber rate limit, interromper novas tentativas até a janela renovar; não classificar como falha SSH e não pedir ao proprietário que execute o comando como atalho. O limite pode mudar e deve ser tratado conforme a resposta real da ferramenta.

### Diagnóstico do Publicador OCI

`publisher-inspect` é uma operação fixa, sem argumentos e somente leitura. No host, o forced-command chama `/usr/local/libexec/ssh-mcp-publisher-inspect`; uma regra sudoers única permite executá-lo como `fr-oci-publisher`, nunca como root. O helper consulta somente metadados e arquivos-fonte Python em `/opt/forja-oci-publisher`; não lê arquivos de credenciais, não altera o serviço e não oferece acesso interativo.

### Atualização controlada do Publicador OCI

A allowlist inclui a string exata `publisher-upgrade`, sem argumentos. A operação:
- chama somente o helper root-owned `/usr/local/libexec/ssh-mcp-publisher-upgrade`;
- valida o SHA fixado em `/etc/ssh-mcp-publisher-upgrade.sha`;
- executa o qualificador existente com origem autenticada pelo SSH MCP;
- roda os testes definidos pelo qualificador, cria backups root-only, atualiza somente os arquivos do plano aprovado e reinicia somente `forja-oci-publisher.service`;
- faz rollback dos arquivos e tenta restaurar o serviço se a qualificação falhar.

**Instalação do helper confirmada em 06/12/2026:** o proprietário executou o qualificador no SHA `a372bbbbb49e2341021cdf173f1f59facce41d2b`. Recibos observados: `SSH_MCP_PUBLISHER_UPGRADE_TESTS=PASS`, `SSH_MCP_PUBLISHER_UPGRADE_INSTALL=PASS` e `FR_CONTROL_PLANE_UPDATE=PASS`. O backup do guard anterior foi preservado e `publisher-inspect` permaneceu funcional.

`publisher-upgrade` é uma operação administrativa com efeito no Publicador OCI. Não é uma leitura e não deve ser chamada como teste exploratório: ela executa a atualização qualificada e reinicia o serviço do Publicador. Não altera nem atualiza o add-on SSH MCP Forja.

## Separação da missão Muse

A paridade do Muse com o Publicador OCI é independente deste cliente SSH. O Publicador expõe seu próprio endpoint Streamable HTTP na Forja 01; o Muse deve conectar-se a esse endpoint com identidade e autenticação próprias. O SSH MCP Forja permanece uma ferramenta operacional do ChatGPT, não um servidor MCP que será cadastrado no Muse.

## Referências

- SSH MCP upstream (MIT): https://github.com/n0madic/ssh-mcp/tree/abd195efc633d6b61891be00b28c1e07c2e60098
- Secure MCP Tunnel: https://github.com/openai/tunnel-client/releases/tag/v0.0.22
- Missão de paridade Muse: https://github.com/mmcromero/central-skills/issues/4


## Nome do túnel hospedado na OpenAI

O nome e a descrição do túnel são mantidos no objeto de túnel da OpenAI Platform, separados do nome visível do add-on.

**Estado confirmado em 06/12/2026:**
- O objeto de túnel existente foi renomeado para **SSH MCP Forja**.
- O mesmo Tunnel ID foi preservado; não foi criado túnel duplicado.
- A captura da OpenAI Platform confirmou o novo nome.
- A descrição exibida ainda estava genérica: `conexão ChatGPT ↔ SSH MCP.`. Isso é uma diferença de metadado, não uma falha de conexão.
- Os logs do tunnel-client disponíveis eram anteriores à captura da renomeação e ainda mostravam o nome antigo. Não foi feito restart apenas para atualizar esse rótulo.

A credencial de runtime permanece restrita a **Tunnels Read + Use**. Ela não deve ser substituída por uma chave administrativa Tunnels Manage nem ampliada para editar metadados.

**Rótulo legado em algumas sessões:** o catálogo de ferramentas do ChatGPT pode ainda exibir o namespace `SSH_MCP___Raspberry_Pi`, embora o nome oficial do recurso seja **SSH MCP Forja**. Não inferir o destino apenas pelo namespace antigo: conferir o host e o usuário configurados, além da fronteira definida neste manual.
