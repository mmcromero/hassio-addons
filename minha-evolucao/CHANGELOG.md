# Changelog

## 0.2.0 — 2026-12-17 (homologação móvel)

- Tela Treinar com três rotinas iniciais A/B/C, exercícios e orientações gerais para glúteos, quadril e coxas, sem definir carga pessoal.
- Início, retomada e conclusão de sessão; registro rápido de séries, repetições e resistência, com progresso persistido no SQLite.
- Navegação única e fixa no rodapé no celular; a tela inicial de treinos não usa submenu duplicado.
- Tela de histórico e planejamento existentes preservadas; testes adicionados para registrar séries e rejeitar ações inválidas.
- Build OCI e 33 testes automatizados aprovados em AMD64/ARM64. Publicação e instalação autorizadas para homologação móvel; o teste visual no Android permanece pendente.

## 0.1.1 — 2026-12-17

- Corrige a recusa indevida de formulários no Ingress móvel do Home Assistant.
- Introduz token CSRF aleatório nos formulários e verificação no servidor, sem depender do Host e Origin reescritos pelo proxy.
- Rejeita formulários sem token válido antes de qualquer gravação e adiciona testes de regressão.
- A atualização do App preserva o volume persistente /data.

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
