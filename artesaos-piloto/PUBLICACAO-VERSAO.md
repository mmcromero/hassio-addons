# Candidata experimental — 0.2.0-dev.43

- Fonte: `mmcromero/fabricacao_e_orcamentos:release-candidate` em `a76430e432ba73baef970ca85f3145b27b3c8208`.
- Base instalada: 0.2.0-dev.42, fonte `79dbdaeb6fc88be22176027d850e65c5afb1f8f9`, catálogo `069d62c52fc7d6309038523facb23f0777c25376`. Checksums integrais da base conferidos antes de aplicar o delta.
- Escopo: somente o fundo do logo oficial nas telas públicas de entrada (topo e rodapé). Nenhum novo asset, dependência, rota, migração, acesso, opção ou dado.
- Empacotamento: transferência controlada do delta de três arquivos da RC para o catálogo, mais metadados e SHA256SUMS; verificação direta da evidência de schema do pacote. A aprovação nativa não é presumida.
- Validação prévia de engenharia: npm ci, build, 43/43 testes e checksums dos cinco schemas executáveis sem abrir banco no Node 24.22.3 x86_64.
- O catálogo mantém a receita ARM64 do add-on instalado, com as mesmas verificações; não há receita Forja registrada para o SHA desta candidata. Sem Actions, nova imagem ou alterações a outros serviços. A instalação autorizada pelo proprietário e a homologação visual ainda são etapas separadas.
