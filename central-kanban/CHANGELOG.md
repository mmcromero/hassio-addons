# 0.1.0-dev.20

- Vite 5.4.21 atualizado para 6.4.6 e Vitest 2.1.9 para 3.2.7, por causa da falha CVE-2026-140097 (a linha 5 do Vite não tem correção). O Vite só monta a interface; não roda no aplicativo instalado.
- Nenhuma mudança de tela, regra, dado, credencial ou permissão.

# 0.1.0-dev.18

- Atualiza a regressão de movimentação ambígua para exigir confirmação quando a releitura do GitHub prova que a gravação foi aplicada.
- Mantém a negação de movimentos com origem desatualizada e o bloqueio de operações ainda não comprovadas.
- Inclui os testes de reconciliação automática, verificação posterior e idempotência da inclusão de Issues.

# 0.1.0-dev.17

- Reconcilia operações pendentes pela releitura real do GitHub antes de bloquear novas gravações.
- `kanban_verify` agora confirma e persiste operações cuja gravação foi aplicada apesar de resposta perdida.
- Após erro ou resposta ambígua de mutação, tenta confirmar o resultado por releitura antes de retornar indeterminado.
- Mantém bloqueio para operações não comprovadas, conflitos de origem e estados parciais; inclui regressões de idempotência e recuperação.

# 0.1.0-dev.16

- A automação aceita os nomes equivalentes em português e inglês das colunas de status, sem adivinhar quando há duas candidatas.

# 0.1.0-dev.15

- O poller pode retomar um cursor de até sete dias somente no repositório autorizado, sem ampliar a janela manual de 24 horas ou processar um lote incompleto.

# 0.1.0-dev.14

- Executa leitura e processamento do poller dentro de escopos individuais de credenciais compartilhadas, sem fallback e com isolamento entre eventos.

# 0.1.0-dev.13

- O sincronizador de eventos passa a usar credenciais compartilhadas, com renovação a cada consulta e proteção contra iniciar sem cursor migrado. A opção de ativação permanece desligada por padrão.

## 0.1.0-dev.12

- MCP usa a mesma janela breve de catálogo do aplicativo, sem forçar varredura completa a cada chamada.
- Registra se a falha ocorreu na listagem ou na leitura dos marcadores, publicando somente categorias de erro autorizadas nos logs privados.

# 0.1.0-dev.11

- Reaproveita o endereço HTTPS privado já configurado para o cofre, sem supor seu alias DNS nem porta. Mantém TLS, validação da autoridade e pin do servidor.

# 0.1.0-dev.10

- Usa o catálogo de projetos no modo de escrita e MCP. Resolve o quadro por vínculo real, com criação privada apenas quando solicitada.
- Reaproveita a identidade privada instalada e permite parear o gateway com certificados públicos, sem terminal por projeto.

# 0.1.0-dev.9

- Acesso compartilhado de leitura e escrita no Kanban, na interface e no MCP direto.

# 0.1.0-dev.8

- Leitura de credenciais compartilhadas no OpenBao.
- MCP privado de leitura, com identidade do gateway, quadro fixado e autorização com vencimento.

# Changelog — Fábrica de Ideias - Central Kanban

## 0.1.0-dev.7 — 2026-12-07

- O seletor pode reaproveitar o catálogo de projetos já registrados na governança, sem cadastrar ID de quadro, editar a lista de alvos a cada projeto ou usar PowerShell.
- Quando falta associação, o painel orienta o vínculo no GitHub pelo repositório certo e revalida pela própria Central. A Central não altera vínculos nem cria quadros por conta própria. A descoberta pelo catálogo é opcional e vem desligada.

## 0.1.0-dev.6 — 2026-12-07

- Candidata com descoberta de quadros por repositório autorizado, sem cadastrar ID de quadro, e a mesma interface no app independente e no Portal.
- A descoberta multiprojeto fica desligada por padrão. Quando ativada, o quadro âncora continua fixado e rascunhos sem repositório ficam ocultos.

## 0.1.0-dev.5 — 2026-12-07

- Serializa a entrega dos perfis do OpenBao para evitar disputa pelo lock, sem cache de tokens.

## 0.1.0-dev.4 — 2026-12-07

- Modo cofre usa só GET. O diagnóstico distingue falhas de autenticação e permissão de falhas de consulta e quadro não associado.

## 0.1.0-dev.3 — 2026-12-06

- Modo opcional de leitura de um único quadro usando dois perfis do cofre, sem PAT em configuração. Modo desativado por padrão; não ativa poller, MCP, G6 ou escrita.

## 0.1.0-dev.2 — 2026-12-04

- Corrigido o tipo do elemento raiz da interface: a validação de `#app` agora produz uma referência `HTMLElement` não anulável antes do uso nas funções de montagem.
- A primeira qualificação no Supervisor confirmou 147 testes PASS; o build TypeScript apontou apenas a nulabilidade de `root`, agora corrigida.

## 0.1.0-dev.1 — 2026-12-04

- Primeira implementação independente do aplicativo Home Assistant.
- Portados domínio GitHub Projects V2, interface Kanban, MCP, adaptador G6/OpenBao, poller/processador de eventos e ledger próprio.
- Manifesto aarch64 com HA Ingress.
- Poller, MCP, G6 MCP e funções administrativas permanecem desativados por padrão.
- Nenhuma migração de journals, ativação do poller ou corte do runtime legado faz parte desta versão.
