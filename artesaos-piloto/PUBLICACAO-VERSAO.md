# Candidata experimental — 0.2.0-dev.44

- Candidata integral em release-candidate: `e33a417785021a14c34c86beea0853efeb3a68e8`.
- Base instalada e exportada 0.2.0-dev.43: `a76430e432ba73baef970ca85f3145b27b3c8208`. Transferência por delta exato, com os checksums do catálogo validados.
- Preenchimento de fotos em lote de produtos próprios existentes, com prévia e conferência de vínculos. Preserva a foto existente e os demais campos do produto. Não altera autenticação, MCP, configurações, schema, marca ou dependências.
- Verificação local de engenharia: build, 47 testes e cinco schemas conferidos. A receita inalterada do Supervisor repete hash, build, testes e validação de schema na arquitetura ARM64. Sem Actions ou nova infraestrutura.
- Instalação e aplicação de fotos são operações separadas. O pacote não contém fotos do catálogo de produtos nem dados reais.
