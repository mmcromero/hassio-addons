# 0.1.0-dev.44 — atualização de segurança do Vite

- Vite 5.4.21 atualizado para 6.4.6 e Vitest 2.1.9 para 3.2.7, por causa da falha CVE-2026-140097 (a linha 5 do Vite não tem correção). O Vite só monta a interface; não roda no aplicativo instalado.
- Nenhuma mudança de tela, regra, dado, credencial ou permissão.

# 0.1.0-dev.43 — seleção de agente e aprovação de vínculo existente

- Botões com as quatro identidades canônicas do Universal, sem digitação de identidade e sem pré-seleção.
- Aprovação usa vínculo de origem já confirmado pelo OpenBao; não recria contrato ativo, não substitui identificadores nem amplia finalidade. Divergências de origem são recusadas com mensagem explícita. Autorização do proprietário e verificações do aplicativo permanecem obrigatórias.

# 0.1.0-dev.42 — Central organizada por tarefas

- Navegação lateral persistente: credenciais, solicitações, acessos, cofre e atividade.
- Leitura periódica compara snapshots e atualiza elementos por ID somente fora da interação; aviso de atualização sem reconstruir a página.
- Cancelamento explícito de solicitações vazias, com proteção server-side existente.
- Controle de acessos no registro com vínculo de origem confirmado, usando o mesmo fluxo de autorização do proprietário. Requer resposta de mapeamento do OpenBao para habilitar vínculos contextuais; não infere por nome.

## 0.1.0-dev.41

- Corrige o uso por agente que voltava `unavailable` quando a página da Central relia o cofre no mesmo instante. As leituras entram na mesma fila, e uma leitura barrada pela trava de outro aplicativo é repetida por até 1,5 segundo. Gravações não são repetidas.

## 0.1.0-dev.40

- Pedido completo por MCP: o agente envia credencial, aplicativo, finalidade e agentes em `credential_prepare`, e o proprietário salva o valor e libera tudo em um clique. Troca de valor e retirada de acesso usam o mesmo caminho.
- Os pedidos aparecem no topo da página. Os botões mostram que estão trabalhando e ficam bloqueados até terminar.
- O aviso de acesso por HTTP ganhou o botão **Abrir a Central por HTTPS**, com o endereço da opção `owner_https_url`.

## 0.1.0-dev.39

- Consumo integrado por finalidade com permissão do proprietário, despacho mTLS e recibo durável no MCP Universal.

## 0.1.0-dev.38 (candidata, não instalada)
- Preserva transporte legado/opções dev35, novo listener Universal privado opcional e independente, metadados sem segredos; não cria/ativa túnel novo.
- Inventário paginado/capabilities e testes de separação entre os dois transportes.

# 0.1.0-dev.35

- Permite editar e excluir pelo MCP solicitações sem segredo, excluir cadastros vazios pela interface e manter histórico de auditoria. Corrige identificação de credenciais distintas no mesmo serviço.

# 0.1.0-dev.34

- Adiciona a opção de compartilhar uma credencial já cadastrada, sem informar o valor outra vez.

# 0.1.0-dev.33

- Inclui credenciais compartilhadas por finalidade, rotação em um cadastro e autorização independente por aplicativo. Os vínculos anteriores continuam disponíveis.

# 0.1.0-dev.32

- A Central mostra um único estado do cofre. Diagnóstico técnico da conexão e do cadastro assistido ficam sob demanda; catálogo e acessos continuam na Central.

# 0.1.0-dev.31

- Reúne os acessos de aplicativos em uma única seção. Lista, prepara, autoriza e suspende vínculos consoante as permissões já existentes no cofre. Os segredos salvos não são exibidos.

# 0.1.0-dev.30

- Abre o painel do cofre no Home Assistant sem depender de pop-up do iframe do Ingress.

# 0.1.0-dev.29

- Mostra o estado do cofre na Central, oferece acesso ao OpenBao em uma aba separada quando necessário e recolhe diagnóstico e pareamento manual.

## 0.1.0-dev.28 — 07/12/2026

- Aviso responsivo de HTTPS e sessão recusada com os tokens visuais da Central, atalho de orientação textual e sem depender de JavaScript, CSS externo ou fontes remotas.
- Nenhuma mudança de segurança, permissões, inventário ou configuração do OpenBao.

