# Changelog

## 0.1.0-test.6 — 06/12/2026

- Renomeia a identificação visível para **Fábrica de Ideias - SSH MCP Forja**.
- Explicita que o destino SSH é exclusivamente a Forja 01; o add-on não administra o Raspberry Pi/Home Assistant e não é conexão MCP para o Muse.
- Preserva o slug técnico `ssh_mcp` e o nome interno de protocolo `ssh-mcp`.
- Mantém a allowlist fixa `hostname|id|uname -m|publisher-inspect|publisher-upgrade` introduzida na candidata .5.
- Documenta a instalação e qualificação do helper `publisher-upgrade` na Forja, sem liberar shell, argumentos, encadeamento ou sudo geral.
- Registra que o nome do túnel OpenAI é metadado separado; o rótulo remoto antigo ainda precisa ser renomeado na Platform com permissão Tunnels Read + Manage.

## 0.1.0-test.5 — 06/12/2026

- Prepara a allowlist para o comando fixo `publisher-upgrade`, sem argumentos.
- O comando não fica operacional apenas com esta candidata: depende do helper específico e da regra sudoers já preparados no host.
- Mantém `publisher-inspect` e os limites atuais. Não habilita shell, sudo geral, PTY, SFTP ou forwarding.

## 0.1.0-test.4 — 05/12/2026

- Acrescenta `publisher-inspect` como comando SSH exato, sem argumentos, para diagnóstico somente leitura do código do Publicador OCI; a execução depende do forced-command e da regra sudoers restrita no host.
- O smoke test passa a verificar a allowlist completa e exata.

## 0.1.0-test.3 — 05/12/2026

- Corrige leitura de notificações assíncronas durante qualificação MCP, sem relaxar os testes.
- Test.2 instalada, mas inicialização bloqueada pelo teste de protocolo em runtime.

## 0.1.0-test.2 — 05/12/2026

- Corrige lista de ferramentas desabilitadas: um argumento separado por vírgulas, evitando sobrescrita na leitura de flags repetidas.
- Mantém teste obrigatório de exposição de exatamente quatro ferramentas.
- Test.1 rejeitada pelo teste de segurança; nenhum serviço instalado.

## 0.1.0-test.1 — 05/12/2026

- Empacotamento ARM64 dos dois componentes upstream fixados.
- Perfil inicial estrito, quatro ferramentas, nenhuma porta pública.
- Modo qualification como padrão; geração de chave dedicada e testes MCP locais.
- Ativação condicionada à configuração segura de host, conta e túnel dedicados.
- Candidata: build e homologação reais pendentes até evidência do Supervisor.
