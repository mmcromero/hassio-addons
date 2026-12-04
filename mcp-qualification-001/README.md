# MCP Qualification 001 — temporário (test.11)

Uso exclusivo da Issue #18. Não é add-on de produção.

- Fonte: `mmcromero/portal-governanca`, commit `c799bd0274d2c3235b99112c527857fc2d6c2eef`.
- SDK oficial Python `mcp==2.3.0` / `mcp-types==2.3.0`, Python 3.13 e dependências fixadas por hash.
- Base oficial multiarch pinada: `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Apenas ARM64, boot manual, sem portas, Ingress, host network, APIs HA/Supervisor/Docker, volumes de host ou full_access.
- Suíte HTTP e stdio. A suíte stdio inicia workers em processos separados, com UID/GID próprios, diretórios privados, no_new_privs, RLIMIT e filtro Seccomp que bloqueia sockets IP e syscalls de rede, permitindo apenas socketpair(AF_UNIX) para o event loop local.
- Testes de crash/restart e comunicação MCP oficial por stdin/stdout. Nenhuma credencial real.
- Dockerfile lista, coleta e executa todos os testes no build; a execução do add-on repete a suíte e encerra.
