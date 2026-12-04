# MCP Qualification 001 — temporário (test.2)

**Uso exclusivo:** Issue #18, qualificação experimental do SDK MCP oficial em Raspberry Pi ARM64. Não é add-on de produção e não implementa a Central de MCPs.

## Fonte e pins
- Código de testes e lock de dependências copiados sem alteração de `mmcromero/portal-governanca`, commit `ed95915f6646fcc7c96ba8c428bbf3b7c3646746`.
- SDK oficial Python MCP `mcp==2.3.0`, `mcp-types==2.3.0`; dependências CPython 3.13 com hashes.
- Base multiarch Docker Official Image `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Fonte dos testes: `experiments/mcp-qualification-001/tests`.

## Segurança
- Apenas arquitetura `aarch64`, boot manual, sem portas, Ingress, host network, Supervisor API, Home Assistant API, Docker API ou full access.
- Sem credenciais, tokens, chamadas externas ou integração com OpenBao/Kanban/Editorial.
- A instalação cria um container de teste descartável. O Dockerfile executa a suíte durante o build; iniciar o app repete a suíte e encerra.
- Remover o app e esta pasta após registrar os resultados. Não manter instalado.

## Cobertura
- Cliente/servidor oficial, registro incremental de três conexões, isolamento lógico das ferramentas, falhas e revogação.
- Revisões de protocolo `2026-07-28` e `2025-11-25`.
- Transporte Streamable HTTP em loopback.
