# MCP Qualification 001 — temporário (test.9)

Uso exclusivo da Issue #18. Não é add-on de produção.

- Fonte: `mmcromero/portal-governanca`, branch `desenvolvimento`, commit `7e22720848069dbb0ae41bc169dab42dfe518529`.
- SDK oficial Python `mcp==2.3.0` / `mcp-types==2.3.0`, Python 3.13 e dependências com hashes.
- Base oficial multiarch pinada: `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Apenas ARM64, boot manual, sem portas, Ingress, host network, APIs do HA/Supervisor/Docker, volumes de host ou full access.
- O harness roda como root apenas dentro do container descartável para criar três UIDs de worker. Os workers usam UID/GID próprios, diretórios 0700, capabilities zeradas, `no_new_privs`, filtro BPF Seccomp AArch64 por worker e limites de processo.
- O filtro valida a ABI AArch64 e nega por `EPERM` syscalls selecionadas de controle de kernel, namespaces, tracing, keyrings, execução de programas, fanotify e io_uring. É um denylist, não uma allowlist completa.
- Testa acesso a arquivos próprios/negados cruzados, chamadas MCP locais e falha/reinício de um worker sem interromper os demais.
- Os workers compartilham o namespace de rede do container; isolamento de rede entre adaptadores permanece pendente.
- O Dockerfile executa a suíte no build e o entrypoint a repete no runtime, encerrando com o resultado dos testes. Remover o app após registrar as evidências.
