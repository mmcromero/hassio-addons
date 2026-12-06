# Fábrica de Ideias - OpenBao
**Candidata:** 0.1.0-test.38. Backend de segredos técnicos para o Portal, executado em Raspberry Pi / Home Assistant ARM64. Sem portas publicadas, acesso Supervisor, Docker API ou volumes compartilhados. O serviço persistente usa TLS local; bootstrap e unseal permanecem operações administrativas explícitas.

## Correção do endpoint de desbloqueio (test.34)

- O endpoint `/unseal` valida origem, identidade owner e CSRF uma única vez; evita consumir o nonce antes da segunda validação.
- A operação continua sem ler o token root, criar identidades do piloto #21 ou autorizar o piloto.

## Pareamento mTLS guiado (test.36)

1. **Etapa 1 — OpenBao confiar na Central:** a Central já deve ter gerado sua identidade. Cole somente o certificado público da Central no OpenBao e clique em **Cadastrar e confiar certificado da Central**. O OpenBao valida e grava o certificado; após sucesso, a tela recarrega sozinha, mostra o fingerprint da Central e remove o formulário para evitar novo envio.
2. **Etapa 2 — Central confiar no OpenBao:** copie o certificado público do servidor OpenBao exibido após a Etapa 1. Na Central, cole-o no campo de certificado do servidor e clique em **Configurar conexão mTLS**.
3. A mensagem **Identidade da Central cadastrada e validada** confirma o cadastro do certificado no OpenBao; ela não afirma que a conexão entre os dois add-ons já foi testada. A conexão só estará concluída após a Central configurar o servidor e comprovar a comunicação mTLS.
4. O link **Atualizar estado do cofre** apenas recarrega a página. Não remove certificados já cadastrados. Em caso de resposta interrompida, atualize o estado antes de repetir o envio.
5. O cofre pode permanecer selado durante o pareamento. Não use **Desbloquear cofre** para concluir estas duas etapas.

## Correção das asserções do painel mTLS (test.38)

- Os testes distinguem os elementos HTML efetivamente renderizados das referências JavaScript usadas para registrar handlers. A ausência do formulário na etapa 2 é verificada pelo elemento `<form id="central-identity-form"`, não pela string presente no script.

## Desbloqueio independente do namespace mTLS (test.37)

- O endpoint `/unseal` exige sessão administrativa autenticada pelo Home Assistant Ingress, origem same-origin, CSRF válido e o arquivo original de recuperação.
- A validação criptográfica do arquivo comprova a posse da identidade de recuperação. O desbloqueio não depende da existência ou do principal registrado no namespace mTLS de administração.
- O pareamento mTLS e o intake de credenciais continuam sujeitos às próprias verificações de identidade e autorização; nenhum gate de consumidores ou do piloto #21 foi alterado.

## Pareamento mTLS e desbloqueio sem piloto #21 (test.33)


- O painel owner-only permite cadastrar o certificado público da Central mesmo quando o OpenBao está selado ou antes de concluir o bootstrap sintético do piloto #21. A operação valida e grava somente o certificado público; não chama o Vault, não desbloqueia o cofre e não concede grants.
- O botão **Desbloquear cofre** usa a operação separada `unseal_only`: valida o arquivo original, lê somente a share Shamir do envelope de custódia e desbloqueia o OpenBao. Não decripta o token root, não cria identidades do piloto #21, não executa bootstrap e não revoga tokens.
- A retomada do bootstrap do piloto #21 permanece separada e não é iniciada pelo botão de desbloqueio. A autorização do piloto continua exigindo sua própria ação explícita.
- O painel de identidade mTLS é apresentado somente à mesma identidade owner do Home Assistant que preparou a administração. O certificado público do servidor OpenBao e o certificado público da Central são trocados sem copiar chaves privadas.

## Intake manual owner-only (Issue #19)

