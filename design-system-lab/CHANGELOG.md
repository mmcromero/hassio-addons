# Changelog — Design System Lab

## 0.1.0-test.7 — 02/12/2026
- Catálogo aprovado persistido em /data, separado da execução; troca atômica após recibo T4 PASS.
- Versões imutáveis e links relativos ao Ingress; mantém acesso durante execução/falha e restaura após reinício.
- Testes de persistência, falha de candidato e rejeição de recibos/links simbólicos no build.
- Painéis separados de visualização e validação; mantém slug, credencial e porta.

## 0.1.0-test.6 — 25/11/2026
- Remove `ingress_entry: /` redundante para a página inicial na raiz; evita URL de Ingress com barra duplicada.

## 0.1.0-test.5 — 25/11/2026
- Corrige expansões de parâmetros shell no askpass e runner para que o Git receba o usuário/token somente durante o clone privado.

## 0.1.0-test.4 — 25/11/2026
- Substitui a base Home Assistant com S6 pela imagem oficial Node.js 22 Bookworm slim; o servidor inicia diretamente como PID 1, eliminando o conflito s6-overlay-suexec.
- Mantém a instalação de Chromium/Playwright e o campo protegido github_read_token.

## 0.1.0-test.3 — 25/11/2026
- Padroniza o nome exibido na loja e no painel com o prefixo oficial “Fábrica de Ideias”.

## 0.1.0-test.2 — 25/11/2026
- Remove o token GitHub do ambiente antes de executar npm ci, builds e testes do código baixado.

## 0.1.0-test.1 — 25/11/2026
- Primeira versão experimental para validação do Design System no Home Assistant ARM64.
- Clone privado com Fine-grained PAT somente leitura.
- npm ci, build, Vitest, Playwright/Chromium e Demo estática via Ingress.
- Sem acesso à API HA/Supervisor, Docker socket, host mounts ou portas públicas.
