# Candidata experimental — 0.2.0-dev.42

- Fonte: mmcromero/fabricacao_e_orcamentos, release-candidate 79dbdaeb6fc88be22176027d850e65c5afb1f8f9
- Issue #89 AD-MCP-001, Plano C, build ARM64 no Supervisor.
- MCP desativado por padrão. Ativação exclusiva da conta de teste após validação.
- Estado: candidata preparada; build, instalação e homologação pendentes.
- Receita exige checksums do pacote, npm run build, npm test (inclui mcp-pilot, mcp-oauth, mcp-catalog e regressões anteriores), schema e portabilidade. Falha interrompe o build.
- Não modificar /data, Forja ou demais serviços. Não desinstalar.