- O Portal permite ao proprietário cadastrar tokens, API keys, PATs, senhas técnicas e valores identificadores de uma linha.
- Cada registro usa KV v2 em caminho exato e identidade de intake com permissão somente de escrita; CAS=0 impede sobrescrita silenciosa.
- O catálogo do Portal guarda somente metadados, referência e versão. O valor não volta na resposta, não é listado e não aparece em logs.
- Não é criada identidade consumidora nem mecanismo de distribuição automática pelo intake manual.
- O intake exige namespace preparado e OpenBao inicializado/deslacrado. O `DirectRiskGate` permanece aplicado às operações de consumidores/grants, mas não bloqueia o cadastro manual do proprietário.
- A preparação única da administração owner-only usa `OwnerAdminPreflight`: aceita `SWAP_DETECTED` somente com amostra atual e incidente registrado. O `OwnerPilotGate` do piloto #21 e o `DirectRiskGate` dos consumidores continuam estritos.
- O intake owner-only compartilha o listener mTLS administrativo já ativo (18447), pela rota `/v1/external-profiles`; não exige segunda porta.
- O Portal mantém seu certificado e fingerprint atuais. A Central de Credenciais usa identidade mTLS própria, gerada e guardada no volume da Central; somente o certificado público é cadastrado no painel owner-only do OpenBao.
- A confiança adicional é recarregada no mesmo listener. A identidade Central pode executar apenas `inventory_list`, `inventory_register` e `inventory_store`; grants, credenciais e administração de perfis de consumidores continuam restritos ao Portal.
- O pareamento também exige que a Central fixe o certificado público do servidor OpenBao e valide o hostname interno. Nenhuma chave privada é copiada entre add-ons.
- O monitor de memória/swap continua ativo. Swap detectado é aviso de risco residual aceito pelo proprietário para o cadastro manual; não é apresentado como proteção inexistente nem como bloqueio absoluto.
- Valores multilinha (como chaves privadas PEM), root token e material de recuperação do próprio OpenBao não fazem parte desta primeira entrega.

## Qualificação e segurança

Candidata 0.1.0-test.14 (núcleo e QA test.3 preservados) para a Entrega 3 da Issue #12 do Portal. Não utilizar credenciais reais. Raspberry Pi / HA ARM64 exclusivamente. Sem Ingress, portas publicadas, acesso Supervisor, docker API ou volumes compartilhados. O servidor persistente inicia em loopback TLS e não é inicializado automaticamente.

O script de qualificação cria dois Rafts isolados sob um diretório temporário exclusivo no volume do add-on. Usa Shamir 2/3, valores sintéticos aleatórios, TLS verificado, KV v2 CAS, AppRoles individuais, ACLs de escrita/leitura, TTL, renovação, revogação, audit HMAC e snapshot/restauração em outro Raft. As chaves e tokens da QA ficam em memória; nenhuma saída de API é impressa. O resultado PASS só é emitido após os testes. Se falhar, o serviço persistente não inicia. A cópia do snapshot usada na QA permanece em RAM e não comprova backup Google Drive.

## Bootstrap e operação
O servidor de serviço usa /data/openbao/service/raft e certificado próprio local. Não há endpoint de inicialização na rede interna. O operador, em sessão administrativa local autorizada, deve usar o CLI dentro do contêiner: BAO_ADDR=https://localhost:8200 BAO_CACERT=/data/openbao/tls/cert.pem. Nunca usar TLS skip verify. Inicialização Shamir com shares guardadas separadamente e root token de bootstrap protegido por PGP ou entrada interativa fora de logs, histórico, Git e chat. Não executar automaticamente no serviço candidato. Auditoria HMAC declarada no HCL (sem permitir criação via API). Após inicializar, confirmar auditoria ativa, habilitar KV v2 CAS e AppRoles restritos; criar acesso administrativo específico e revogar token root. A abertura do listener somente na rede interna requer revisão do procedimento, SAN e distribuição autenticada do certificado, sem rota WAN. Não guardar shares junto dos dados. Reinícios requerem unseal manual; auto-unseal não aprovado.

A QA não qualifica recuperação off-host, Google Drive, custódia do operador, operação após reinício do add-on ou comunicação entre add-ons. Raft de nó único não oferece HA. A desativação de mlock para Raft mantém risco residual de memória/swap, monitorado e explicitado no painel. Certificado de 30 dias exclusivo da candidata; definir renovação confiável antes de abrir acesso interno adicional. A taxa inicial de 100 req/s é uma hipótese sintética, não dimensionamento definitivo. A QA continua usando somente dados sintéticos; credenciais reais só entram pelo intake manual owner-only descrito acima, após build e homologação. Não ativar acesso externo nem alterar outros add-ons.

Fontes: https://openbao.org/docs/concepts/seal/ ; https://openbao.org/docs/auth/approle/ ; https://openbao.org/docs/commands/operator/raft/ ; https://openbao.org/docs/audit/ ; https://openbao.org/docs/api/system/rate-limit-quotas/ .

