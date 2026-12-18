# Sissy Me — documentação funcional e técnica

## 1. Produto e arquitetura

Sissy Me é um aplicativo pessoal para Home Assistant. A implementação usa um monólito modular: uma aplicação web, uma API versionada para o núcleo e módulos internos com responsabilidades separadas. A interface é única. Os dados permanecem em um banco SQLite local.

Tecnologia:
- Python 3.13 e biblioteca padrão.
- `http.server` e `sqlite3`.
- HTML renderizado no servidor e CSS próprio.
- JavaScript local somente para o temporizador dos exercícios.
- Dockerfile multi-stage, base Python 3.13 Alpine fixada por digest.

Identificadores que devem permanecer estáveis:
- slug: `minha_evolucao`;
- diretório do catálogo: `minha-evolucao`;
- porta interna Ingress: `8099`;
- banco: `/data/minha-evolucao.db`;
- nome e `panel_title`: `Fábrica de Ideias - Sissy Me`.

## 2. Navegação e módulos

A navegação principal tem cinco áreas: **Hoje, Treinar, Agenda, Diário e Cuidados**. Meu Corpo e Nutrição são acessíveis a partir de Hoje.

### Identidade visual — Princesa submissa

A interface do app (a mesma servida pelo Ingress) usa a identidade “01 · Princesa submissa” em todas as telas, não só em Hoje: rosa véu `#FFF0F6`, rosa renda `#FFD9E9`, rosa batom `#FF4F9A`, magenta `#A4135C`, lilás cetim `#E9DEF7`, vinho `#77204B` e dourado `#C9A24B` para conquistas e para o ritual da gaiolinha. Símbolo laço + coração + coroa e penteadeira são SVG locais embutidos no HTML; títulos usam serifada do sistema e o texto, sans do sistema — nenhum recurso externo é carregado, pois o app roda offline no Home Assistant. Cartões são janelinhas muito arredondadas com sombra rosada, botões são cápsulas, a navegação inferior é uma cápsula flutuante com ícones e item ativo rosa, as portinhas dos níveis têm formato de arco e a saudação de Hoje muda com o horário (“Bom dia/Boa tarde/Boa noite, princesinha”). Acessibilidade: foco visível, alvos de toque de pelo menos 44px, contraste do texto em vinho/magenta sobre os fundos claros e `prefers-reduced-motion` respeitado. Indicadores íntimos continuam ocultos por padrão.

### Hoje e Portal da Princesinha

- Roteirinho diário manhã, tarde e noite com tarefinhas e pontos.
- Desafio rotativo do dia.
- Ritual opcional da gaiolinha: não usei, só à noite (+10), só durante o dia (+15) ou dia inteiro (+30), com ofensiva de dias seguidos, selinho e bônus nos marcos de 3, 7, 14 e 30 dias. Não usar não gera punição.
- Fotinho opcional da gaiolinha (+10 uma vez por dia) e álbum especial local. As fotos ficam somente em `/data/album/`, com miniatura desfocada até o toque e opção de remoção. Nenhuma foto é enviada para serviço externo.
- Níveis e portinhas com conteúdo novo e recompensa. Conteúdo ainda planejado é identificado como planejado.
- Nutrição é módulo planejado e visível, sem prescrição médica e sem cadastro duplicado. O cardápio da semana é desbloqueio de direção do nível 3.
- Perfil básico.
- Histórico parcial de peso e circunferências.
- Relação cintura/quadril calculada somente quando cintura e quadril existem.
- Histórico e visualização da evolução.

### Treinar

- Três rotinas iniciais A/B/C com foco em glúteos, quadril e coxas.
- Início, retomada e conclusão de sessões.
- Registro de séries, repetições, resistência/carga, unidade, RPE e observações.
- Planejamento manual e histórico.
- As rotinas são modelos gerais. Não prescrevem carga individual.

### Guias de movimento

`app/coach.py` contém dez guias com posição inicial, ação e erros comuns:
1. Elevação pélvica.
2. Ponte de glúteos.
3. Agachamento com apoio.
4. Agachamento sumô com apoio.
5. Abdução de quadril com elástico.
6. Passos laterais com elástico.
7. Abdução em pé com apoio.
8. Extensão de quadril em quatro apoios.
9. Sentar e levantar da cadeira.
10. Passada para trás com apoio.

