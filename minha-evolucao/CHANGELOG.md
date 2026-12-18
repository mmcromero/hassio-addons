# Changelog

## 0.3.1 — 2026-12-17

- Corrige o Bad Gateway ao abrir a tela Hoje quando o servidor é iniciado diretamente pelo Supervisor. O SVG da penteadeira e o layout da 0.3.0 permanecem iguais.
- Acrescenta teste HTTP no modo de importação do contêiner, com banco temporário.

## 0.3.0 — desenvolvimento

- Identidade visual “01 · Princesa submissa” aplicada ao app real em todas as telas (Hoje, Treinar, sessão ativa, Agenda, Diário, Cuidados, Meu Corpo e Nutrição): fundo rosa véu com gradiente, símbolo laço + coração + coroa e penteadeira em SVG local, saudação conforme o horário, ritual da gaiolinha dourado como primeiro cartão de Hoje, janelinhas muito arredondadas, botões cápsula rosa batom, navegação inferior flutuante em cápsula com ícones, portinhas em arco, calendário com dia atual em destaque e capas estáticas nas cores do tema. Sem fonte ou recurso externo (offline no Home Assistant); foco visível, alvos de toque ≥44px e `prefers-reduced-motion` mantidos.
- Produto passa a se chamar Sissy Me (nome visível do add-on mantém prefixo obrigatório Fábrica de Ideias); slug técnico e diretório existentes são preservados.
- Diário íntimo com marcações de expressão feminina, castidade, orgasmo e autocuidado, com notas opcionais.
- Agenda mensal reúne treinos concluídos, expressão feminina, cuidados com a pele e depilação; indicadores íntimos ocultos por padrão, com visualização optativa.
- Rotina de pele diária e registro de depilação por região, método e intervalo editável, com próxima data sugerida.
- Portal da Princesinha em Hoje: roteirinho manhã/tarde/noite, tarefinhas com pontos, desafio do dia, níveis e portinhas com conteúdo novo e recompensa.
- Ritual opcional da gaiolinha com pesos por período, ofensiva de dias seguidos, bônus de marcos, fotinho opcional com bônus diário e álbum especial local em `/data/album/`.
- Nutrição visível como módulo planejado, sem prescrição e sem cadastro duplicado.
- Exercícios somente com imagem de capa SVG estática; vídeos e GIFs estacionados por decisão da proprietária.
- Persistência em tabelas SQLite aditivas do diário, cuidados e portal, com migração que não apaga dados antigos.
- Testes de regressão da agenda, privacidade e entradas inválidas adicionados; suíte local com 70 testes aprovados, incluindo saudação por horário, tokens do tema e símbolo local sem dependência externa.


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