## Monitoramento e snapshot (test.4)
Monitor lê somente cgroup v2 do próprio contêiner e VmSwap do processo Bao a cada 15 s; heartbeat 300 s; log OPENBAO_MEMORY, estado e incidente persistente em /data/openbao. PSI/thresholds iniciais: some >=10% ou full >=5% em 10s; não previne swap nem prova ausência histórica. Nenhuma mudança no host. Utilitário snapshot_backup.py requer TLS verificado, token de curta duração restrito a leitura de snapshot, certificado público RSA de destinatário e diretório privado. Cifra snapshot em CMS AES-256-GCM/RSA-OAEP SHA-256, publica arquivo e manifesto atômicos; sem credenciais em opções/argv, sem retenção destrutiva, sem auto-restore. Saída local não é backup externo: transporte verificado e rotina agendada dependem da custódia e integração autorizada. Acesso administrativo local seguro ainda pendente. Ver ADR e runbook da Issue #12.

## Provisionamento universal (test.5)
Módulo provision.py usa KV v2 com CAS, credencial temporária de 32 bytes, recibos sem bearer, leitura por identidade de consumidor e destruição após confirmação de revogação no destino. Adaptador n8n exige API de gestão autorizada sobre HTTPS validado e consulta schema; não imprime valor. Adaptador DEV.97 entrega somente hash/escopo/validade. Não há endpoint público nem entrega real habilitada; prova test.5 usa Raft isolado e adaptadores simulados. Contrato: docs/especificacoes/PORTAL-CREDENTIAL-PROVISION-001.md.

## Preparação sintética do canal de credenciais

`credential_qa_prepare` é opt-in, desativado por padrão. Gera identidades descartáveis no volume exclusivo de QA. Aceita somente o certificado público do cliente Portal e SHA-256 nas opções `credential_qa_peer_cert` e `credential_qa_peer_sha`. O listener interno de teste 18446, sem publicação no host, responde apenas ao nonce autenticado por mTLS. Não expõe bootstrap, dados ou administração. A sondagem HTTPS direta do n8n não usa chave nem segue redirects; resposta 401/403 não prova identidade da API ou escopos. A preparação não habilita emissão, backup, grants ou uso real. Desativar e reiniciar encerra o listener.

### Preparar leitura dos dois tokens existentes pela Central Kanban

O painel protegido do proprietário permite preparar, sem autorizar, os vínculos dos registros GitHub `Central-Kanban-Repo-Read` e `Central-Kanban-Projects` já armazenados no inventário. A sessão, o CSRF e os preflights existentes continuam obrigatórios. Usar IDs opacos, a validade de cada token registrada na Central e o fingerprint do certificado público próprio da Central Kanban, aceito pelo listener mTLS existente. Não use o certificado do proprietário, da Central de Credenciais, do Portal ou da fixture G6. Não forneça tokens, chaves privadas ou valores secretos no painel.

A preparação lê apenas estado/metadados no caminho exato dos registros e cria somente os papéis de consumo com ACL de leitura individual. Não altera a identidade de entrada, os valores KV ou a autorização existente; nova preparação idêntica é idempotente. Os escopos de entrega `kanban-repository-read` e `kanban-projects-read` classificam o uso no gateway; não modificam escopos dos PATs no GitHub. A audiência é `central-kanban-read`. O fluxo de administração mTLS da Central de Credenciais não ganha permissão para preparar ou autorizar este vínculo.

Com autorização operacional separada, qualificar o par e a identidade no listener interno, preparar o `binding.json` privado do consumidor para um único quadro/repositório autorizado e liberar somente os dois perfis necessários. A autorização permanece por perfil e conforme os gates e a validade existentes. Para interromper o uso, suspender ambos os perfis pelo fluxo existente; preservar o inventário e não apagar o valor. Sem reenviar PAT, criar listener, reutilizar fixture G6 ou alterar a política de risco.

**Modo pessoal opcional** (`kanban_personal_read_enabled`, padrão desativado): só os dois perfis de inventário da audiência `central-kanban-read`, com a identidade vinculada, podem usar o preflight proporcional de memória. Uma amostra atual e consistente com incidente registrado pode indicar swap, que passa a ser aviso para esse uso. Cofre selado, amostra ausente/atrasada ou inconsistência continuam bloqueando; a autorização pelo proprietário, a validade, a suspensão, o mTLS e a ACL exata continuam obrigatórios. Valores em memória ainda podem ir para o disco quando há swap. A rota geral, o piloto #21, G6, automações e outras credenciais não ganham essa opção. O painel permite suspender o vínculo mesmo quando não é possível liberar leitura.
