# Distribuição e instalação

A construção ocorre no dispositivo-alvo pelo Supervisor, com Dockerfile e testes incluídos. O app conserva a identidade técnica do componente, mas o Supervisor atribui novo identificador completo quando a origem muda de Local para catálogo. Os gates de UID/socket e TLS são obrigatórios.

Para uma migração, preserve estado, histórico, permissões, configuração e integrações existentes por procedimento separado. Verifique o backup e mantenha uma única réplica LiveSync. Mantenha o antigo app instalado (parado apenas na janela controlada) para rollback até confirmação de preservação e funcionamento. Habilite boot automático e watchdog no novo app somente após aceite. O transporte delegado é opcional; sem provisionamento específico o legado permanece inalterado.

Não versionar dados, credenciais, configurações técnicas reais, backup ou arquivos de runtime. Consulte o procedimento privado de migração autorizado no projeto original.
