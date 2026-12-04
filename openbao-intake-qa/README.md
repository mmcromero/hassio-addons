# OpenBao QA Ingresso — CREDENTIAL-FINAL-CLOSE-001 / P1 universal

Fonte fixa `mmcromero/portal-governanca@2ccd62d94de4a19d872b7b8ab17a7415fdefd4f9`. Matriz e procedimento na Issue #12. O Supervisor fabrica a candidata de teste ARM64. Gates obrigatórios exercitam OpenBao real com material sintético e armazenamentos temporários, incluindo revogação, resposta ambígua, segregação e mTLS.

A candidata `0.1.0-test.11` acrescenta ensaios de contratos independentes, isolamento de grants #21/G6, leitura administrativa filtrada por contract ID e separação dos gates de risco. O binding legado #21 é preservado. Os testes usam dados sintéticos e não criam grants reais nem acessam PATs.

O manifesto deste add-on conserva inicialização manual, sem Ingress, portas, permissões adicionais ou volumes compartilhados. O entrypoint instalado é `/bin/true`. A fabricação executa os testes no build e não ativa serviço operacional. A QA permanece descartável; a operação do piloto e o Ingress real continuam provas próprias do procedimento.

A versão test.7 mantém a candidata test.6 e separa cada suíte em uma camada Docker para que o Supervisor identifique o comando exato em caso de falha.

A test.8 restaura a API de escopo sem argumentos do piloto legado e mantém a audiência original como padrão seguro; targets adicionais passam a audiência explicitamente no binding.

A test.9 restaura a validação estrita do projeto legado #21 e adiciona teste para rejeitar project_id divergente.

A test.10 força a invalidação do cache de build por versão e executa um preflight explícito do pin legado #21 antes das suítes.

A test.11 preserva os dois contratos legados #21: n8n usa `fixture-21` e Portal Direct usa `poc-kanban-mcp-001`; ambos têm teste de rejeição de projeto divergente.
