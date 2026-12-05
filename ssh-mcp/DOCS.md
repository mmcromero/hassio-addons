# Configuração

O modo inicial **qualification** não abre conexão externa e não requer nenhuma credencial de túnel. Consulte os logs do app para verificar QUALIFICATION PASS e a chave pública dedicada.

Para ativar a candidata após revisar os testes:
1. Autorize somente a chave pública em uma conta dedicada, sem sudo, no host aprovado. A política do destino deve limitar o acesso e desabilitar forwarding; não use uma conta administrativa existente.
2. Verifique a chave pública do host por uma fonte confiável independente. Deposite o known_hosts validado no diretório de configuração exclusivo do app (montado somente leitura em /config).
3. Configure um túnel dedicado no OpenAI Platform, associado à conta ChatGPT pessoal. Confirme condições de uso/custos e permissões. Use chave de runtime com escopo mínimo de túnel; não envie segredos no chat, Git ou logs. Deposite a credencial em /config/tunnel-api-key por mecanismo seguro local, proprietário root e permissões 0600 ou mais restritas. Não use a chave de um serviço existente. Não ampliar acesso a arquivos compartilhados para provisionar.
4. Preencha host (IPv4 privado/Tailscale), ssh_user (conta dedicada), ssh_port, tunnel_id. Mude mode para active somente após as condições anteriores e revisão de segurança. 
5. Descubra o túnel no ChatGPT e crie um plugin privado. Homologue initialize, tools/list, hostname e rejeição de comando/host não autorizado em um destino de teste. Confirme reconexão após reinício do app. Confirme também no Android. Nunca aprovar a operação administrativa apenas com teste de leitura.
6. Para conter o serviço: parar somente este app e retornar mode para qualification; não remover volume/chave nem alterar outros apps. Revogar somente o grant dedicado se necessário.

Configuração não contém senhas, tokens ou chaves privadas. A comunicação é de saída, sem portas do host, sem host_network, sem montagens de configuração de outros apps, sem permissões Supervisor.

O perfil inicial não inclui comandos privilegiados ou arbitrários; ampliação futura requer revisão da política e teste próprio. Não confundir com homologação do Publicador OCI.
