# Configuração

O modo inicial **qualification** não abre conexão externa e não requer nenhuma credencial de túnel. Consulte os logs do app para verificar QUALIFICATION PASS e a chave pública dedicada.

Para ativar a candidata após revisar os testes:
1. Autorize somente a chave pública em uma conta dedicada, sem sudo administrativo, no host aprovado. A política do destino deve limitar o acesso e desabilitar forwarding; não use uma conta administrativa existente. Se necessário, uma única exceção NOPASSWD pode delegar um helper root-owned, sem argumentos, a uma identidade de serviço não privilegiada; não conceda shell ou sudo geral.
2. Verifique a chave pública do host por uma fonte confiável independente. Deposite o known_hosts validado no diretório de configuração exclusivo do app (montado somente leitura em /config).
3. Configure um túnel dedicado no OpenAI Platform, associado à conta ChatGPT pessoal. Confirme condições de uso/custos e permissões. Use chave de runtime com escopo mínimo de túnel; não envie segredos no chat, Git ou logs. Deposite a credencial em /config/tunnel-api-key por mecanismo seguro local, proprietário root e permissões 0600 ou mais restritas. Não use a chave de um serviço existente. Não ampliar acesso a arquivos compartilhados para provisionar.
4. Preencha host (IPv4 privado/Tailscale), ssh_user (conta dedicada), ssh_port, tunnel_id. Mude mode para active somente após as condições anteriores e revisão de segurança. 
5. Descubra o túnel no ChatGPT e crie um plugin privado. Homologue initialize, tools/list, `hostname`, `id`, `uname -m` e rejeição de comando/host não autorizado. Se o host tiver instalado o helper específico, teste também `publisher-inspect`. Confirme reconexão após reinício do app. Confirme também no Android. Nunca aprovar a operação administrativa apenas com teste de leitura.
6. Para conter o serviço: parar somente este app e retornar mode para qualification; não remover volume/chave nem alterar outros apps. Revogar somente o grant dedicado se necessário.

Configuração não contém senhas, tokens ou chaves privadas. A comunicação é de saída, sem portas do host, sem host_network, sem montagens de configuração de outros apps, sem permissões Supervisor.

O perfil não inclui shell, comandos arbitrários ou sudo administrativo. `publisher-inspect` é um comando fixo, sem argumentos e somente leitura. O host o executa como `fr-oci-publisher` por uma regra sudoers exata. Sem o helper/forced-command correspondente, o host rejeita a chamada. Não confundir essa inspeção com homologação do Publicador OCI.

## Diagnóstico restrito do Publicador OCI

O comando `publisher-inspect` existe somente para a inspeção de concorrência do Publicador OCI na missão MUSE-MCP-PARITY-001. O SSH MCP permite essa string exata; no host, o forced-command chama `/usr/local/libexec/ssh-mcp-publisher-inspect`, sem argumentos. Uma regra sudoers única permite executá-lo como `fr-oci-publisher`, nunca como root. O helper consulta somente metadados e arquivos-fonte Python em `/opt/forja-oci-publisher`; não lê arquivos de credenciais, não altera o serviço e não oferece acesso interativo. A política de host deve manter os comandos e o destino estritamente limitados.

## Atualização controlada do Publicador OCI

A candidata 0.1.0-test.5 prepara a string exata `publisher-upgrade`, sem argumentos. Esta alteração só amplia a lista permitida pelo cliente SSH MCP. Ela **não instala nem ativa** a operação no host.

A Forja ainda precisa do helper específico e da regra sudoers correspondente. O helper deverá aceitar somente a chamada sem argumentos, usar o SHA aprovado fixado no próprio código e executar o qualificador existente. O qualificador verifica o repositório, executa os testes, cria backups, reinicia somente `forja-oci-publisher.service` e faz rollback se a validação falhar.

**Estado desta candidata:** o host ainda possui somente `publisher-inspect`. Não instalar nem ativar a 0.1.0-test.5 no Home Assistant até que o helper `publisher-upgrade` esteja instalado e homologado na Forja. Não testar o comando de atualização como se fosse uma leitura: ele altera o Publicador e reinicia o serviço.
