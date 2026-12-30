# 0.1.0-test.55
- Lista administrativa de credenciais compartilhadas inclui identificador opaco da origem somente quando há vínculo, com capacidade explícita de mapeamento. Nenhum segredo, grant ou comportamento de autenticação é alterado.

# 0.1.0-test.52
- No consumo de credenciais compartilhadas, swap ativo com medição válida passa a ser aviso auditável para qualquer app autorizado. Cadastro de vínculos, verificações TLS e políticas de consumo legado permanecem intactos.

# 0.1.0-test.51
- Confirma migração com Raft após resposta lenta e não repete o envio da chave por tentativa.

# 0.1.0-test.50
- Desbloqueio automático nativo opcional após migração pelo arquivo existente. Sem alterar inventário, tokens ou consumidores.

# 0.1.0-test.49
- Para credenciais compartilhadas, opção explícita de verificar a memória atual e conservar incidentes antigos no histórico. Swap ativo, medição vencida e erros continuam bloqueando. O modo padrão e os vínculos antigos não mudam.

# 0.1.0-test.48
- Compartilha uma credencial do inventário sem copiar o valor; o app autorizado lê a mesma versão no cofre.

# 0.1.0-test.47
- O botão Abrir OpenBao por HTTPS abre a tela do cofre na aba atual.

# 0.1.0-test.46
- Em acesso sem HTTPS, apresenta apenas a orientação de conexão segura e um link direto configurável para o painel. O formulário continua disponível em HTTPS, sem mudança na recuperação ou nas permissões.
- No teste mTLS, trata o reset durante a recusa como erro de transporte esperado e confirma que o cliente autorizado continua operacional.

# 0.1.0-test.44
- Implementa registro versionado compartilhado, vínculo por identidade TLS de cada consumidor e rotação com controle de versão. Os contratos atuais permanecem intactos.

# 0.1.0-test.43
- No modo só cofre, mantém estado e recuperação na tela principal, com preparo e certificados na seção recolhida Configuração do cofre. O modo não reintroduz abas administrativas de consumidores quando falta configurar a Central.

# 0.1.0-test.42
- Permite à Central listar, preparar, guardar, autorizar e suspender vínculos pelo canal administrativo autenticado, sem editar os perfis existentes. Adiciona modo de painel apenas para o cofre, desligado por padrão até a homologação da Central.

# 0.1.0-test.41
- Informa o estado do cofre na consulta autenticada do inventário, sem alterar permissões ou a lógica de armazenamento.

# 0.1.0-test.40
- Reorganiza o painel do cofre em Cofre, Kanban, Central de Credenciais e, quando disponível, Avançado. Tira os rótulos e atalhos de piloto da interface operacional, sem alterar as rotas e políticas existentes.
- Atualiza o estado e preserva por até dez minutos, na mesma aba, somente o código e o horário da última tentativa de desbloqueio. O arquivo e o conteúdo da resposta não são persistidos.
- Mostra autorizações antes do formulário de configuração do Kanban e recolhe os detalhes dos certificados da Central.

# 0.1.0-test.39
- Prepara vínculo dos dois PATs já guardados ao consumidor de leitura do Kanban. Modo pessoal opcional e desligado por padrão: swap vira aviso apenas para esse vínculo. Preserva desbloqueio manual, inventário, demais autorizações e piloto #21.

# 0.1.0-test.38
- Corrige as asserções do teste mTLS para verificar a presença/ausência do formulário HTML real, sem confundir o identificador usado pelo JavaScript com um elemento renderizado.

# 0.1.0-test.37
- Desacopla o desbloqueio do namespace mTLS: mantém autenticação administrativa Ingress, origem same-origin, CSRF e prova criptográfica pelo arquivo de recuperação, sem exigir que o principal da sessão coincida com o proprietário do namespace.
- Corrige a regressão do teste de pareamento para verificar a presença do elemento HTML real, e não apenas a referência JavaScript ao botão.

