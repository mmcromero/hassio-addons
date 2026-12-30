# Consumo integrado de credenciais

Esta integração implementa a [decisão do proprietário de 29/12/2026](https://github.com/mmcromero/central-de-credenciais/blob/main/docs/DECISAO-CONSUMO-CREDENCIAIS-2026-12-29.md). O [checkpoint da Issue #19](https://github.com/mmcromero/portal-governanca/blob/desenvolvimento/docs/CONTINUIDADE-CREDENTIAL-INVENTORY-001.md) registra a homologação e a próxima etapa operacional.

## Contratos reaproveitados

| Frente | Capacidade |
| --- | --- |
| Cadastro | Formulário em Ingress admin com validação de origem, principal do proprietário e gates distintos. KV v2 com CAS no OpenBao. Catálogo local com metadados e auditoria encadeada. |
| Vínculo e uso | `shared_link` associa o cadastro existente a um nome por serviço e escopo. `shared_grant` autoriza o certificado do aplicativo. O cliente existente `clients/shared-credential.mjs` busca a versão atual diretamente por mTLS. |
| Rotação e revogação | `shared_rotate` usa a versão esperada e mantém o mesmo vínculo. `shared_revoke` bloqueia novas leituras pelo aplicativo. O provedor controla a validade de valores já utilizados. |
| Perfis e leases legados | A Issue #12 documenta grants por contrato, renovação, suspensão, revogação e auditoria dos fluxos legados. O novo fluxo usa versão atual a cada operação e os grants de aplicativo existentes. |
| Orquestração e auditoria | O MCP Universal autentica a identidade existente. A Central cruza o grant de aplicativo com a permissão de uso por identidade e finalidade. Um recibo durável precede a chamada mTLS ao destino. O destino registra o identificador antes de ler e usar o segredo. |

O app de destino incorpora `clients/credential-consumer.mjs` no processo que precisa da credencial. O comando da Central envia somente alias, aplicativo, finalidade, ID e prazo. O destino recebe o valor pelo listener de consumo existente do OpenBao e entrega ao callback cadastrado para aquela finalidade. O retorno contém somente o estado da execução. O pacote legado de transferência one-shot e seus recibos continuam como referência histórica.

## Pedir, aprovar e usar

1. O agente envia o pedido completo com `credenciais.credential_prepare` e o campo `access` ([passo a passo](../AGENTS.md#pedir-uma-credencial-ao-marco)). Preparar não cria vínculo nem permissão.
2. O proprietário abre a Central. Em **Pedidos dos agentes** ele vê a credencial, o aplicativo, os agentes e a finalidade, digita o valor quando necessário e clica em **Salvar e liberar**. A Central guarda o valor, vincula, autoriza o certificado do aplicativo e registra a permissão de cada agente, nessa ordem. Se o cofre falhar no meio, o pedido continua na tela e o mesmo clique retoma do ponto em que parou.
3. O que é aprovado é o que foi mostrado: se o pedido mudar depois que a página abriu, a Central recusa e mostra a versão nova. A impressão do certificado do aplicativo vem do provisionamento da Central; o agente não a escolhe. As seções **Credenciais compartilhadas** e **Consumo por agentes** continuam disponíveis para ajuste manual. Na ficha de uma credencial armazenada, **Acessos autorizados** permite escolher Dot, Claude, Muse ou Antigravity por botão, selecionar aplicativo/finalidade e confirmar. Não digite a identidade. O pedido existente de uso não recria um vínculo cuja origem já foi confirmada pelo cofre; nomes incompatíveis são recusados sem trocar a credencial aprovada.
4. O agente chama `credenciais.credential_use` com `operationId` (UUID v4), `consumer`, `credential` e `purpose`. A identidade vem do Universal pela conexão mTLS. A Central ignora o conteúdo de respostas fora do contrato e o Universal projeta somente ID e estado.
5. Para verificar uma operação, use `credenciais.credential_use_status` com o `operationId` original. A tela **Pedidos recentes** mostra o recibo, a finalidade, a identidade e o estado. O novo ID representa uma nova operação e só deve ser usado após reconciliar um resultado ambíguo.
6. Para trocar o valor ou retirar acesso, o agente envia só `access`, com `action` igual a `rotate` ou `revoke`, e o proprietário aprova. Sem `agents`, `revoke` retira também o aplicativo. Operações já iniciadas podem terminar, e o provedor continua responsável por invalidar valores antigos.

| Estado | Interpretação |
| --- | --- |
| `confirmed` | O callback aprovado confirmou o uso. |
| `refused` | O destino recusou a operação. |
| `unconfirmed` | O envio foi registrado, mas a execução não pôde ser confirmada. O mesmo ID consulta o recibo sem reenvio. |
| `denied` | A identidade, o vínculo, o consumidor ou a finalidade não estão autorizados. |
| `unavailable` | A Central não pôde confirmar o grant no cofre antes do despacho. |
| `conflict` | O ID já está vinculado a outra finalidade, credencial ou destinatário. |
| `unknown` | Essa identidade não tem recibo para o ID consultado. |
| `busy` | Há uma tentativa recente ainda sem confirmação para aquele consumidor. |

## Provisionamento

O modo é opt-in. A entrada mTLS é separada do acesso privado de metadados e do Ingress. O aplicativo existente de destino precisa de uma finalidade explícita e um callback que retorne `true` somente após confirmar o uso. O callback deve respeitar o prazo, lidar com idempotência de efeitos externos e manter o valor em memória pelo tempo necessário à operação.

- Central e consumidor usam Node 22.13 ou posterior com SQLite nativo. Preserve o arquivo de recibos `delivery.sqlite` no volume privado da Central e o journal próprio do destino. Restaurar uma versão antiga do journal requer manter o fluxo desativado até reconciliar os pedidos.
- Provisione certificados de serviço com cadeia verificável, SAN esperado, EKU apropriada e pins de certificado. Na Central, a pasta privada `/data/central/delivery-transport` contém `central.pem` e `central-key.pem` (serverAuth/clientAuth), `gateway.pem` (certificado cliente do Universal) e `<consumidor>.pem` (certificado servidor do destino). Use folhas autoassinadas dedicadas, cada uma confiada somente pelos pares esperados, e arquivos regulares 0600 do usuário do app. A identidade administrativa do OpenBao continua separada.
- `<consumidor>.vault.pem` é o certificado público que o aplicativo apresenta ao OpenBao. Sem ele, a Central recusa pedidos `use` para esse aplicativo.
- `consumers.json` registra uma lista de objetos com `consumer` e `origin`. A origem é o HTTPS privado do destino, sem caminho, consulta ou fragmento. O certificado esperado e o nome do endpoint são verificados na conexão. Alterar o destino ou seu certificado invalida a permissão anterior na Central até revisão pelo proprietário.
- No gateway, configure **uma rota compartilhada** de Credenciais para `https://45c28620-central-de-credenciais:18102/mcp`, com `header: mTLS`, `credential_file` (o token técnico nativo existente), `cert_file`, `key_file`, `ca_file` e `ca_sha256`. Inclua na allowlist os dois nomes novos e as operações de metadados já autorizadas. O Universal atribui a identidade autenticada ao pedido. O gateway não replica o segredo do serviço de destino.
- Ative `mcp_universal_enabled` e `credential_delivery_enabled` na Central somente após provisionar as identidades, confirmar as rotas privadas e aprovar o corte. A porta 18102 fica na rede privada do app. Mantenha a rota de metadados legada disponível durante a validação. Para voltar, desative o novo modo, restaure a rota anterior do Universal e conserve ambos os journals. Nenhum passo de rollback exige reinício ou migração do OpenBao.

## Interestelar

A aplicação na Forja real depende de aprovação do proprietário para a implantação da Central, do Universal e do adaptador no serviço de destino. Antes da janela física, confirme um caminho privado aprovado para Central → Forja e Forja → listener de consumo do OpenBao, e uma forma suportada de confiar no certificado específico sem substituir a confiança existente. Consulte a equipe da Forja e comprove que a rede atual continua sendo o caminho de gestão e recuperação.

1. Inventarie a interface que será usada e o perfil ativo, valide acesso independente por cabo ou console e preserve a configuração de rede e as rotas anteriores em backup local protegido. Defina responsável, janela e limite de tempo para rollback.
2. Qualifique o adaptador no destino com o mesmo mecanismo sintético. Alinhe a finalidade de Wi-Fi a uma operação fixa do adaptador, com alvo, interface, permissões mínimas e confirmação por conectividade. A operação deve usar a interface prevista e manter o acesso de recuperação.
3. Obtenha autorização específica para o teste na rede Interestelar. O proprietário insere o valor real pelo formulário protegido. Execute uma tentativa e confirme associação, endereço, rota, acesso de gestão e saúde dos serviços esperados antes de promover a configuração.
4. Ao perder a gestão, atingir o limite da janela ou divergir do alvo, acione o rollback a partir do canal independente. Restaure o perfil e a rota anteriores, confirme acesso e saúde e revogue a permissão de consumo preparada para a janela. Use os recibos para reconciliar tentativas ambíguas antes de repetir.

## Prova reproduzível em laboratório

Veja [o roteiro do laboratório](../poc/credential-delivery/README.md). O adaptador de ensaio valida a versão e a credencial Wi-Fi sintética sem acionar uma interface física. A observação de sucesso vale para o laboratório e para os contratos exercitados.
