# MCP Qualification 001 — temporário (test.10)

Uso exclusivo da Issue #18. Não é add-on de produção.

- Fonte: `mmcromero/portal-governanca`, branch `desenvolvimento`, commit `12dab99f25381d2a7015eb8fff2ab84082a75a68`.
- SDK oficial Python `mcp==2.3.0` / `mcp-types==2.3.0`, Python 3.13 e dependências com hashes.
- Base oficial multiarch pinada: `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Apenas ARM64, boot manual, sem portas, Ingress, host network, APIs do HA/Supervisor/Docker, volumes de host ou full access.
- O harness roda como root apenas dentro do container descartável para criar três UIDs de worker. Os workers usam UID/GID próprios, diretórios 0700, capabilities zeradas, `no_new_privs`, filtro BPF Seccomp AArch64 por worker e limites de processo.
- O filtro valida a ABI AArch64 e nega por `EPERM` syscalls selecionadas de controle de kernel, namespaces, tracing, keyrings, execução de programas, fanotify e io_uring. É um denylist, não uma allowlist completa.
- O teste confirma o modo com `prctl(PR_GET_SECCOMP)` no worker e uma chamada `execve` inofensiva barrada por `EPERM`; `/proc/self/status` é registrado apenas para diagnóstico complementar.
- Testa acesso a arquivos próprios/negados cruzados, chamadas MCP locais e falha/reinício de um worker sem interromper os demais.
- Os workers compartilham o namespace de rede do container; isolamento de rede entre adaptadores permanece pendente.
- O Dockerfile executa a suíte no build e o entrypoint a repete no runtime, encerrando com o resultado dos testes. Remover o app após registrar as evidências.
