# MCP Qualification 001 — temporário (test.3)

Uso exclusivo da Issue #18. Não é add-on de produção nem implementação da Central de MCPs.

- Fonte: `mmcromero/portal-governanca`, commit `e7c3d294d0d10657c15fff2cd8f8df79b9607ab9`.
- SDK oficial Python `mcp==2.3.0`, `mcp-types==2.3.0`; 35 dependências CPython 3.13 com hashes.
- Base oficial multiarch pinada: `python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3`.
- Apenas ARM64, boot manual, sem portas, Ingress, host network, Supervisor API, HA API, Docker API, volumes de host ou full access.
- O processo de teste roda como root **somente dentro do container descartável** para criar três UIDs de worker. Cada worker usa UID/GID próprio, diretório 0700, no_new_privs, seccomp e limites de processo. Nenhum segredo ou credencial real.
- O teste de processo comprova separação de UID/arquivos e contenção de crash. Os workers compartilham o namespace de rede do container; isolamento de rede por adaptador permanece pendente.
- Dockerfile executa a suíte no build; iniciar o app repete a suíte e encerra. Remover o app e esta pasta após registrar evidências.
