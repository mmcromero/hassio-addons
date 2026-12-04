# MCP Qualification 001 — temporário (test.7)

Uso exclusivo da Issue #18. Não é add-on de produção.

- Fonte: `mmcromero/portal-governanca`, commit `1e65b5f4668977b7022ac416296a5a1cf61f6950`.
- SDK oficial Python `mcp==2.3.0` / `mcp-types==2.3.0`, Python 3.13 e dependências com hashes.
- Base oficial multiarch pinada: `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Apenas ARM64, boot manual, sem portas, Ingress, host network, APIs do HA/Supervisor/Docker, volumes de host ou full access.
- O harness roda como root apenas dentro do container descartável para criar três UIDs de worker. Os workers usam UID/GID próprios, diretórios 0700, capabilities zeradas, no_new_privs, seccomp e limites de processo.
- Testa falha/reinício de um worker sem interromper os outros. Os workers compartilham o namespace de rede do container; isolamento de rede por adaptador permanece pendente.
- Dockerfile lista e coleta os testes antes de executá-los no build. O entrypoint executa novamente e permanece ativo para inspeção dos logs; parar e remover após registrar evidências.