## Em desenvolvimento — aviso de acesso ao Ingress (#2)

- Exibe orientação de HTTPS ou de sessão recusada sem depender do JavaScript em navegações rejeitadas pelo app. Em HTTP, a interface não carrega dados. APIs, permissões e configuração do cofre permanecem inalteradas.

## 0.1.0-dev.27 — 06/12/2026

- Cadastro e edição de credenciais em modal único e acessível (Issue #3): a página principal volta a ser só inventário — localizar e acompanhar registros. Novo, Editar, cadastro assistido e consulta abrem um único `<dialog>` nativo com as classes visuais do DS (o `ds-dialog` vendado não tem evento cancelável de solicitação de fechamento e não aplicaria a política de rascunho sujo); sem modais empilhados e sem formulário longo atrás do inventário. Configuração do cofre e histórico preservados.
- No modal: uma coluna no celular; metadados pré-preenchidos em resumo compacto; opcionais em "Mais detalhes", sem esconder obrigatórios; cadastro assistido destaca o próximo passo, o botão oficial de gerar a credencial e onde colar o valor; aviso classic ANTES do link do fornecedor (permissões selecionadas manualmente lá). Campo secreto nunca vem preenchido nem é recuperado ao editar.
- Ação principal da linha segue o estado do cofre: sem segredo → "Gerar e cadastrar"; armazenado → "Consultar" (somente leitura); gravação não confirmada → "Verificar status", sem tratar como vazio. Feedback da ação aparece junto à linha (live region educada, com atraso de 400 ms); sucesso só após confirmação real.
- Foco entra no título do diálogo e volta ao acionador ao fechar; X/Escape/Cancelar seguem a mesma política; alterações não salvas pedem confirmação contextual dentro do próprio diálogo (sem diálogo empilhado, sem `confirm()`); erro inline + resumo + foco no primeiro inválido; diálogo permanece aberto com os dados preservados quando o pedido falha (o segredo digitado não é preservado e o aviso informa); submit duplicado bloqueado. Somente o corpo do modal rola; Cancelar/Salvar fixos no rodapé, com área segura do Android; sem overflow horizontal em 320 px.
- Validade: campo opcional "Prazo em dias" (1–366) converte para a data aceita e mostra a data resultante antes de salvar; `expiresAt` continua sendo o valor enviado — regra de validade e contrato de persistência inalterados.
- Testes: 22 novos em `tests/credential-modal-ux.test.mjs` (renderização por string + jornada real com happy-dom: abrir/fechar, validação, salvar com feedback na linha e retorno de foco, confirmação de descarte, assistido, verificar status, bloqueio de duplo envio, cofre indisponível, segredo não pré-preenchido). Total: 164 testes passando; build local OK.
- Limites de validação: sem navegador real neste ambiente — larguras verificadas via regras de CSS + testes de DOM, sem capturas antes/depois e sem teste de teclado Android; sem teste de leitor de tela; validação no Forja sujeita às mesmas falhas pré-existentes de `EAFNOSUPPORT` (o estágio de build não roda lá); homologação real após instalação segue pendente.

## 0.1.0-dev.26 — 06/12/2026

- Correção determinística final da terceira revisão independente do ChatGPT (CREDENTIAL-ISSUANCE-001, residual P1): escopos e permissões passam a seguir gramática ancorada positiva — somente uma declaração positiva completa conta como concessão. Classic: a frase inteira que contém "scopes" precisa corresponder exatamente a "Somente os scopes repo e project" (ou às combinações explicitamente suportadas: somente repo, somente project, ambos em qualquer ordem); qualquer outra expressão ("Scopes a evitar: repo e project", "Scopes a avaliar: repo e project", parciais, negações) vira orientação manual, sem inferência e sem lista de negações. Fine-grained igualmente: somente cláusulas completas "Permissão: read-only" e a cláusula inequívoca "All repositories" contam. README corrigido: a URL exibida é sempre a canônica derivada; override apenas validado e ignorado com fallback canônico.
- Testes focais: os dois textos ambíguos da terceira revisão, declarações positivas ancoradas aceitas (ambos, cada singleton, ambas as ordens), duplicata e demais expressões para manual, cláusulas Fine-grained com texto ao redor, e regressão dos dois PATs Kanban.

## 0.1.0-dev.25 — 06/12/2026

- Correção final da segunda revisão independente do ChatGPT (CREDENTIAL-ISSUANCE-001, casos residuais P1/P2): a URL de emissão exibida é sempre a canônica derivada dos dados autorizados do registro; override válido é apenas validado e depois ignorado com fallback canônico — um subconjunto (ex.: só `contents=read` diante de derivada com conta e validade) nunca é retornado. Os passos exibidos são sempre os canônicos; passos livres nunca substituem a orientação autorizada.
- Parser Classic conservador (gramática fechada): somente declaração explícita e inequívoca de scopes concede; negação antes ou depois de "scopes" ("Não conceder scopes repo e project", "scopes: não conceder repo e project", "Scopes repo e project não concedidos") vira orientação manual, sem scopes inferidos. Mesma prudência para Fine-grained: "All repositories" e permissões de leitura negadas em texto livre não são pré-preenchidas.
- Testes focais: caso exato do override subconjunto, negação antes/depois de "scopes" e variantes, negação de All repositories/permissão Fine-grained, e regressão dos dois PATs Kanban.

## 0.1.0-dev.24 — 06/12/2026

- Correção focal da revisão independente do ChatGPT (CREDENTIAL-ISSUANCE-001, achados P1/P1/P2): override de URL de emissão só é aceito quando coerente com os dados autorizados do registro (mesmo caminho do formato; cada parâmetro presente na URL derivada, com o mesmo valor); conflito (nome, conta, validade, permissão ou formato divergente) não gera orientação, e o cadastro segue normalmente. Classic não aceita query; níveis write/admin nunca entram no link de emissão.
- Validação de segredo em URL passa a rodar também sobre os valores decodificados dos parâmetros (percent-encoding não escapa mais do detector); rejeita parâmetros duplicados e porta não padrão.
- Scopes Classic só são recomendados a partir de declaração explícita de scopes no pedido; negação ou mera ocorrência de "repo"/"project" em texto livre vira orientação manual, sem scopes inferidos.
- Testes focais: coerência de override nos dois presets e por formato/conta/validade/permissão, segredo sintético percent-encoded, negação de escopo e regressão dos dois PATs Kanban.

## 0.1.0-dev.23 — 06/12/2026

- Assistência à emissão no cadastro assistido: seção com botão "Gerar credencial no [fornecedor]" (nova aba), resumo de conta/permissões/validade e passos manuais, sem depender do cofre nem do gate de escrita de metadados; o envio do segredo continua gated pelo OpenBao.
- Derivação GitHub a partir dos metadados existentes: Fine-grained PAT com parâmetros oficiais verificados (nome, descrição, conta, 90 dias, Actions/Contents/Issues/Pull requests em leitura; Metadata automático; seleção de repositórios manual) e Classic PAT com link oficial e instruções manuais (Note, Expiration, scopes repo/project).
- Contrato extensível: campos opcionais `issuanceUrl`/`issuanceSteps` em `credential_prepare` e no catálogo, com validação de URL oficial e omit-when-empty para preservar snapshots antigos, auditoria e idempotência.
- Testes de URL, contrato MCP, UI/jornada (inclui clique real em Abrir cadastro) e regressão de importação; configuração do Vitest para importar o entrypoint da UI sem depender dos artefatos de build do design system.

## 0.1.0-dev.22 — 06/12/2026

- Diagnóstico por etapa da credencial de runtime do OpenAI Secure MCP Tunnel, sem registrar conteúdo secreto.
- Validação explícita de origem, proprietário, permissões, tamanho, cópia e destino privado.
- Logs sanitizados de erros do cliente do túnel para distinguir autenticação, autorização, Tunnel ID e conectividade.
- Estado da credencial e mensagens específicas apresentados no painel Cadastro assistido por IA.

# Changelog

## 0.1.0-dev.21

- Corrige a expectativa do teste do Secure MCP Tunnel para o caminho absoluto do Node no contêiner (`/usr/local/bin/node`); sem alterar o runtime.
- Mantém identidade, Tunnel ID, credencial de runtime e processo independentes da instância SSH MCP.


## 0.1.0-dev.20

- Substitui o gateway MCP OAuth/Tailscale Funnel pelo OpenAI Secure MCP Tunnel com transporte STDIO, seguindo o padrão do SSH MCP.
- Mantém somente `credential_prepare` e `credential_request_status`; a ponte interna usa loopback e token efêmero, sem expor nova porta.
- Mantém a chave de runtime fora do Git, das opções do Supervisor e dos logs; o modo inicial permanece `qualification`.

## 0.1.0-dev.19

- Estabiliza a prova de inventário mTLS no build ARM64: timeout de teste dimensionado para o host e diagnóstico explícito do estado do inventário.

## 0.1.0-dev.18

- Completa o repasse da resposta HTTP de sessão não autorizada, evitando referência fora do escopo do request.

## 0.1.0-dev.17

- Corrige o tratamento HTTP de sessão inválida no gateway OAuth, mantendo o desafio de autenticação associado à resposta.

## 0.1.0-dev.16

- Corrige o fluxo OAuth do ChatGPT: inicialização e descoberta MCP anônimas, desafio de autorização por ferramenta em `_meta[\"mcp/www_authenticate\"]` e vínculo da sessão após consentimento.
- A URL OAuth aberta sem parâmetros apresenta orientação em HTML; erro de digitação do código não consome a solicitação pendente.

## 0.1.0-dev.15

- Entrada HTTPS MCP dedicada por Tailscale userspace, isolada do Ingress e dos outros nós; modo desativado por padrão.
- Painel proprietário indica autorização pendente, estado do Funnel e endereço MCP; nenhum login é registrado nos logs.

## 0.1.0-dev.14

- Cadastros assistidos dinâmicos a partir do catálogo persistente; migração idempotente dos dois pedidos iniciais.
- MCP exclusivo de metadados: criação sem sobrescrita e consulta de estado de solicitação, com OAuth PKCE separado, sem ferramentas de segredo.
- Conexão remota desabilitada por padrão; configurar entrada HTTPS dedicada e parear no painel privado.

## 0.1.0-dev.13

- Verifica automaticamente identidade persistida, confiança e leitura autenticada do OpenBao; exibe estado, validade e horário da consulta.
- Oculta ações de pareamento quando a identidade já está configurada; não cria nem substitui certificados durante a verificação.
- Permite cadastro rápido dos PATs somente após verificação positiva e escrita disponível.

## 0.1.0-dev.12

- Corrige a regressão do teste de isolamento para permitir os atalhos de intake dos PATs do Kanban sem habilitar integração automática com MCP/G6.
- Ajusta o timeout do teste de geração da identidade mTLS para acomodar a geração RSA em ARM64.

## 0.1.0-dev.10

- Carrega a identidade mTLS persistida da Central pelo cliente de inventário e mantém a reautenticação do cliente administrativo legado.
- Valida a identidade do servidor, limita o transporte em bytes e reconcilia perda de resposta sem reenvio automático.
- Qualifica o contrato com OpenBao descartável e gera manifesto de distribuição a partir do digest OCI ARM64.

## 0.1.0-dev.9
- Restores the complete Central-to-OpenBao mTLS configuration flow: API route, Ingress allowlist, client method and UI form for pinning the OpenBao server certificate.
- Adds a wiring regression test so the UI/API route cannot be omitted from a package export again.


## 0.1.0-dev.7

- Gera identidade mTLS exclusiva da Central no volume persistente do add-on.
- Mantém a chave privada local e disponibiliza somente o certificado público e fingerprint para pareamento owner-only com o OpenBao.
- Inclui validação de integridade, uso de cliente, validade, correspondência entre chave/certificado e testes automatizados.


## 0.1.0-dev.6

- Corrige o escopo do diagnóstico de disponibilidade do OpenBao na tela do catálogo.
- Garante que o gate local de escrita de segredos também seja aplicado na interface e impede reenvio quando o estado permanece não confirmado.


## 0.1.0-dev.5

- Primeira extração para repositório independente e add-on ARM64.
- Catálogo genérico e API próprias, com UI direta e rota `/embedded/` para incorporação futura pelo Portal.
- Gates separados para escrita de metadados e segredos, ambos fechados por padrão.
- Importador de catálogo com validação de metadados e cadeia de auditoria, preservando IDs e recusando sobrescrita divergente.
- Reconciliação do estado OpenBao preserva registros previamente confirmados quando a leitura remota fica indisponível; bloqueia reenvio em estado não confirmado.
- Integração mTLS dedicada da Central e incorporação efetiva pelo Portal ainda pendentes.
- Nenhum segredo ou certificado privado incluído.
