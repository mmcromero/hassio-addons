# Instruções do repositório

Antes de atuar, consulte a fonte canônica [GOV-ACT-001](https://github.com/mmcromero/governanca-master/blob/main/ATIVAR.md), a [GOV-STD-001 vigente](https://github.com/mmcromero/fabricacao_e_orcamentos/blob/main/docs/operacao/GOV_STD_001.md) e o mapa de portfólio. Não copie essas normas para este arquivo.

## Missão e continuidade

- Escopo, autorização e aceite: [Portal de Governança — Issue #19](https://github.com/mmcromero/portal-governanca/issues/19).
- Único checkpoint operacional: [CONTINUIDADE-CREDENTIAL-INVENTORY-001.md](https://github.com/mmcromero/portal-governanca/blob/desenvolvimento/docs/CONTINUIDADE-CREDENTIAL-INVENTORY-001.md).
- Não criar Issue concorrente nem outro arquivo de continuidade para a mesma missão.

## Limites específicos

- A Central é dona da UI, API e catálogo. O Portal deve incorporá-la pelo contrato PORTAL-TOOL-STD-001, sem duplicar interface ou dados.
- Os modos direto e integrado devem usar a mesma UI/API e a mesma fonte de dados.
- Segredos somente no OpenBao. Não versionar segredos, certificados privados, chaves ou dados de runtime.
- Não copiar nem reutilizar a identidade mTLS privada do Portal. A Central precisa de identidade própria autorizada pelo OpenBao, preservando o fingerprint e o acesso atuais do Portal.
- Não alterar a instância, os segredos, os grants ou as identidades existentes do OpenBao; mudanças aditivas de confiança precisam manter o Portal funcional e ser qualificadas.
- A integração G6/MCP Kanban (#17/#21) não pertence a esta missão.
- Manter separados os gates de escrita de metadados e de segredos; ambos começam desabilitados.
- Migração do catálogo deve preservar IDs, metadados e auditoria, validar integridade e manter um único escritor após o corte.
- Branches permanentes: `desenvolvimento` → `release-candidate` → `main`. Não promover sem os gates documentados.
- GitHub Actions pode executar somente `npm ci`, testes, build local e build Docker ARM64 de validação sem publicação. É proibido publicar imagem, alterar catálogo HA, instalar add-on ou fazer deploy por Actions. A publicação/instalação HA segue o procedimento Supervisor e autorização específica.
