# Minha Evolução 0.2.0 — documentação

## Funcionalidades

- Perfil básico: apelido, idade e altura.
- Histórico parcial de medidas: peso, busto, cintura, abdômen, quadril, coxas e ombros.
- Relação cintura/quadril calculada somente quando cintura e quadril existem.
- Preferências de frequência, dias e horário de treino.
- Sessões planejadas, concluídas, não realizadas ou remarcadas.
- Registro de séries, repetições, resistência, unidade, RPE e observações.
- API HTTP versionada para leitura e escrita pelo HA-MCP.

## Curvas — treino guiado

- Três rotinas iniciais A/B/C, com foco em glúteos, quadril e coxas.
- Início, retomada e conclusão de sessões.
- Registro contextual de séries, repetições e resistência durante o exercício.
- Progresso da sessão e histórico persistidos no SQLite existente.
- Os treinos são modelos gerais, não prescrição individualizada de cargas. A usuária ajusta a resistência de forma conservadora e interrompe a atividade em caso de dor.
- A rotina guiada utiliza as tabelas de sessões e séries já existentes; os dados permanecem em `/data/minha-evolucao.db`.

## Dados e backup

SQLite em `/data/minha-evolucao.db`. Não versionar dados reais, backups, medidas ou registros no Git. O manifesto usa `backup: cold` para interromper o App durante o backup e reduzir o risco de copiar o SQLite durante uma gravação.

## Ingress e segurança

Ingress ativo na porta interna 8099. O servidor exige o peer do proxy Supervisor (172.30.32.2) e um `X-Ingress-Path` válido, tratando tanto o caminho com prefixo quanto o caminho já relativo à raiz do App. O token dinâmico nunca é registrado nos logs. Não há porta publicada, token do Supervisor ou permissão administrativa do Home Assistant.

Os formulários HTML incluem um token CSRF aleatório, gerado na inicialização do App e validado com `hmac.compare_digest` antes de qualquer gravação. A validação dos formulários não depende da comparação Host/Origin/Referer reescrita pelo proxy Ingress. Tokens ausentes ou inválidos são rejeitados. Escritas da API exigem JSON; cabeçalhos de origem presentes continuam sujeitos à validação aplicável à API.

O runtime prepara permissões de `/data` e reduz privilégios para o usuário dedicado `minhaevolucao`. O modo local de teste é habilitado apenas por `ALLOW_LOCALHOST=true`; não usar em produção.

## Navegação móvel

A navegação principal fica fixa no rodapé em telas móveis, com espaçamento para a área segura do dispositivo. A tela inicial de treino guiado não apresenta um segundo submenu. Os testes automatizados verificam a presença da navegação fixa e a ausência do submenu duplicado.

**Limite de homologação:** a renderização real no WebView Android, incluindo rolagem e comportamento do teclado, ainda precisa de teste visual no dispositivo. O build e os testes automatizados não substituem essa homologação.

## Build, distribuição e homologação

- Dockerfile multi-stage com execução de `python -m unittest discover -s /src/tests -v` no estágio de testes.
- Imagem-base Python 3.13 Alpine fixada por digest multiarch.
- Imagem final copia somente a aplicação, remove pip/setuptools/wheel e executa o servidor como usuário não-root.
- Código 0.2.0 integrado em `desenvolvimento` no commit `319dd2bd9414bd8a7e95f7823b10a783100e4fae`; a suíte contém 33 métodos de teste.
- Build OCI isolado aprovado para linux/amd64 e linux/arm64, proveniência `result=passed`, `network=disabled`. Candidato Forja `2c62b90cb4fc5a9c356194179a453928`; job de build `581cbc1800484955a10d45e20971cb85`.
- Imagens multiarch importadas e verificadas no depósito privado offline da Forja. O serviço Publicador OCI distribui para registro GHCR privado, sem autenticação de pull homologada no Supervisor; por isso a instalação controlada para teste móvel usa o Plano C do catálogo, com build local ARM64.
- A atualização do App deve preservar o volume persistente `/data`; verificar versão e estado no Supervisor após a instalação. Não inferir que a homologação móvel foi concluída apenas pelo build.
- O scan Trivy permanece **NÃO EXECUTADO**, conforme decisão do proprietário. Não declarar a imagem livre de CVEs.

A proprietária autorizou publicar e instalar a 0.2.0 exclusivamente para homologação no Home Assistant em 17/12/2026. Após a instalação, verificar a abertura pelo botão oficial, navegação, registro real, persistência e logs. Não declarar homologação final antes do teste visual.
