# Changelog — Fábrica de Ideias - Central Kanban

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
