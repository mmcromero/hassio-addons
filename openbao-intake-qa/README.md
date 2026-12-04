# OpenBao QA Ingresso — CREDENTIAL-FINAL-CLOSE-001 / P1 universal

Fonte fixa `mmcromero/portal-governanca@e145d7d383c2cd4d64670ed7e71f39a8ce0c501d`. Matriz e procedimento na Issue #12. O Supervisor fabrica a candidata de teste ARM64. Gates obrigatórios exercitam OpenBao real com material sintético e armazenamentos temporários, incluindo revogação, resposta ambígua, segregação e mTLS.

A candidata `0.1.0-test.7` acrescenta ensaios de contratos independentes, isolamento de grants #21/G6, leitura administrativa filtrada por contract ID e separação dos gates de risco. O binding legado #21 é preservado. Os testes usam dados sintéticos e não criam grants reais nem acessam PATs.

O manifesto deste add-on conserva inicialização manual, sem Ingress, portas, permissões adicionais ou volumes compartilhados. O entrypoint instalado é `/bin/true`. A fabricação executa os testes no build e não ativa serviço operacional. A QA permanece descartável; a operação do piloto e o Ingress real continuam provas próprias do procedimento.

A versão test.7 mantém a candidata test.6 e separa cada suíte em uma camada Docker para que o Supervisor identifique o comando exato em caso de falha.
