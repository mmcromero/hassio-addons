# Fábrica de Ideias - SSH MCP Forja — candidata 0.1.1-dev.2

**Desenvolvimento; não publicada nem instalada.** Componente ARM64 de transporte nativo privado da Forja 01 para o MCP Universal. Baseline operacional 0.1.1-rc.1. O build agora usa somente as imagens Go/Alpine, código upstream pinado e dependências do próprio SSH; não carrega executável ou imagem de túnel OpenAI. Não solicita credencial de túnel. O rollback é a versão rc.1 anterior, preservada no Git e na instalação até homologação.

- Modo universal: HTTP interno na bridge do HA, porta 8791, sem publicação de portas; token local em /config/universal-http-token, dedicado root-only. Chave SSH existente, conta não-root, known_hosts e verificação do host preservados. Sem gerar chave substituta automaticamente.
- Modo qualification: nenhum acesso SSH remoto ou listener persistente; em instalação nova, cria uma chave dedicada somente se ausente. A chave pública pode ser obtida localmente pelo operador, nunca a privada.
- Exatamente quatro ferramentas: ssh_connect, ssh_execute, ssh_disconnect e ssh_list_sessions. Allowlist do rc.1: hostname, id, uname -m, publisher-inspect, publisher-upgrade; sem shell/sudo genérico, terminal, arquivos, forwarding ou túneis. publisher-upgrade requer autorização específica de Marco.
- O modo administrativo temporário histórico da dev.1/test.7 não era autorizado no rc.1 operacional Universal e não é exposto pela candidata. Não remover helpers/receipts históricos da Forja; antes da ativação, verificar lease inativo. Administração ampla, se ainda necessária, requer decisão e homologação específica em rota independente; não habilitar por implicação.
- Alteração controlada: confirmar opções atuais (sem valores de credencial), build ARM64 + NATIVE_HTTP_SMOKE (nega anônimo/token incorreto, catálogo quatro); backup/receipt; confirmar modo universal, configuração migrada e destino preservado; homologar pela identidade Dot no Universal com hostname/id, disconnect, revogação/isolation e restart. Não revogar legado antes de H1/H3. Em falha, restaurar versão e opções anteriores, sem alterar chaves SSH.

Referências: [Issue #18](https://github.com/mmcromero/portal-governanca/issues/18) e [documentação rc.1 congelada](https://github.com/mmcromero/hassio-addons/blob/d67d2a14e21e17ea172414aeecbbdb1ad0bb6d90/ssh-mcp/README.md). A seção seguinte é **histórico do desenvolvimento legado**, não instruções para esta versão.

---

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
