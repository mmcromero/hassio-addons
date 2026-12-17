# Minha Evolução 0.1.0 — documentação

## Funcionalidades
- Perfil básico: nome/apelido, idade e altura.
- Histórico parcial de medidas: peso, busto, cintura, abdômen, quadril, coxas e ombros.
- Relação cintura/quadril calculada somente quando as duas medidas existem.
- Preferências de frequência, dias e horário de treino.
- Sessões planejadas, concluídas, não realizadas ou reabertas.
- Registro de séries, repetições, resistência, unidade e RPE.
- API HTTP versionada para leitura e escrita pelo HA-MCP.

## Dados e backup
SQLite em `/data/minha-evolucao.db`. Não versionar dados reais, backups, medidas ou registros no Git. O manifesto usa `backup: cold` para interromper o App durante o backup e reduzir o risco de copiar o SQLite durante uma gravação.

## Ingress e segurança
Ingress ativo na porta interna 8099. O servidor exige o peer do proxy Supervisor (172.30.32.2) e um `X-Ingress-Path` válido, tratando tanto o caminho com prefixo quanto o caminho já relativo à raiz do App. O token dinâmico nunca é registrado nos logs. Não há porta publicada, token do Supervisor ou permissão administrativa do Home Assistant.

Formulários do navegador exigem Origin/Referer da mesma origem. Escritas da API exigem JSON; quando Origin/Referer estão presentes, são validados. O runtime inicia como root somente para preparar permissões de `/data` e imediatamente reduz privilégios para o usuário dedicado `minhaevolucao`. O modo local de teste é habilitado apenas por `ALLOW_LOCALHOST=true`; não usar em produção.

## API e MCP
Consulte `API.md` nesta pasta para o contrato HTTP. O proxy automático do HA-MCP não respondeu nesta sessão porque o componente `ha_mcp_tools` não está disponível; não foi instalado nem se reiniciou o Core para contornar essa limitação. A API permanece acessível pela sessão autenticada do Home Assistant/Ingress. A integração MCP ainda não foi homologada.

## Build, instalação e distribuição
O Dockerfile fixa a imagem-base Python 3.13 Alpine pelo digest multiarch. A primeira etapa executa os testes automatizados. A imagem final copia apenas a aplicação, remove pip, setuptools e wheel e executa o servidor como usuário não-root.

O build OCI da revisão de código foi concluído para linux/amd64 e linux/arm64; os 25 testes do estágio Docker foram executados. O pacote público não declara `image:`, então o Supervisor construiu a imagem localmente no host ARM64. A instalação terminou e o contêiner iniciou; o log confirmou `Minha Evolução 0.1.0 listening on 8099`.

A validação visual/funcional do Ingress, o teste de leitura/escrita pela API, persistência após reinício e backup/restore ainda não foram executados. Não inserir dados pessoais em testes sintéticos. O scan de vulnerabilidades Trivy não foi executado; não declarar a imagem livre de CVEs.
