# MCP Qualification 001 — temporário (test.13)

Uso exclusivo da Issue #18. Não é add-on de produção.

- Fonte: `mmcromero/portal-governanca`, commit `b33818804cbaa34c3b5a45d8bde2d14b93276b48`.
- SDK oficial Python `mcp==2.3.0` / `mcp-types==2.3.0`, Python 3.13 e dependências fixadas por hash.
- Base oficial multiarch pinada: `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Apenas ARM64, boot manual, sem portas, Ingress, host network, APIs HA/Supervisor/Docker, volumes de host ou full_access.
- Suíte HTTP e stdio. Workers stdio em processos separados com UID/GID próprios, diretórios privados, no_new_privs, RLIMIT e Seccomp BPF.
- Seccomp bloqueia sockets IP e operações de conexão; permite somente socketpair(AF_UNIX) e operações locais do event loop. Verifica ausência de socket FD herdado.
- Testes de crash/restart e comunicação MCP oficial por stdin/stdout. Nenhuma credencial real.
- Dockerfile coleta e executa a suíte no build; a execução do add-on repete os testes e encerra.
