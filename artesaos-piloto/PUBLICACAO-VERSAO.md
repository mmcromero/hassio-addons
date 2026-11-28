# Publicação de candidata — 0.2.0-dev.41

- Fonte privada: `mmcromero/fabricacao_e_orcamentos`
- Branch congelada: `release-candidate`
- SHA da fonte: `d2b13d1dd8c0a0772966ad65ce02eb61aa143d26`
- Destino: `mmcromero/hassio-addons:main/artesaos-piloto/`
- Slug preservado: `artesaos_piloto`
- Arquitetura: `aarch64`
- Build: Node.js 24.19.0 pelo Supervisor no Raspberry Pi

## Escopo

Importação de fabricação com conciliação WooCommerce e Excel. WooCommerce é a fonte prioritária de categorias, incluindo categorias vazias; a planilha apenas complementa categorias ausentes. A prévia das categorias antecede a conciliação dos produtos. Nenhuma importação real é confirmada automaticamente.

## Histórico de validação no Supervisor

- dev.38: erros de narrowing TypeScript e testes excluídos do contexto Docker.
- dev.39: 22 testes passaram; build interrompido por comparação discriminada redundante (TS2367).
- dev.40: comparação redundante removida; build completo aguardando nova execução.

## Validação

- Suíte Node.js 24 observada no dev.40: 22/22 PASS.
- Build TypeScript/Node 24 dev.41: pendente.
- Verificação de schema, runtime e build Supervisor: pendentes.
- Instalação e homologação funcional: pendentes.
- Nenhuma categoria ou produto real foi gravado durante a preparação.

Candidata experimental para homologação no Home Assistant; não é uma declaração de estabilidade.
