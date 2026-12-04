# OpenBao QA Ingresso — CREDENTIAL-FINAL-CLOSE-001

Fonte fixa `mmcromero/portal-governanca@32219e68b56f2c25ae8d113d8354a5511ff33a52`. Matriz e procedimento na Issue #12. O Supervisor fabrica a candidata de teste ARM64. Gates obrigatórios exercitam OpenBao real com material sintético e armazenamentos temporários, incluindo revogação, resposta ambígua, segregação e mTLS.

O manifesto deste add-on conserva a inicialização manual, sem Ingress, portas, permissões adicionais ou volumes compartilhados. O entrypoint instalado é `/bin/true`. A fábrica não ativa nenhum serviço nem usa arquivo de recuperação ou credencial do proprietário.

O gate do Dockerfile comprova a fabricação da QA. A operação do piloto e o Ingress real permanecem provas próprias do procedimento.
