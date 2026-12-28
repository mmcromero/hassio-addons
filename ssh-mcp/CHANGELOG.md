# 0.1.1-rc.6 — 28/12/2026

- Depois de um reinício, o modo já ligado volta na hora mesmo com o Supervisor sem responder. Na atualização para a rc.5, às 2h29, o Indefinido continuou ligado, mas o acesso ficou restrito por 2min36 esperando o Supervisor.
- Documenta que `id` sozinho responde sempre como `ssh_mcp`; o teste certo é `whoami; id`.

# 0.1.1-rc.5 — 28/12/2026

- Corrige a troca da autorização sem prazo: no Raspberry o servidor atende também por IPv6, e o app não via os comandos em andamento. A troca poderia encerrar um comando. Achado na conferência da rc.4, antes de o modo ser ligado.

# 0.1.1-rc.4 — 28/12/2026

- Opção "Indefinido" no modo administrativo, ao lado de 15, 30 e 60 minutos. Não é o padrão. Fica ligado até o proprietário desligar.
- O modo sobrevive ao reinício do app, do Raspberry e da Forja. Com prazo, mantém o horário original de término. Antes, parar o app desligava a opção, e uma única consulta sem resposta também.
- Tela do proprietário em "Abrir interface web" (Ingress): situação, desde quando, ligar, trocar prazo e desligar na hora. Só administrador do Home Assistant; nenhuma rota de agente chega a ela.
- A Forja não muda: continua aceitando só autorizações de 15, 30 ou 60 minutos, presas ao boot dela. Sem prazo, o app troca a autorização antes do fim, só quando não há comando em andamento.
- Estado novo em `/data/owner-window.json`. Ausente ou danificado, volta desligado e a tela diz isso.

# 0.1.1-rc.3 — 25/12/2026

- Desliga o indicador de administração via Supervisor usando o próprio socket já disponível; sem nova permissão ou elevação.
- Preserva as opções existentes, confirma leitura após escrita e nunca ativa acesso por API. Recibo expirado só é limpo após desligamento comprovado, e nova ativação exige opção real do proprietário no Supervisor.
- Testes de regressão de leitura, atualização preservando outros campos, falha de confirmação e bloqueio de opção local obsoleta.

# 0.1.1-rc.1 — 23/12/2026

- Transporte MCP HTTP nativo privado dentro da rede bridge do Home Assistant, com autenticação bearer local e perfil estritamente restrito. Nenhuma porta publicada, nenhum novo túnel.
- Reutiliza chave SSH dedicada, known_hosts e destino Forja existentes. `mode: universal` não usa a chave de túnel OpenAI e não admite perfil administrativo. Nenhuma opção de admin adicionada ao catálogo; modo active continua legado para rollback.
- Build ARM64 real aprovado: 14 testes e NATIVE_HTTP_SMOKE PASS, catálogo quatro ferramentas e chave real confirmada por hostname forja-01. Validação operacional posterior ao upgrade é obrigatória. Issue portal-governanca #18.

## Documentação — 07/12/2026

- Corrige o estado do túnel OpenAI: o objeto existente já foi renomeado para **SSH MCP Forja** em 06/12/2026, preservando o mesmo Tunnel ID.
- Registra que algumas sessões ChatGPT ainda podem exibir o namespace legado `SSH_MCP___Raspberry_Pi`.
- Documenta o limite de chamadas observado de 10 requests/min e orienta aguardar a renovação da janela em vez de transferir a execução ao proprietário.
- Reforça o roteamento obrigatório para agentes ChatGPT em GOV-STD-001 §5.2.1. Nenhuma configuração de runtime ou credencial foi alterada nesta atualização documental.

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