# 0.1.0-test.36
- Ajusta a confirmação de cadastro para usar a mesma capitalização do status validado.
- Mantém o teste do pareamento mTLS com o cofre selado e separa a regressão HTTP de desbloqueio em um teste próprio, sem misturar as duas etapas.

# 0.1.0-test.35
- Transforma o pareamento mTLS em duas etapas explícitas: cadastro do certificado da Central e configuração da Central com o certificado público do servidor OpenBao.
- Após o cadastro, valida novamente o certificado persistido, exibe seu fingerprint, remove o formulário vazio e avança automaticamente para a etapa seguinte.
- Mantém o botão de cópia do certificado do servidor funcional após a remoção do formulário; erros HTTP mostram a mensagem específica e não apagam o campo digitado.
- Renomeia a atualização manual para “Atualizar estado do cofre” e esclarece que ela não remove certificados cadastrados.
- Acrescenta testes de renderização, transição de estado, cópia do certificado e fluxo integrado owner-only.

# 0.1.0-test.34
- Corrige a validação CSRF duplicada no endpoint owner-only `/unseal`; a operação valida origem, proprietário e token uma única vez antes de chamar `unseal_only`.
- Mantém o desbloqueio separado do bootstrap e da autorização do piloto #21.

# 0.1.0-test.33
- Separa o desbloqueio manual do bootstrap sintético: `unseal_only` usa somente a share Shamir e não abre o token root, não cria identidades do piloto #21 nem autoriza o piloto.
- Disponibiliza o cadastro owner-only do certificado público da Central mesmo com o cofre selado, sem depender de readiness ativa do Vault.
- Acrescenta regressões reais de cerimônia, Ingress, identidade owner, cadastro mTLS e separação do bootstrap.

# 0.1.0-test.32
- Valida identidade da Central antes de carregar um contexto TLS aditivo. Falha ou remoção dessa confiança preserva o listener com a confiança do Portal.
- Verifica CN exato, propósito TLS e validade na inscrição e recarga. Limita o valor do inventário em bytes UTF-8.
- Qualifica o cliente da Central contra OpenBao descartável com perda de recibo após commit, reconciliação e leitura posterior, sem repetir a gravação.

# 0.1.0-test.31
- Adiciona identidade mTLS própria da Central de Credenciais ao mesmo listener administrativo (18447), sem copiar a chave privada do Portal.
- O painel owner-only aceita somente o certificado público da Central, valida CN, clientAuth, validade, fingerprint e grava confiança aditiva no volume privado.
- A rota owner-inventory aceita Portal e Central; a Central fica limitada a inventory_list/register/store. Grants, credenciais e operações de perfis de consumidores continuam restritos ao fingerprint do Portal.
- O listener recarrega a confiança adicional sem trocar o certificado, fingerprint ou listener existentes. Inclui testes de pareamento, confiança dinâmica e isolamento de rotas.

- Integra o intake owner-only à conexão mTLS administrativa já existente do Portal; remove a dependência de uma segunda porta e de uma segunda configuração de certificados.
- Acrescenta teste integrado real para as rotas administrativas e o inventário owner-only no mesmo listener, incluindo gravação sintética KV v2 e proteção contra repetição.

# 0.1.0-test.29
- Remove o formulário legado duplicado da preparação owner-only; o painel passa a exibir uma única ação e um único campo de arquivo.
- Acrescenta asserções de regressão para impedir botões/IDs duplicados no painel.

# 0.1.0-test.28
- Mantém o fallback do painel para integrações de teste cujo preflight simulado não retorna classificação; somente o OwnerAdminPreflight válido ativa o fluxo manual independente do piloto.
- Preserva a separação owner-only/piloto #21 e mantém fail-closed quando o preflight não fornece estado válido.