As figuras incluídas no código são imagens de capa SVG estáticas, leves e locais. Vídeos e GIFs estão estacionados por decisão da proprietária e não são exibidos nesta versão. A elevação pélvica com banco e a ponte de glúteos no chão são movimentos diferentes e devem manter ilustrações distintas.

### Temporizador

`app/coach.js` é servido pelo próprio aplicativo. Não faz chamadas de rede e não grava histórico.

- Exercício: 45 segundos.
- Descanso: 60 segundos.
- Ações: iniciar, pausar, continuar e reiniciar.
- Ajuste: incrementos de 15 segundos, com limites de 15 a 300 segundos.
- Respeitar `prefers-reduced-motion` nas animações CSS.

### Agenda

O calendário mensal combina:
- treinos concluídos;
- expressão feminina;
- cuidados com a pele;
- depilação;
- registros íntimos opcionais, ocultos por padrão.

A exibição de registros íntimos exige ação explícita da usuária no controle da agenda.

### Diário

O diário permite registrar por data, de forma opcional:
- expressão pessoal;
- castidade;
- orgasmo;
- cuidados da pele pela manhã;
- cuidados da pele à noite;
- nota de texto.

Os campos não são obrigatórios. Não exibir o conteúdo íntimo em logs, notificações ou indicadores públicos.

### Cuidados

- Rotina de pele pela manhã e à noite.
- Registro de depilação por data, região, método, intervalo e observação.
- Regiões e métodos permitidos são constantes em `personal.py`.
- A próxima data é uma sugestão calculada a partir do intervalo escolhido. Não é uma recomendação clínica.

## 3. Persistência e migração

Banco: `/data/minha-evolucao.db`.

O núcleo existente mantém perfil, medidas, preferências, sessões e séries. O módulo pessoal cria as tabelas `personal_diary` e `hair_care` de forma aditiva. A inicialização não deve apagar tabelas nem registros existentes.

O teste `test_migrating_existing_database_preserves_data` verifica a migração em banco sintético. Repetir validação em cópia sintética antes de qualquer mudança de schema. Não usar o banco real da proprietária como fixture.

O manifesto usa `backup: cold` para parar o app durante o backup SQLite.

## 4. API

A API v1 documentada em `API.md` cobre saúde, painel, perfil, medidas, sessões, séries e preferências. Os módulos de diário, agenda e depilação são renderizados no servidor e usam formulários HTML. Não inventar endpoints REST para esses módulos sem implementar, testar e documentar o contrato.

## 5. Ingress e segurança

- Ingress é a única entrada web; porta interna 8099.
- O servidor valida o peer confiável do Supervisor (`172.30.32.2`) e o cabeçalho dinâmico `X-Ingress-Path`.
- Nunca fixar, persistir ou registrar token/prefixo de sessão.
- Formulários HTML exigem token CSRF.
- Escritas da API exigem JSON e validam os cabeçalhos de origem quando presentes.
- Manter CSP, Cache-Control no-store, X-Content-Type-Options, Referrer-Policy, escape de HTML, SQL parametrizado e limite de corpo.
- Não declarar portas publicadas, host network, modo privilegiado, Docker API, Supervisor API ou Home Assistant API.
- O runtime usa usuário dedicado não-root após o bootstrap das permissões de `/data`.
- O diário não tem autenticação separada da sessão do Home Assistant. Administradores e pessoas com acesso aos backups/host podem acessar os registros. Não declarar criptografia ponta a ponta.
- Não há notificações íntimas automáticas nem sincronização externa dos registros.

## 6. Build e testes

O Dockerfile tem estágio de teste e estágio de runtime. A suíte é executada com:

```sh
python -m unittest discover -s /src/tests -v
```

Os testes estão em:
- `tests/test_server.py`;
- `tests/test_personal.py`.

O build deve ser feito para o SHA exato que será distribuído, nas arquiteturas declaradas no manifesto. Build aprovado não substitui homologação real do Ingress no Android.

## 7. Referências canônicas

- Contrato e autorizações: [Issue #1 — MIN-EVO-001](https://github.com/mmcromero/projeto-leticia/issues/1).
- Estado operacional: [Continuidade MIN-EVO-001](../../docs/CONTINUIDADE-MINHA-EVOLUCAO-001.md).
- Histórico de versão: [CHANGELOG](CHANGELOG.md).

Não manter neste documento cópias de SHAs de execução, estado do Home Assistant ou lista operacional de pendências.
