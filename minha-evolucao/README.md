# Fábrica de Ideias - Sissy Me

Aplicativo pessoal e privado para Home Assistant. A interface reúne o Portal da Princesinha, acompanhamento corporal, treinos guiados, agenda mensal, diário pessoal e cuidados com a pele/depilação.

## Identificadores técnicos

- Repositório-fonte: `mmcromero/projeto-leticia`.
- Caminho: `app/minha-evolucao/`.
- Slug do manifesto: `minha_evolucao`.
- Diretório no catálogo: `minha-evolucao`.
- Porta interna Ingress: `8099`.
- Banco persistente: `/data/minha-evolucao.db`.
- Nome visível e `panel_title`: `Fábrica de Ideias - Sissy Me`.

Não renomear slug, diretório, volume ou porta sem decisão explícita e plano de migração.

## Funcionalidades

- Hoje com roteirinho diário, tarefinhas com pontos, ritual opcional da gaiolinha, ofensiva, álbum local, níveis e portinhas.
- Perfil e histórico de medidas corporais.
- Rotinas A/B/C, sessões, séries, repetições, resistência e histórico.
- Dez guias de exercício com imagem de capa estática e temporizador local. Vídeos e GIFs estão estacionados.
- Calendário mensal que reúne treinos concluídos e registros de autocuidado.
- Diário pessoal com campos opcionais.
- Rotina de pele e registro de depilação com próxima data sugerida.
- Nutrição visível como módulo planejado, sem prescrição.

Os módulos pessoais usam formulários HTML renderizados no servidor e persistem no SQLite. A API v1 documentada em `API.md` cobre o núcleo, medidas, sessões, séries e preferências; ela não define endpoints próprios para diário ou depilação.

## Arquitetura e segurança

- Python 3.13, biblioteca padrão, `http.server`, `sqlite3`, HTML gerado no servidor, CSS próprio e JavaScript local para o temporizador.
- Home Assistant Ingress como única entrada web, na porta interna 8099.
- Banco SQLite no volume persistente `/data`; manifesto usa `backup: cold`.
- Não declarar portas externas, host network, modo privilegiado, Docker API, Supervisor API ou token amplo.
- Preservar validação do peer Supervisor, `X-Ingress-Path`, CSRF nos formulários, escape HTML, SQL parametrizado e headers de segurança.
- Não inserir dados reais, registros íntimos, credenciais ou backups no Git, logs ou testes.

## Documentação

- [Documentação funcional e técnica](DOCS.md)
- [Contrato da API v1](API.md)
- [Changelog](CHANGELOG.md)
- [Issue canônica MIN-EVO-001](https://github.com/mmcromero/projeto-leticia/issues/1)
- [Checkpoint operacional](../../docs/CONTINUIDADE-MINHA-EVOLUCAO-001.md)

O estado de build, publicação, instalação, homologação e próxima ação pertence exclusivamente ao checkpoint de continuidade.
