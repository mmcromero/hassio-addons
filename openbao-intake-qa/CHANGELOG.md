# 0.1.0-test.11
- Preserva separadamente os pins legados: n8n fixture `fixture-21` e consumidor direto `poc-kanban-mcp-001`.
- Inclui regressões para ambos os construtores legados; mantém targets universais apenas pela configuração explícita.
- Fonte: `portal-governanca@2ccd62d94de4a19d872b7b8ab17a7415fdefd4f9`.

# 0.1.0-test.10
- Invalida explicitamente as camadas de build anteriores usando BUILD_VERSION para garantir cópia da fonte atual.
- Adiciona preflight ARM64 para confirmar que o construtor legado rejeita projeto diferente do piloto #21.
- Mantém as suítes separadas para identificar a primeira falha sem mascarar regressões.

# 0.1.0-test.9
- Restaura o pin do construtor legado para `poc-kanban-mcp-001`; targets adicionais seguem somente pela configuração explícita.
- Adiciona teste de regressão para impedir que o construtor legado aceite outro projeto.
- Fonte: `portal-governanca@865176c1014dc708dc107774a78ac142ef327314`.

# 0.1.0-test.8
- Restaura compatibilidade de `PortalGrants._scope()` sem argumentos para o piloto legado #21.
- Mantém `kanban_grant` com audiência fixa por padrão; contratos multi-target passam explicitamente a audiência vinculada.
- Preserva a separação das camadas de build da test.7 para diagnóstico preciso.
- Fonte: `portal-governanca@58f9fa2d2e8e08d04a1cb6943494585a8f20ae7c`.

# 0.1.0-test.7
- Separa compilação e cada suíte em camadas Docker distintas para identificar precisamente qualquer falha de qualificação ARM64.
- Mantém os contratos multi-target, o binding legado #21 e os testes sintéticos da test.6.
- Fonte: `portal-governanca@e145d7d383c2cd4d64670ed7e71f39a8ce0c501d`.

# 0.1.0-test.6
- Atualiza a candidata QA para `portal-governanca@e145d7d383c2cd4d64670ed7e71f39a8ce0c501d`.
- Adiciona qualificação sintética de contratos de grant multi-target, isolamento #21/G6, leitura por contract ID e aplicação do gate de risco por contrato.
- Preserva o binding legado #21; nenhum grant real, PAT ou serviço operacional é utilizado.
- Executa os novos testes durante o build ARM64; mantém `boot: manual`, sem Ingress, portas ou credenciais reais.

# 0.1.0-test.5
- Atualiza a candidata QA para `portal-governanca@b30f20d5f67ad53cdfe90c0f1128c3309b06caa7`.
- Qualifica administração de perfis externos protegida por mTLS e consumidor sintético genérico no núcleo universal.
- Mantém execução descartável no build, `boot: manual`, sem Ingress, portas ou credenciais reais.

# 0.1.0-test.4
- Qualifica os certificados sintéticos com validação TLS estrita.

# 0.1.0-test.3
- Qualifica administração segregada, retorno do listener, perfis e consumo mTLS com dados sintéticos.

# 0.1.0-test.2
- Normaliza envelope data de tabelas no namespace conforme API 2.7.x; requalificação.

# 0.1.0-test.1
- Qualificação descartável por contingência do Supervisor, somente build/testes sintéticos.
