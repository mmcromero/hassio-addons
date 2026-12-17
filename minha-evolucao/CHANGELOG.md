# Changelog

## 0.1.0 — 2026-12-17

- Primeira versão distribuída do aplicativo Minha Evolução.
- Interface web mobile-first com Ingress; perfil, medidas, preferências, sessões e séries.
- API HTTP versionada e banco SQLite persistente em /data.
- Ingress validado pelo peer do Supervisor e X-Ingress-Path dinâmico; redirecionamentos preservam a base da sessão.
- Formulários protegidos por validação de mesma origem; escritas da API exigem JSON.
- Runtime reduz privilégios para usuário dedicado após preparar /data.
- Build OCI multiarch da revisão de código aprovado para linux/amd64 e linux/arm64; estágio Docker executou 25 testes.
- Distribuição inicial sem imagem pré-compilada: o Supervisor construiu a imagem ARM64 no dispositivo e iniciou o contêiner.
- Log de inicialização confirmado: `Minha Evolução 0.1.0 listening on 8099`.
- Validação visual do Ingress e homologação dos fluxos de uso permanecem pendentes.
- Scan Trivy não executado; não há alegação de imagem livre de CVEs.