# 0.1.0-test.27
- Corrige o painel de recuperação para preparar a administração manual owner-only sem depender da autorização estrita do piloto #21.
- Usa o preflight proporcional do cadastro manual: SWAP_DETECTED com amostra atual e incidente registrado gera aviso, não bloqueio.
- Mantém OwnerPilotGate e DirectRiskGate dos consumidores inalterados; adiciona teste de regressão do formulário e endpoint protegido.

# 0.1.0-test.26
- Corrige leitura opcional do recibo `memory-incident.json` no OwnerAdminPreflight; `private_read` não possui parâmetro `optional`.
- Mantém aceitação de swap detectado somente com monitor atual e recibo consistente; gates de consumidores permanecem estritos.
- Corrige falha detectada pelo build Supervisor de test.25 antes da criação da imagem.

# 0.1.0-test.25
- Separa o preflight da preparação única da administração owner-only do gate estrito do piloto #21.
- Permite concluir a configuração owner-only com SWAP_DETECTED quando a amostra do monitor está fresca e consistente; mantém o aviso de risco residual.
- OwnerPilotGate e DirectRiskGate de consumidores permanecem inalterados e continuam bloqueando grants/consumo quando aplicável.
- Inclui testes para swap aceito, monitor stale/indisponível e recibo de incidente inconsistente.

# 0.1.0-test.24
- Issue #19: separa o intake manual owner-only do DirectRiskGate de grants/consumidores.
- Habilita gravação manual quando namespace está preparado e sys/health confirma OpenBao inicializado/deslacrado; SWAP_DETECTED permanece como aviso visível, não bloqueio do intake.
- Preserva identidade write-only por caminho KV v2 exato, CAS=0, mTLS e recibos sanitizados.
- Inclui testes de intake owner-only com swap detectado e bloqueio operacional quando o OpenBao está selado.

# 0.1.0-test.23
- Corrige substituição de marcador CSRF no JavaScript do painel administrativo. Teste do HTML renderizado executa o script em Node, verifica HTTPS e cabeçalho CSRF. Sem alteração de armazenamento, identidade ou política de memória.

# 0.1.0-test.14
- Entrega 3: preparação opt-in de identidade sintética, prova de canal mTLS exclusivamente nonce e diagnóstico HTTPS n8n sem credenciais. Sem bootstrap, emissão ou backup real.

# 0.1.0-test.13
- Issue #12: candidata ARM64 definitiva da Entrega 2, com lifecycle de credenciais, administração mTLS, bootstrap controlado e agendador snapshot-only qualificados em laboratório. Serviço persistente permanece fechado com opt-ins desativados; nenhum bootstrap real. Conserva recibos QA anteriores e correção de espera do restore assíncrono.

# 0.1.0-test.5
- Núcleo reutilizável de emissão, hash, escopo, TTL, ACL e destruição de versão em KV v2; prova dirigida em Raft sintético real. Adaptadores DEV.97 e n8n (prova simulada, não ativados).

# 0.1.0-test.4
- Monitoramento próprio de swap/PSI/OOM com registro persistente de incidente, sem privilégios extras ou alterações de host. Preserva QA test.3.
- Utilitário de snapshot cifrado, acionado pelo operador; transporte externo/custódia ainda não ativados.

# 0.1.0-test.3
- Corrige falha HTTP 400 de auditoria da test.2: configura dispositivo local declarativo no HCL, mantém criação via API desabilitada, verifica dispositivo e caminho após unseal. Mesma base OpenBao 2.7.3 e proteções.
- test.2: ARM64, TLS e Shamir aprovados no Raspberry Pi; falha fechada antes do serviço persistente.

# 0.1.0-test.2
- Usa GHCR oficial com o mesmo digest ARM64 após timeout TLS no Docker Hub; sem alteração funcional.

# 0.1.0-test.1
- Primeira candidata ARM64 OpenBao 2.7.3; base oficial pinada pelo digest do manifest ARM64.
- Serviço persistente selado/não inicializado; TLS loopback; QA sintética isolada com fail closed.
- Sem credenciais reais, rede pública ou dependência de serviço na Forja.
