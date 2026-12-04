# OpenBao QA Ingresso — CREDENTIAL-FINAL-CLOSE-001 / P1 universal

Fonte fixa `mmcromero/portal-governanca@b30f20d5f67ad53cdfe90c0f1128c3309b06caa7`. Matriz e procedimento na Issue #12. O Supervisor fabrica a candidata de teste ARM64. Gates obrigatórios exercitam OpenBao real com material sintético e armazenamentos temporários, incluindo revogação, resposta ambígua, segregação e mTLS.

O manifesto deste add-on conserva a inicialização manual, sem Ingress, portas, permissões adicionais ou volumes compartilhados. O entrypoint instalado é `/bin/true`. A fábrica não ativa nenhum serviço nem usa arquivo de recuperação ou credencial do proprietário. A candidata `0.1.0-test.5` verifica também onboarding de perfis externos e consumidor sintético genérico; os testes não ativam serviços reais.

O gate do Dockerfile comprova a fabricação da QA. A operação do piloto e o Ingress real permanecem provas próprias do procedimento.
