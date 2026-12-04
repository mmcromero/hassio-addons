## 0.1.40-rc.1 — pronta para homologação (04/12/2026)

- Imagem privada publicada: `ghcr.io/mmcromero/gerenciador-de-midias:0.1.40-rc.1`, índice `sha256:4cd7360911fe977739693c2a81059d449696f99a14c1a7bed55e94b87fd945ec`.
- Código: desenvolvimento `fe3361c24a053bfb00367d2bad7c7fcc2c8a145e`; PR #38 incorporada à RC no merge `957a555556cb6ecdc79a669100c6d9ab765ceeaf`. Build offline ARM64/AMD64 PASS, 65 testes PASS.
- Checkbox Autoplay desmarcado por padrão na barra superior do visualizador. Ao navegar por botões ou setas para um vídeo, inicia a reprodução; imagens não são reproduzidas. A abertura inicial não inicia o vídeo. Se o navegador bloquear, a interface orienta usar o controle do player. Estado válido enquanto a página estiver aberta.
- **Pendente:** atualizar o Home Assistant e validar visualmente o autoplay no desktop/mobile. Issue #1 permanece aberta até o aceite do proprietário.

---

## 0.1.39-rc.1 — instalada para homologação manual (04/12/2026)

- Imagem privada `ghcr.io/mmcromero/gerenciador-de-midias:0.1.39-rc.1`, índice `sha256:cc04817a58714882cb631da77cc316cfe3907534a2518181a32ede6e11631857`.
- Código: desenvolvimento `72f39b1bdde8c9c86e5819b2cbc6ba53cf5f499c`; PR #37, RC merge `231164f44463c3e5d5f8ea3afef5f80cadd72d1a`. Catálogo release commit `6e7be7699c79c24f191ac07c3bb4f9f1a38e6f94`.
- Build OCI offline AMD64/ARM64 PASS; job `ed6090f5f00f431d8d22fd1dc2ce3db5`, candidato `9d066bfb132be118677a8ead79226b7f`.
- Home Assistant: app `45c28620_umdoislab_media_bridge` em `0.1.39-rc.1`, `started`, sem update pendente. `GET /` HTTP 200 confirmou HTML atualizado; `GET /health` HTTP 200 `configured=true`; `GET /v2/libraries` HTTP 200.
- Configurações anteriores preservadas. Nenhum arquivo original, mídia, classificação, categoria, credencial ou permissão foi alterado.
- **Pendente:** teste visual manual desktop/mobile pelo proprietário. Issue #1 permanece aberta até aceite.

---

## Publicação e instalação da candidata — 04/12/2026

- PR #36 incorporou a atualização à branch `release-candidate`, merge `1efdfbe7e5f0e66a27cd53ee14269d35df181732`.
- Imagem OCI publicada no GHCR: `ghcr.io/mmcromero/gerenciador-de-midias:0.1.38-rc.1`; índice multiarch `sha256:6994fca0c7ba3d9c52a75c5d55531e4dba79ea361c5dc4831fba1c37ac37827e`. Forja job `b2152f813fc54fc8992ef36d483db28d`, candidato `3010d551527992f19873410574b3b0cc`; publicação confirmada pelo Publicador OCI.
- Catálogo `mmcromero/hassio-addons` atualizado em `dd476871b32319485959f94409287b5fbbf6bf01`.
- Home Assistant: add-on `45c28620_umdoislab_media_bridge` atualizado para `0.1.38-rc.1`, estado `started`, sem atualização pendente. Opções existentes preservadas. `GET /health` respondeu HTTP 200: `configured=true`.
- Logs recentes confirmam `identity_verified` e `ingress_prefix_discovered`. Nenhum arquivo original, mídia, classificação, credencial ou permissão foi alterado.
- Pendência: aceite manual do proprietário em desktop/mobile para o Tinder ampliado, filtros com espaçamento, modal maior, X, botões anterior/próximo e atalhos ←/→/Escape. Issue #1 permanece aberta até esse aceite.

---

# CONTINUIDADE ATIVA — GERENCIADOR DE MÍDIAS

> Leia este documento primeiro ao retomar o projeto em uma nova janela. Ele registra o estado operacional vigente.

**Atualização:** 04/12/2026  
**Repositório:** `mmcromero/gerenciador-de-midias`  
**Branch de código:** `release-candidate` · **Catálogo:** `main`  
**Issue principal:** [#1 — INICIACAO-GERENCIADOR-MIDIAS-001](https://github.com/mmcromero/gerenciador-de-midias/issues/1)  
**Estado atual (04/12/2026):** candidata `0.1.40-rc.1` publicada no GHCR; atualização no Home Assistant pendente. A versão `0.1.39-rc.1` permanece instalada e funcional. Nenhuma mídia, classificação, credencial ou permissão foi alterada.

## Objetivo imediato

Preparar a ponte entre o armazenamento `MIDIAS2` e os serviços de inspeção/indexação enquanto a transferência acontece. Quando o proprietário confirmar o término e a estabilidade da cópia, iniciar a validação de arquivos reais e o piloto sem reconstruir a infraestrutura.

## Estado comprovado

### Repositório e rastreamento
- Repositório privado consultado; README inicial já existia.
- Branch `desenvolvimento` criada a partir de `main`.
- Issue #1 criada como diário operacional e rastreador do trabalho.
- Documentação inicial criada e commitada em `docs/` e no `README.md` (visão geral, arquitetura, plano, decisões, registro operacional e continuidade).

### Home Assistant
- FileBrowser Quantum instalado e iniciado para preparação.
- API acessada pelo Home Assistant MCP.
- Leitura de diretórios exercitada.
- Criação e remoção de pasta temporária de teste exercitadas.
- PhotoPrism instalado e recebeu configuração inicial com caminhos sob `/media/MIDIAS2`; originais configurados como somente leitura.
- Estrutura inicial de diretórios para sistema e catálogo preparada sob MIDIAS2.

## Transferência em andamento — atualização do proprietário em 28/11/2026
- Volume total informado pelo proprietário: **151 GB de fotos**.
- Previsão exibida na operação de cópia: aproximadamente **6h30 restantes** (estimativa do processo de cópia, não confirmada pelo Home Assistant).
- Destino temporário escolhido na cópia: `MIDIAS2/Nova pasta` (o FileBrowser confirma exatamente essa grafia, com p minúsculo).
- O proprietário pretende renomear a pasta somente depois da conclusão da transferência. **Não renomear, mover, indexar integralmente ou alterar a árvore durante a cópia.** Os originais permanecem no HD Windows; MIDIAS2 é uma cópia de trabalho autorizada para futura reorganização.
- Já existe `Fotos de 2025` dentro da pasta. O FileBrowser listou 2.119 entradas na pasta no momento da consulta, incluindo imagens e arquivos auxiliares; a contagem é transitória durante a cópia.
- Foi gerado com sucesso um preview de uma imagem JPEG de amostra por meio da API do FileBrowser: HTTP 200, `content-type: image/jpeg`. A API retornou bytes JPEG, mas a inspeção visual do conteúdo da fotografia ainda não foi concluída nesta interface.
- A leitura da árvore `MIDIAS2/Nova pasta/Fotos de 2025` funcionou. O teste foi somente leitura.
- Os tamanhos informados pelo FileBrowser para os diretórios não são consistentes entre respostas durante a transferência; não usar esses valores como medidor de conclusão ou integridade.

## Estrutura do catálogo — conferida em 28/11/2026
- FileBrowser confirmou a existência de `MIDIAS2/UMDOISLAB-SYSTEM/catalog/` com as pastas `inventory/`, `reports/` e `contact-sheets/`.
- Confirmadas também `photoprism/backup/`, `photoprism/import/` e `photoprism/storage/`.
- As três pastas de catálogo estavam vazias no instante da consulta. Não foram criados arquivos de inventário ou miniaturas.
- Criada a especificação `docs/INVENTARIO-TECNICO-001.md`: manifesto JSONL + CSV, hashes SHA-256, metadados técnicos, tratamento de erros, privacidade EXIF, duas passagens e piloto controlado. É proposta documental; nenhuma ferramenta foi instalada ou executada.

## Revisão de segurança — 28/11/2026
- FileBrowser Quantum 2.1.0: `auth_method=noauth`; logs do próprio app registram `Configured with no authentication, this is not recommended` e `Auth Methods: [disabled]`. Portanto, não há autenticação própria no FileBrowser neste momento.
- Supervisor informa Ingress habilitado e mapeamento de porta do host `8072/tcp=null` (sem publicação direta de porta pelo Supervisor). Isso reduz a exposição direta pela porta do host, mas não transforma o app em autenticado; a proteção efetiva do acesso via Ingress e a superfície de rede interna não foram testadas nesta auditoria.
- Fonte Default: `/media`, `view=true`, `download=true`, `modify=false`, `delete=false`, `create=false`. Porém, a API `/api/users` retornou o perfil atual `admin`, com escopo `/` e permissões de API/admin/share habilitadas e permissões de arquivos incluindo modify/delete/create. Como a autenticação está desabilitada, a efetiva autorização da sessão sem login precisa ser validada; não assumir que as permissões restritas da fonte limitem o perfil admin.
- O app solicita capacidades privilegiadas `SYS_ADMIN` e `DAC_READ_SEARCH`, além de acesso udev/dispositivos. Necessidade e redução dessas permissões não foram auditadas no código-fonte do add-on.
- PhotoPrism 2026.10.29.5: parado, sem porta de host publicada, Ingress habilitado; pede `SYS_ADMIN`, `SYS_RAWIO` e `DAC_READ_SEARCH`, além de acesso a dispositivos de vídeo. Originais configurados somente leitura, SQLite e um worker. A necessidade dessas capacidades e a configuração completa de segurança ainda não foram auditadas.
- Logs antigos do FileBrowser mostram que houve inicialização anterior com autenticação por senha e geração de senha inicial; depois a configuração foi alterada para `noauth`. Não registrar nem reutilizar a credencial histórica. Se a autenticação por senha for reativada, definir uma senha nova e exclusiva.
- **Classificação atualizada:** autenticação ativada e endpoint não autenticado negado (401); falta validar login legítimo e troca da senha inicial. Manter uso pelo Ingress. Nenhuma configuração foi alterada nesta revisão.

## Não validado
- Leitura/abertura de fotografias reais pela ponte.
- Caminho e permissões definitivas do diretório que recebe a transferência.
- Inicialização funcional do PhotoPrism com a configuração atual.
- Indexação, miniaturas, metadados e desempenho no Raspberry Pi 4.
- Segurança/autenticação definitiva e escopo do FileBrowser.
- Inventário, classificação, deduplicação e revisão humana.

**Não declarar a ponte homologada com base apenas em teste de diretório.**

## Arquitetura provisória
- MIDIAS2: armazenamento do acervo e áreas derivadas segregadas.
- FileBrowser Quantum: inspeção/administração pontual; configuração provisória, sujeita a revisão.
- PhotoPrism: indexação e visualização; instalado, ainda não homologado.
- Inventariador: a projetar após confirmar o acesso e a árvore real.
- Home Assistant MCP: canal operacional para consultar/administrar add-ons e obter evidências.
- Media Bridge (`bridge/`): serviço HTTP interno sem montagem de `/media`; autentica-se com token API de usuário técnico FileBrowser não administrador, verifica o escopo antes de iniciar e antes de cada escrita. Não há rota de exclusão. Movimentações/criação/quarentena começam em dry-run e exigem confirmação explícita.
- A ponte está apenas no repositório-fonte; não existe pacote no catálogo HA, não foi construída, instalada ou homologada.
- A implementação atual calcula SHA-256 por streaming (1 MiB por bloco) antes/depois de movimentações individuais e compara os hashes. Pastas são recusadas. Em divergência pós-movimento, o item permanece no destino para inspeção; não há rollback automático.

## Regras obrigatórias
1. Originais imutáveis durante inventário e indexação.
2. Não excluir, mover, renomear ou sobrescrever originais em lote.
3. Ler primeiro; gravar somente em áreas derivadas identificadas.
4. Não presumir caminho, montagem, formato ou fim da transferência.
5. Distinguir planejado, configurado, executado e validado.
6. Toda conclusão deve apontar evidência correspondente.
7. Seguir as normas vigentes do proprietário e o fluxo `desenvolvimento → release-candidate → main`.

## Registro mais recente no Git
- Documentação inicial commitada na branch `desenvolvimento`; a árvore `docs/` foi conferida após a gravação.
- Comentário de passagem de bastão inicial publicado na Issue #1.

## HISTÓRICO — modelo de acesso em revisão durante a transferência (28/11/2026)

**Não usar como decisão vigente:** a proposta de operador humano foi revogada pela ADR-008.
- Consultada documentação oficial do FileBrowser Quantum 2.1.0: permissões globais (admin/api/share/realtime) são distintas das permissões por fonte (view/download/modify/create/delete). Administradores recebem acesso completo a operações de arquivo.
- O proprietário esclareceu que MIDIAS2 contém uma cópia e que a organização final exige criar pastas, mover/renomear e, após revisão, excluir arquivos que não pertencem ao catálogo. O perfil somente leitura foi descartado por não atender ao escopo e causar retrabalho.
- Proposta histórica: `catalogo-operador` como usuário humano e confirmação humana para exclusão. **REVOGADA** pela ADR-008; não criar conta humana operacional nem exigir ação manual do proprietário.
- A API privada retorna HTTP 401 sem sessão/token. A integração MCP atual não tem credencial autenticada; ponte de automação com identidade técnica e escopo mínimo ainda precisa ser implementada/homologada. Não guardar senha/token no Git nem usar a senha pessoal do proprietário.

## Snapshot histórico dos componentes — durante a transferência (não representa estado atual)
- FileBrowser Quantum 2.1.0: iniciado; autenticação `password`; Ingress habilitado; mapeamento de host `8072/tcp=null`. A API privada exige sessão/token e retorna 401 sem credencial. Não presumir que o MCP atual consegue operar a API autenticada.
- PhotoPrism 2026.10.29.5: **parado**. Configuração observada aponta `ORIGINALS_PATH=/media/MIDIAS2/Nova pasta`, `PHOTOPRISM_READONLY=true`, `PHOTOPRISM_INDEX_WORKERS=1`; armazenamento, import e backup sob `/media/MIDIAS2/UMDOISLAB-SYSTEM/photoprism/`. Não iniciar enquanto a cópia estiver em andamento, pois a indexação pode percorrer a árvore incompleta e consumir I/O/CPU.

## Próxima ação histórica — SUPERADA

A transferência foi posteriormente confirmada como concluída pelo proprietário e a pasta final definida como `MIDIAS2/UMDOISLAB-ACERVO`. O trabalho atual é validar a versão candidata 0.1.1 do Media Bridge; não retomar a etapa de transferência.

## Retomada em nova janela
1. Ler este documento.
2. Ler a Issue #1 e os comentários mais recentes.
3. Consultar `docs/REGISTRO-OPERACIONAL.md` e `docs/DECISOES.md`.
4. Conferir o estado real dos add-ons antes de executar qualquer ação.
5. Prosseguir da próxima ação objetiva, sem repetir etapas comprovadas.

## Atualização após cada interação de trabalho

Atualizar este documento; atualizar o registro operacional quando houver atividade/evidência; e adicionar comentário de delta na Issue #1 com resumo, arquivos/commit, estado, bloqueios e próximo passo.


## HISTÓRICO — implementação inicial do Media Bridge 0.1.0 — 28/11/2026
- Criado `bridge/service.py`: cliente REST FileBrowser Quantum, validação de identidade/escopo, listagem, metadados, preview, criação de pastas, movimentação e quarentena.
- Criado `bridge/test_service.py`: testes unitários de caminhos, dry-run, confirmações, auditoria, quarentena, hash antes/depois e construção da rota de download. A suíte atual foi executada: 17/17 PASS.
- Criados `bridge/README.md`, `bridge/entrypoint.py` e `bridge/Dockerfile`.
- Segurança: o serviço não monta `/media`; restringe o destino ao hostname interno conhecido do FileBrowser na porta 8071; exige token de API e chave exclusiva da ponte via opções/runtime, nunca no Git; verifica conta não-admin com um único escopo explícito sob `/MIDIAS2/`, `delete=false`.
- Limites atuais: não há endpoint de exclusão; movimentação de pastas não é suportada; integração real ainda não executada; Docker build não executado; pacote HA não criado/publicado/instalado.
- Commits da implementação: `31fea143d19afe89095ab4e2a22d55c0f7ee45da`, `f2141b27464a680edda305734ff4277887e1ea3f`, `a857fe0f0dad261ef6c242b2b60588a5fcd1f179`, `97024278185c194617bdf4fbceb9a77c40f57273`, `03501a770d342c5cb61a8ad8c35e73e8a0e26938`, `99d8ae102da3634df7b590c4ea2075acb8a9a343`, `a51f154bc328aebf369fc209cfb712ed92c8b47e`, `e220e893c3aa68ef1cea4ed3b2b95023ecb09745`, `ee8434872d50123fbbc9561ab2a966b60ebe04a`, `7a4ab66bde748d9831011a730ac56b62c594c912`, `291fec61be6aebb908c12007d2059e6ae8545256`, `f6fc1b1e4f7fab5ca91180709e6b56351e45b47d`.


## Revisão estática do Media Bridge — 28/11/2026
- Revisão dos arquivos bridge/service.py e bridge/test_service.py no HEAD de desenvolvimento.
- Encontrado e corrigido defeito no teste de auditoria: a asserção consultava a variável event inexistente; agora verifica os dois registros started e success.
- Endurecida a política de escopo: exige uma subpasta específica abaixo de /MIDIAS2/, recusando raiz, /MIDIAS2 sem pasta final, caminhos fora de MIDIAS2 e segmentos de navegação.
- Adicionados testes unitários para a validação real de FileBrowserClient.verify_identity, cobrindo escopos amplos/inválidos e um escopo válido.
- Estado: revisão estática e correções COMMITADAS; testes continuam NÃO EXECUTADOS. Nenhum PASS foi declarado.
- Commits: testes a48ef2c6804bf5be787326548a4bfe7610f8393c e 2783f8b08e38d53a89fbc68fa3209e510cef7d1d; serviço 03da6e9bff898d388b29205ad51092294863dce6.
- Testes executados em ambiente Python isolado, usando os conteúdos exatos recuperados dos blobs do Git após as correções: `python3 -m py_compile service.py test_service.py` exit 0; `python3 -m unittest -v` — 14/14 PASS. Isso valida a suíte unitária simulada, não a conectividade com FileBrowser nem o deploy no Home Assistant.


## 2026-11-28 — Testes unitários Media Bridge aprovados
- Fonte executada: conteúdos dos blobs Git `bridge/service.py` SHA `5cadcfe8a9b6fd38591de1d830efdece7dc3cbd6` e `bridge/test_service.py` SHA `52b9ed73cb62b9167d96cb0da54f5eb1ff468593`, branch desenvolvimento.
- Ambiente: Python isolado de validação; sem acesso à rede ou aos discos do Home Assistant. Nenhuma foto ou pasta foi tocada.
- `python3 -m py_compile service.py test_service.py`: exit 0.
- `python3 -m unittest -v`: 14 testes, 14 PASS, 0 falhas, 0 erros.
- Falhas anteriores corrigidas: limite de profundidade do escopo `/MIDIAS2/<pasta>` ajustado de 4 para 3 componentes; expectativas do FakeClient alinhadas aos caminhos relativos que a camada MediaBridge entrega ao cliente FileBrowser.
- **Limite da evidência:** testes usam cliente simulado; não provam formato real da resposta `/api/users?username=self`, autenticação/token, endpoints reais, preview, build Docker ou integração Home Assistant.
- Próxima etapa: validar o contrato real da API FileBrowser Quantum 2.1.0 e implementar hash SHA-256 antes/depois de operações de movimentação, com testes próprios. Só depois construir e homologar o add-on no Home Assistant.


## 2026-11-28 — Contrato FileBrowser + SHA-256 implementado
- Revisado o upstream FileBrowser Quantum na referência `v2.1.0-stable`: `GET /api/users?username=self`, `POST /api/auth/token`, Bearer JWT, `GET /api/resources/download?source&file`, `POST /api/resources?isDir=true` e `PATCH /api/resources` para move.
- Confirmado no modelo upstream que `scopes[].scope` representa o caminho indexado dentro da fonte; `scopes[].permissions` contém as permissões do escopo. O contrato foi verificado no código/documentação upstream, não exercitado ainda na instância HA.
- Implementado `FileBrowserClient.sha256`: download autenticado em streaming por blocos de 1 MiB, sem carregar arquivo completo na memória.
- Movimentação/quarentena agora: metadados confirmam arquivo individual; hash antes; move; hash depois; comparação constante; registro do SHA-256 na auditoria. Pastas são recusadas nesta versão. Se houver divergência depois do move, arquivo fica no destino para inspeção; sem rollback automático.
- Testes: `py_compile` exit 0; `unittest` 17/17 PASS. Blobs: service `11400081f721e5e4a7605dda4ae87737f52bf09e`, tests `95732dec0690d6840fdb2dd1082d595befa39e4d`.
- Referências upstream: users.go `51b6505e08aa54f4782ae7a05f8ac58081fc53ac`; api.go `b4b72b835adb8dbf0f5813df18b2bd476aeb6856`; resource.go `e73295e450a848fe5c46bb37ddcff98f2e461e62`; swagger.yaml `b0c69dc83a0cb72ef89192a8f5c6f0545aad92ad`.
- Limite: o teste da rota de download é simulado; não houve chamada autenticada real ao FileBrowser, build ou instalação HA. Nenhuma fotografia foi modificada.
- Próxima entrega: empacotar o serviço como add-on Home Assistant, seguindo o procedimento do repositório hassio-addons; depois, build e validação do pacote. Não iniciar integração real nem tocar no acervo até o fim da transferência e definição do escopo final.


## 2026-11-28 — Descoberta dinâmica de Ingress e modo seguro
- Inspeção do add-on FileBrowser Quantum instalado (v2.1.0): hostname interno `db21ed7f-filebrowser-quantum`; NGINX interno escuta `8072`; `8071` é porta Ingress, não usar para chamadas diretas. Mapeamento de host `8072/tcp` está desabilitado (`null`).
- Evidência runtime via HA MCP: GET `http://172.30.33.26:8072/` retorna HTTP 302 com `Location: /api/hassio_ingress/<token>/`. A chamada a `<prefixo>/api/users?username=self` alcançou a API e retornou HTTP 401 `no token present in request`, confirmando o roteamento correto e a autenticação exigida. Nenhum token foi fornecido.
- Media Bridge agora descobre o prefixo dinâmico seguindo o redirect da raiz do FileBrowser, valida hostname/porta/padrão do token e usa esse prefixo em todas as chamadas API. Não requer acesso à Supervisor API nem token Supervisor.
- Modo seguro: com credenciais vazias, o serviço inicia sem chamar FileBrowser; `/health` informa `configured=false` e todas as rotas operacionais respondem 503.
- Testes: `py_compile` exit 0; `unittest` 20/20 PASS. Blobs atuais service `11400081f721e5e4a7605dda4ae87737f52bf09e`, tests `95732dec0690d6840fdb2dd1082d595befa39e4d`.
- Limite: autenticação Bearer real ainda não testada; nenhuma fotografia ou pasta foi alterada. Add-on está em modo seguro, sem token/escopo/chave.
- Próxima entrega: após a transferência e escolha do nome final, criar usuário técnico FileBrowser restrito à cópia, configurar token e chave, validar leitura e preview numa amostra da cópia; depois iniciar inventário e classificação.


## HISTÓRICO — add-on 0.1.0 instalado em modo seguro — 28/11/2026
- Corrigido manifest Supervisor: removido `watchdog: false`, pois `watchdog` espera URL/string e o booleano fazia o Supervisor ignorar o add-on. Catálogo corrigido no commit `b88892dfce4ee981a8a934b47d9a725505c17e10`.
- Store Supervisor atualizado; app descoberto com slug real `45c28620_umdoislab_media_bridge`.
- Instalação/build ARM64 concluído: `45c28620/aarch64-addon-umdoislab_media_bridge:0.1.0`; Supervisor registrou `Build ... done` e `successfully installed`. O Dockerfile executa `py_compile` e `unittest -v` durante o build; build concluído implica ambos sem erro.
- Add-on iniciado; log: `event=not_configured`, faltam apenas `FILEBROWSER_API_TOKEN`, `FILEBROWSER_EXPECTED_SCOPE` e `BRIDGE_API_KEY`.
- HA MCP `GET /health` via porta interna 8090: HTTP 200, `configured=false`. `GET /v1/items` sem configuração: HTTP 503 `not_configured`.
- Segurança verificada no Supervisor: `network 8090/tcp=null`, `ingress=false`, `host_network=false`, `privileged=[]`; sem mounts declarados. Nenhum segredo foi configurado. FileBrowser não foi chamado pelo bridge e o acervo não foi modificado.
- Próxima etapa: aguardar a transferência, definir pasta final e então criar/configurar conta técnica e testar integração real com leitura/preview.


## 2026-11-28 — Transferência concluída e pasta final confirmada
- **Confirmação do proprietário:** transferência concluída; os arquivos estão em `MIDIAS2/UMDOISLAB-ACERVO`.
- **Escopo lógico FileBrowser (fonte `default`):** `/MIDIAS2/UMDOISLAB-ACERVO`. A fonte Default aponta para `/media`; portanto, esse é o caminho relativo indexado pelo FileBrowser, não o caminho físico do host.
- **Media Bridge:** app `45c28620_umdoislab_media_bridge`, versão `0.1.0`, Supervisor state `started`; log atual `not_configured`, faltando token API, escopo e chave da ponte. Opções atuais ainda têm escopo vazio e identidade padrão `catalogo-operador`; não existe acesso operacional habilitado.
- **FileBrowser Quantum:** v2.1.0, iniciado, `auth_method=password`, Ingress habilitado; a API exige autenticação. Não foi realizada chamada autenticada nesta etapa.
- **PhotoPrism:** continua parado. Não iniciar antes de confirmar leitura estável da cópia, validar configuração e definir o piloto com limite de recursos.
- **Decisão de identidade:** `catalogo-operador` permanece como conta humana com permissões de escrita/exclusão na cópia. O Media Bridge usará uma identidade técnica separada `catalogo-bridge`, não-admin, api=true, share=false, realtime=false, escopo único `/MIDIAS2/UMDOISLAB-ACERVO`, view/download/modify/create=true e delete=false. A ponte não oferece exclusão definitiva.
- **Nenhum arquivo ou pasta do acervo foi alterado** nesta retomada. O HD original do Windows permanece fora do escopo.
- **Próxima ação:** criar `catalogo-bridge` na interface autenticada do FileBrowser, gerar seu token API e inserir token/chave apenas nas opções protegidas do app. Depois validar identidade, escopo, listagem e preview em leitura.


## Complemento runtime — escopo preparado no Home Assistant (28/11/2026)
- Opções persistidas no app `45c28620_umdoislab_media_bridge`: `filebrowser_expected_username=catalogo-bridge` e `filebrowser_expected_scope=/MIDIAS2/UMDOISLAB-ACERVO`.
- App reiniciado após a alteração; Supervisor confirma estado `started`.
- Health via HA MCP na porta interna 8090: HTTP 200, `configured=false`.
- Log atual: `not_configured`, faltando somente `FILEBROWSER_API_TOKEN` e `BRIDGE_API_KEY`. Isso confirma que username e escopo foram carregados pelo processo, mas **não** confirma autenticação ou existência da conta no FileBrowser.
- Nenhuma fotografia ou pasta foi lida/movida/modificada por essa configuração. A ponte segue bloqueando rotas operacionais até os dois segredos serem fornecidos.


## Correção de decisão do proprietário — autonomia integral da automação (28/11/2026)
O proprietário corrigiu expressamente a proposta anterior: não aceita separar a permissão de exclusão para uma conta humana, pois não fará manualmente a organização do acervo. A pasta `MIDIAS2/UMDOISLAB-ACERVO` contém cópias de trabalho e a automação deve executar criação de pastas, renomeação, movimentação e exclusão dos itens que já tenham sido decididos como descartáveis.

- **Identidade operacional única:** `catalogo-bridge`, não-admin, API=true, share=false, realtime=false, escopo único `/MIDIAS2/UMDOISLAB-ACERVO`, view/download/modify/create/delete=true.
- **Conta humana `catalogo-operador`:** não é requisito do fluxo; não transferir para o proprietário tarefas de movimentação ou exclusão.
- **Exclusão automatizada:** casos ambíguos permanecem em REVISAR. Itens já decididos como descartáveis seguem automaticamente por quarentena, retenção e purga auditada, sem ação manual posterior do proprietário.
- **Estado da versão instalada 0.1.0:** continua exigindo `delete=false` e não possui rota de purga. Não foi alterada em runtime.
- **Estado do código em desenvolvimento:** `verify_identity` agora exige `delete=true` para a identidade técnica não-admin; criada rota `POST /v1/purge-quarantine`, restrita a arquivo individual diretamente em `_QUARENTENA/<operation-id>/`, com confirmação interna, hash SHA-256 antes, auditoria write-ahead e verificação de ausência após o DELETE. A API upstream Quantum 2.1.0 foi conferida em `resource.go`: `DELETE /api/resources?path=...&source=...`.
- **Testes adicionados:** 25 métodos `test_*` no arquivo; inclui contrato do DELETE, dry-run, validação de caminho, recusa de diretório e verificação de ausência. Execução da suíte e `py_compile` ainda pendentes; nenhum PASS declarado.
- **Configuração de fonte:** `addon/config.yaml` preparado com usuário/escopo `catalogo-bridge` e versão candidata 0.1.1. Não publicado no catálogo nem instalado.
- **Próxima etapa:** executar suíte/compilação do SHA atual; corrigir qualquer falha; depois exportar pacote conforme manual do catálogo, publicar somente com autorização aplicável, instalar e homologar em área de teste da cópia. O HD original do Windows permanece fora do escopo de escrita.


## Sincronização do pacote candidato 0.1.1 — 28/11/2026
- `addon/service.py` foi sincronizado com `bridge/service.py`; ambos têm blob SHA `2bbc779b956e9e1ff9ba955d8b8f1d2aa918c38f`.
- `addon/test_service.py` foi sincronizado com `bridge/test_service.py`; ambos têm blob SHA `a68853dba47716f430885c32107043c4f58e4ba9`.
- `addon/config.yaml` está na versão candidata 0.1.1, identidade padrão `catalogo-bridge` e escopo `/MIDIAS2/UMDOISLAB-ACERVO`.
- Dockerfile conferido: o build executa `py_compile` e `python3 -m unittest -v`; isso será a validação executável do pacote no Supervisor.
- 25 métodos de teste definidos, mas **a suíte ainda não foi executada**. Não publicar/instalar até a validação.
- Estado runtime conferido por HA MCP: Media Bridge 0.1.0 continua `started`; FileBrowser Quantum 2.1.0 continua instalado. Nenhum segredo foi configurado pelo bridge; nenhuma operação foi executada no acervo.


## Retomada de validação da candidata 0.1.1 — 28/11/2026
- HEAD confirmado: `a5e4e1648989b5a9dfb75d456ea779c62939321b`.
- Sincronização confirmada: blobs de `bridge/service.py` e `addon/service.py` idênticos (`2bbc779b956e9e1ff9ba955d8b8f1d2aa918c38f)); blobs de `bridge/test_service.py` e `addon/test_service.py` idênticos (`a68853dba47716f430885c32107043c4f58e4ba9`).
- 25 métodos de teste definidos; Dockerfile executa `py_compile` e `unittest -v`.
- Tentativa local de clone/teste não iniciou: executor sem resolução DNS para `github.com`. Nenhum teste foi executado nessa tentativa.
- Procedimento oficial `hassio-addons/CONTRIBUTING.md` consultado: o Supervisor pode executar o build ARM64 e os testes no próprio HA durante a atualização de add-on com Dockerfile e sem `image`; exportar somente `media-bridge/`, preservar assets oficiais e atualizar árvore do catálogo de forma atômica.
- Runtime confirmado por HA MCP: Media Bridge 0.1.0 `started`; token FileBrowser e chave da ponte vazios; ainda safe mode. A versão 0.1.1 não está publicada nem instalada.
- Nenhuma foto/pasta do acervo foi alterada.
- **Próximo passo:** exportação controlada da candidata 0.1.1 para `mmcromero/hassio-addons/media-bridge/`, após autorização de publicação aplicável; depois `check_updates`, conferir versão disponível e `update` pelo Supervisor para executar build/testes. Homologar a purga somente com arquivo de teste dentro da cópia.
- A exclusão continua autônoma: a automação chama a purga dos itens previamente decididos como descartáveis; não há etapa manual de exclusão item a item pelo proprietário.


## Publicação e instalação Media Bridge 0.1.1 — 28/11/2026
- Autorização expressa do proprietário recebida nesta conversa para publicar a candidata 0.1.1 e instalar pelo fluxo rápido do `mmcromero/hassio-addons`.
- Fonte privada: branch `desenvolvimento`; código publicado com blobs `service.py=2bbc779b956e9e1ff9ba955d8b8f1d2aa918c38f`, `test_service.py=a68853dba47716f430885c32107043c4f58e4ba9`, `entrypoint.py=3f66bc6cc6fdb5d309702612ae4e811730a189b4`.
- Catálogo `mmcromero/hassio-addons:main/media-bridge`: commit de pacote `08f06cb05a0500b6c134e0ac3ba9d50d07c6241e`; commit de alinhamento documental `480c7004a5776c060f33c8f5ce1477877fd82213`. Registry atualizado com `media-bridge`; assets oficiais icon/logo preservados.
- Supervisor `check_updates` reconheceu versão disponível 0.1.1 no slug `45c28620_umdoislab_media_bridge`; `update` concluiu com sucesso.
- Build ARM64 confirmado pelo log do Supervisor: `Build 45c28620/aarch64-addon-umdoislab_media_bridge:0.1.1 done`. O Dockerfile encadeia `py_compile` e `python3 -m unittest -v`; conclusão do build confirma sucesso dos dois comandos e da suíte (25 métodos definidos).
- Estado instalado confirmado: versão 0.1.1, `started`, `update_available=false`. Supervisor registrou `successfully updated`.
- `GET /health` pela porta interna 8090: HTTP 200, `configured=false`. Token FileBrowser e chave da ponte permanecem vazios; safe mode preservado.
- Segurança confirmada: porta 8090 sem host mapping; Ingress=false; host_network=false; sem privilégios e sem mounts.
- **Não executado ainda:** configuração de segredos; validação autenticada da identidade e escopo no FileBrowser; teste de criação/movimentação/quarentena/purga com arquivo descartável de teste. Não iniciar processamento do acervo até esses testes.
- **Dados do acervo:** nenhuma foto ou pasta foi alterada/excluída nesta entrega.
- **Próxima ação objetiva:** concluir a configuração protegida do token FileBrowser e da chave da ponte; validar identidade `catalogo-bridge` e escopo exclusivo; executar teste completo com arquivo sintético/descartável criado dentro da cópia, incluindo quarentena e purga, e conferir o JSONL de auditoria. Depois disso, habilitar o fluxo de classificação do catálogo.


## Configuração autenticada e validação inicial do Media Bridge — 29/11/2026
- Proprietário criou a conta FileBrowser `catalogo-bridge` e token API; token foi salvo diretamente no campo protegido `filebrowser_api_token` do add-on. Não foi compartilhado na conversa nem registrado no Git.
- Chave exclusiva da ponte já configurada no segredo protegido `bridge_api_key`.
- Supervisor reiniciou o Media Bridge 0.1.1; `GET /health` retornou HTTP 200 e `configured=true`.
- Log do add-on confirmou `identity_verified`: username `catalogo-bridge`, scope `/MIDIAS2/UMDOISLAB-ACERVO`, delete=true.
- Primeiro teste `GET /v1/items` falhou com HTTP 502 porque a opção `filebrowser_source=default` não correspondia ao identificador real. FileBrowser Quantum registra a fonte como `Default` (D maiúsculo). Corrigida a opção runtime para `Default`; não foi necessário rebuild.
- Após correção: `GET /v1/items` HTTP 200 na raiz, em `Produtos UmDois3D` e `Umdoislab - Brincos`. A pasta `Fotos de 2025` tem 2.950 entradas; resposta integral excede limite de 50 KB do proxy, portanto inventário deve paginar/consultar subpastas ou processar em lotes.
- `GET /v1/metadata` HTTP 200 para JPEG em `Produtos UmDois3D`: tipo image/jpeg, 299.008 bytes, preview disponível.
- `GET /v1/preview` HTTP 200: miniatura JPEG de 6.255 bytes recuperada e visualizada.
- `POST /v1/folders` em dry-run e `POST /v1/quarantine` em dry-run retornaram HTTP 200 e planos corretos; nenhum efeito colateral.
- **Nenhuma foto/pasta do acervo foi criada, movida, renomeada ou excluída.**
- Correção permanente pendente: atualizar o default de `filebrowser_source` de `default` para `Default` no catálogo e publicar em versão futura; a alteração já foi registrada no branch de desenvolvimento.
- **Estado:** ponte autenticada e leitura/preview validados; dry-runs validados. Ainda não executado: operações reais de escrita com arquivo sintético de teste, conferência do JSONL de auditoria, inventário completo e classificação do acervo.
- **Próxima ação:** corrigir o valor default da fonte no código e no pacote de catálogo, preparar uma candidata com versionamento adequado; depois executar um ciclo de teste com arquivo sintético criado dentro da cópia (criação, movimentação, quarentena e purga), conferindo SHA-256 e auditoria. Não iniciar ainda a organização em massa.


## Teste operacional curto — bloqueio identificado e correção em desenvolvimento (29/11/2026)
- Proprietário pediu reduzir o ciclo de testes e evitar uma bateria sintética longa.
- Teste de criação real da pasta `_TESTE_OPERACIONAL` concluído via ponte (HTTP 200). Pasta vazia de teste permanece na raiz da cópia; não contém arquivos.
- Tentativa de movimentar uma foto existente foi bloqueada antes da movimentação: FileBrowser retorna `type=image/jpeg` para fotos e `type=application/json` para sidecars, enquanto a ponte aceitava somente `type=file`. Nenhuma foto foi movida ou perdida.
- Confirmado por metadados: diretório retorna `type=directory`; arquivos retornam seu MIME type. Corrigido o guard em `addon/service.py` para rejeitar somente diretórios; testes unitários ajustados para simular `image/jpeg`; documentação atualizada.
- Commits: correção `c3bbe6ad9ac8f0fb9d3ea1e53d46bc1925cde197`; teste e documentação atualizados em commits subsequentes.
- Ainda não foi feito novo build/instalação com a correção. A versão instalada 0.1.1 continua com o defeito; não repetir operação de movimentação nela.
- Nenhum arquivo do acervo foi movido, colocado em quarentena ou excluído. O único resíduo de teste é a pasta vazia `_TESTE_OPERACIONAL`.
- Próximo passo mínimo: validar a correção por suíte no build ARM64 de uma nova candidata; após instalação, executar um ciclo reversível com uma foto existente (mover e restaurar, hash SHA-256 conferido). Purga definitiva permanece sem execução real para não apagar uma foto útil apenas para teste.


## Publicação autorizada — candidata Media Bridge 0.1.2 (29/11/2026)
- Proprietário autorizou expressamente a publicação da candidata 0.1.2 e instalação pela esteira rápida descrita em `mmcromero/hassio-addons/CONTRIBUTING.md`.
- Fonte canônica corrigida: `bridge/service.py` e `bridge/test_service.py`; espelhos `addon/service.py` e `addon/test_service.py` sincronizados byte a byte.
- Correção do guard de arquivo: FileBrowser Quantum usa MIME type em `type` para arquivos (ex.: `image/jpeg`, `application/json`) e `directory` para pastas; rejeitar somente `directory`.
- Manifesto de fonte atualizado para `0.1.2`, mantendo `filebrowser_source: Default`, slug e identidade do add-on.
- Dockerfile executa `py_compile` e `unittest` durante o build no Supervisor ARM64.
- Nenhuma foto do acervo foi movida ou excluída. A pasta vazia `_TESTE_OPERACIONAL` permanece; não contém mídia.
- Próxima etapa imediata: exportar somente o pacote para `hassio-addons/main/media-bridge`, validar diff e hashes dos assets; depois `check_updates`, `update`, confirmar build ARM64 e executar um único teste reversível de mover/restaurar um arquivo do acervo com SHA-256.
- Não executar purga real de foto durante este teste.


## Correção do primeiro build 0.1.2 — 29/11/2026
- O build ARM64 da candidata 0.1.2 falhou em 1 de 25 testes: `test_purge_quarantine_applies_and_verifies_absence`.
- A falha revelou que a correção MIME havia sido aplicada ao fluxo de movimentação, mas não ao guard específico da purga; o guard ainda exigia `type=file`.
- Corrigido também o guard de purga para aceitar MIME types de arquivo e rejeitar somente `directory`. Código canônico atualizado em `bridge/service.py` e espelho sincronizado em `addon/service.py`.
- Build inicial falhou; versão instalada permanece 0.1.1. Não houve alteração em fotos.
- Próxima ação: republicar o pacote 0.1.2 corrigido no mesmo diretório de catálogo (ainda não instalado), atualizar metadados e repetir o build ARM64 pelo Supervisor uma única vez.


## Media Bridge 0.1.2 instalada e operação reversível aprovada — 29/11/2026
- Publicação no catálogo `mmcromero/hassio-addons:main/media-bridge`: commit inicial da candidata `765d00b55cc112efe5a2b9e36abe4fa0d39c783a`; correção adicional do guard de purga `88956ffebe7cef175482cc3b862e05939399756e`.
- Assets oficiais preservados: icon `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a`; logo `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- Primeiro build 0.1.2 falhou em 1/25 testes porque o guard da purga ainda comparava MIME type com o literal `file`. Corrigido também esse guard; nenhuma foto foi alterada nessa tentativa.
- Build ARM64 repetido pelo Supervisor e concluído: log `Build 45c28620/aarch64-addon-umdoislab_media_bridge:0.1.2 done`; Dockerfile executou `py_compile` e `python3 -m unittest -v` sem erro (25 testes).
- Instalação confirmada: versão `0.1.2`, estado `started`, `update_available=false`. Credenciais preservadas nos campos protegidos; fonte `Default`.
- `GET /health`: HTTP 200, `configured=true`.
- Teste operacional mínimo: foto `Produtos UmDois3D/IMG_20240205_172210198_PORTRAIT~2.jpg` (299.008 bytes) movida para `_TESTE_OPERACIONAL/` e restaurada ao caminho original. Ambas as operações retornaram HTTP 200 e o mesmo SHA-256 `15e22ea85ce5a8f1fa3b2bec765bf856a531672389e1440f9845fd0ee16f0022`.
- Metadados finais confirmam arquivo no caminho original, tamanho 299.008 bytes, tipo `image/jpeg` e preview disponível. A pasta `_TESTE_OPERACIONAL` ficou vazia.
- Nenhuma foto foi excluída. Não foi executada purga definitiva de mídia real.
- **Estado:** ponte instalada e autenticada; listagem, metadata, preview, criação de pasta, movimentação real reversível e integridade SHA-256 validados. Quarentena foi validada em dry-run e por suíte unitária; purga real não foi exercitada para não apagar uma foto útil.
- **Próxima etapa:** iniciar inventário do acervo em lotes, classificar imagens relacionadas à Umdoislab e propor taxonomia/categorias. Movimentar em lotes com SHA-256; quarentena para descartes e purga automatizada somente após classificação/decisão. Não começar exclusão em massa.



## Retomada — sondagem do acervo e busca indexada em desenvolvimento (29/11/2026)
- Ativação nesta conversa: `GOV-ACT-001 v2.52` e `GOV-STD-001 v1.5` consultadas; normas de comunicação, evidência, continuidade e esteira aplicadas.
- Media Bridge 0.1.2 confirmado instalado e validado na conversa anterior; nenhuma alteração no runtime durante esta sondagem.
- Consulta somente leitura à raiz `MIDIAS2/UMDOISLAB-ACERVO`: nove pastas com 12.903 arquivos, mais 10 MP4 na raiz; total observado 12.913. Contagens por tipo: 5.447 imagens, 1.224 vídeos, 6.242 arquivos JSON. Tabela detalhada em `docs/INVENTARIO-TECNICO-001.md`.
- As nove pastas consultadas são planas (nenhuma subpasta retornada); `_TESTE_OPERACIONAL` está vazia.
- Pré-visualizações reais: amostras de produtos 3D em `Produtos UmDois3D`, brincos em `Umdoislab - Brincos` e componentes/peças em `Umdoislab`. Nenhuma classificação em massa inferida.
- Respostas completas das pastas grandes excedem 50 KB do proxy; transformação local permitiu contar e amostrar sem mutação.
- **Nenhum arquivo do acervo foi alterado**: inventário, preview e listagens foram somente leitura.
- Implementada em `desenvolvimento` a candidata de endpoint somente leitura `GET /v1/search`, usando o índice FileBrowser Quantum e respeitando o escopo técnico. Retorna metadados e permite paginação pelo HA MCP. Espelhos `bridge/` e `addon/` sincronizados.
- Código/testes: service blob `29589bce091258524f1c927e6973df04af22f351`; tests blob `70bdac97a93d08d21980066d0c41fe90e0bc8cda`; 29 testes definidos. **Ainda não executados**; clone local falhou por DNS no executor, não por erro do código.
- Manifesto de desenvolvimento preparado como versão 0.1.3. A versão 0.1.2 instalada permanece intacta; candidata não publicada nem instalada.
- Próxima ação: revisar o contrato e o teste da nova rota, validar a suíte/build no Supervisor após autorização de publicação; em seguida obter inventário detalhado por páginas. Manter todas as operações do acervo em somente leitura.


## Inventário inicial concluído via n8n — decisão de simplificação (29/11/2026)
- Proprietário cadastrou a credencial protegida X-Bridge-Key no n8n (httpHeaderAuth). A credencial existente foi vinculada ao nó HTTP Request; nenhum segredo foi registrado no código ou no Git.
- Workflow temporário de prova: LAB — Media Bridge — teste de listagem Fotos 2025, ID nrnnVxPLKor6KmSk. Mantido manual e inativo; não publicado.
- Consultas autenticadas diretas GET /v1/items foram executadas na raiz e em todas as nove pastas de conteúdo, além da pasta de teste vazia. Fotos de 2025 retornou 2.950 nomes integralmente em cerca de 5 segundos.
- Totais revalidados: 12.903 arquivos nas nove pastas + 10 MP4 diretamente na raiz = 12.913; 5.447 imagens, 1.224 vídeos e 6.242 JSON. A distribuição por pasta e as execuções n8n estão registradas em docs/INVENTARIO-TECNICO-001.md, seção 12.
- **Causa raiz do impedimento anterior:** o limite de aproximadamente 50 KB era do retorno do proxy MCP. Não era limite da ponte ou da listagem FileBrowser. O acesso direto autenticado pelo n8n contorna esse gargalo sem modificar a infraestrutura.
- **Decisão:** não publicar a candidata Media Bridge 0.1.3 para resolver esse problema. A listagem autenticada via n8n atende ao inventário inicial; manter a candidata sem publicação e reconsiderá-la somente se surgir necessidade real.
- **Estado do acervo:** somente leitura. Nenhum arquivo criado, movido, renomeado, colocado em quarentena ou excluído durante o inventário.
- **Próxima etapa:** produzir o manifesto detalhado (caminho, tamanho, datas e tipo), preservar e parear os JSON sidecars, e preparar classificação visual/comercial. Não excluir automaticamente nem classificar casos ambíguos.


## Primeira execução de trabalho sobre as mídias — 29/11/2026
- Ativação geral/Governança: GOV-ACT-001 v2.52 e GOV-STD-001 v1.5 consultadas. Fonte de contexto redireciona para Governança Master; mapa e norma foram lidos.
- Saiu da fase de preparação: workflow n8n manual/inativo `UmDoisLab — Inventário de metadados (somente leitura)` (`TXUvWiMJ687Hjueo`) executou com sucesso a coleta individual dos 2.950 itens de `Fotos de 2025` (988 JPG, 2 DNG, 484 MP4, 1.476 JSON; 52.769.292.288 bytes / 49,15 GiB). Execução 41985, status success.
- Workflow n8n manual/inativo `UmDoisLab — Triagem visual inicial (Brincos)` (`aktW8tnjNAHFDyVB`) recuperou 12 previews reais e consultou seus metadados. As observações visuais foram registradas como sugestões pendentes de revisão, não como cadastro final de produto.
- Criada e conferida a Data Table `UmDoisLab_Acervo_Manifesto` (`SBJAgB7Rz8d1VHxn`): 2.962 linhas (2.950 Fotos de 2025 + 12 Umdoislab - Brincos), com metadados e colunas para triagem visual. Projeto n8n pessoal do proprietário.
- Os workflows permanecem manuais e inativos; credencial X-Bridge-Key é a existente, vinculada diretamente aos nós. Nenhum segredo em código.
- Ajuste operacional: futuras execuções do workflow de metadados limitadas a 100 itens por rodada. A execução 41985 já havia iniciado antes do limite e concluiu a pasta de 2025 inteira.
- Nenhuma mídia foi modificada ou excluída; JSON sidecars permanecem preservados e ainda não pareados.
- Próxima ação: ampliar a triagem visual e selecionar ativos comerciais em `Umdoislab - Brincos`, `Produtos UmDois3D` e `Umdoislab`. Não esperar a conclusão do inventário total para iniciar seleção e produção de conteúdo.
- Evidências detalhadas em `docs/INVENTARIO-TECNICO-001.md`, seção 14.


## Segunda amostra comercial — Produtos UmDois3D (29/11/2026)
- Workflow de triagem renomeado para `UmDoisLab — Triagem visual inicial (amostras comerciais)` (`aktW8tnjNAHFDyVB`), manual e inativo.
- 12 miniaturas reais de `Produtos UmDois3D` visualizadas; metadados dos 12 registros coletados (execuções 42031 e 42034).
- Amostra: personagens 3D estilizados tipo caveira/cérebro em variações de cor; três pares de arquivos com sufixo `-editada` e versão sem sufixo foram identificados como candidatos relacionados, sem declarar duplicidade nem escolher automaticamente.
- Mais 12 linhas gravadas no manifesto; total Data Table agora **2.974** (2.950 Fotos 2025 + 12 Brincos + 12 Produtos UmDois3D).
- Classificações permanecem sugestões pendentes de revisão; nenhum arquivo do acervo foi modificado.
- Próxima frente: seguir amostragem visual da pasta `Umdoislab` e ampliar a triagem dos produtos já identificados para preparar material de catálogo.
- Evidências detalhadas em `docs/INVENTARIO-TECNICO-001.md`, seção 15.


## Terceira amostra comercial — Umdoislab (29/11/2026)
- 12 imagens reais de `Umdoislab` recuperadas e inspecionadas (previews execução 42042); metadados coletados e persistidos (execução 42046).
- A amostra identifica material comercial de estandes/feiras, identidade visual UmDois 3D, expositores de loja e bastidores de componentes/ferramentas.
- Variações de enquadramento e arquivo `-editada` foram marcados para comparação; sem deduplicação ou escolha automática.
- Data Table `UmDoisLab_Acervo_Manifesto` totaliza **2.986 linhas**; todas as sugestões visuais permanecem pendentes de revisão.
- Nenhum arquivo foi alterado ou excluído. Detalhes em `docs/INVENTARIO-TECNICO-001.md`, seção 16.
- Próximo passo: usar esta triagem para selecionar um primeiro conjunto de fotos de catálogo e de presença comercial, e ampliar a análise somente onde ela agrega valor. Não esperar inventário total.


## Shortlist editorial inicial (29/11/2026)
- Com base nas 36 imagens amostradas e nos metadados de tamanho original, foi montada uma shortlist de nove candidatos para revisão em resolução integral: quatro brincos de modelos distintos, dois personagens 3D e três fotos de estande/feira/mostruário.
- A lista e os motivos estão em `docs/INVENTARIO-TECNICO-001.md`, seção 17. É apenas recomendação de revisão; não há seleção final, cadastro de SKU ou autorização de publicação.
- Total do manifesto permanece **2.986 linhas**. Nenhum arquivo foi alterado.
- Próxima ação objetiva: comparar em resolução integral os nove candidatos e fechar o primeiro pacote de imagens utilizáveis para catálogo e conteúdo comercial.


## Estratégia principal aprovada — triagem de relevância antes das categorias (29/11/2026)
- Proprietário esclareceu que miniaturas 3D são o produto principal da 1-2 Lab; brincos são subproduto. Dentro de miniaturas haverá categorias posteriores (capas de isqueiro, deschavadores, porta-baseado, kits, cinzeiros etc.), mas não devem ser antecipadas nesta etapa.
- Hierarquia aprovada: (1) classificar cada mídia como `1-2_LAB`, `NAO_INTERESSA` ou `REVISAR`; (2) somente para o material relevante, atribuir grupo principal `MINIATURAS_3D`, `BRINCOS` ou `INSTITUCIONAL`; (3) depois refinar subcategorias de miniaturas.
- `NAO_INTERESSA` nunca autoriza exclusão automática. O proprietário fará revisão visual manual antes de qualquer eliminação. Originais e sidecars ficam intactos.
- Data Table ganhou colunas `relevance_class`, `relevance_confidence`, `relevance_reason`, `top_group`, `review_status`.
- Workflow manual/inativo `aktW8tnjNAHFDyVB` passou a amostrar `Fotos de 2025`. Três lotes de 12 imagens foram visualizados e classificados com metadados: execuções 42130, 42138 e 42144. Persistência confirmada: 36 novas linhas com revisão humana pendente.
- Resultado dos 36: 7 `1-2_LAB`, 23 `NAO_INTERESSA`, 6 `REVISAR`. Sugestões de grupo: 7 miniaturas 3D, 3 institucionais, 2 brincos/acessórios em revisão e 24 fora do escopo. Amostras incluem documentos pessoais/etiquetas com dados privados; não reproduzir nem usar em conteúdo.
- Nenhum arquivo do acervo foi alterado, movido ou excluído. Classificações são propostas visuais, não decisões finais.
- Próxima ação: continuar triagem ampla por lotes em `Fotos de 2025`; somente depois separar categorias internas de miniaturas.
- Evidências: `docs/INVENTARIO-TECNICO-001.md`, seção 18.


## Triagem ampla automatizada — Gemini e checkpoints (29/11/2026)

### Decisão e execução
- O proprietário autorizou o uso da credencial Google Gemini já existente no n8n. **Não foi autorizada cobrança, upgrade ou ativação de plano pago.**
- Workflow `UmDoisLab — Triagem de relevância do acervo` (`aktW8tnjNAHFDyVB`) está **ATIVO**: [abrir workflow](http://homeassistant.local:5678/workflow/aktW8tnjNAHFDyVB).
- A classificação mantém a hierarquia aprovada: `1-2_LAB`, `NAO_INTERESSA` ou `REVISAR`; para itens relevantes, grupo `MINIATURAS_3D`, `BRINCOS` ou `INSTITUCIONAL`. Toda sugestão permanece com revisão humana pendente.
- A etapa visual foi configurada para reunir até 20 miniaturas em uma única chamada multimodal Gemini, identificando cada resultado pelo ID da linha. **A primeira execução agendada desse novo formato ainda precisa validar a agregação de múltiplas imagens ponta a ponta.**
- Gatilho visual: a cada 3 horas, até 20 imagens por chamada. A cota observada da credencial é Free Tier, 20 chamadas/dia; a cadência usa no máximo 8 chamadas/dia (até 160 imagens/dia), estimativa de aproximadamente 6–7 dias para as 1.024 imagens pendentes, se não houver falhas.
- Gatilho auxiliar independente: a cada 15 minutos, até 100 JSON e 50 MP4 por execução. JSON não é enviado ao Gemini; vídeos ficam em `REVISAR` para uma etapa própria.

### Evidências, limites e correções
- Teste real Gemini: duas imagens de amostra foram analisadas e persistidas como sugestões. Uma tentativa posterior de lote com chamadas individuais atingiu a cota gratuita na 19ª chamada; 18 chamadas daquela execução não geraram persistência parcial. O fluxo foi redesenhado para uma chamada por lote de até 20 imagens.
- Um teste identificou que filtros com condição padrão OR e atualizações por caminho poderiam atingir registros duplicados. A execução foi interrompida ao terminar; os registros afetados foram restaurados a partir das execuções históricas. **Todas as gravações agora usam o ID único da linha, nunca `asset_path` como chave.**
- Foram identificadas 36 linhas históricas com caminhos repetidos, criadas durante as amostragens anteriores. Permanecem preservadas para auditoria; não foram excluídas.
- Sidecars JSON devem ser pareados com a mídia correspondente. 202 registros JSON estão em `REVISAR` / `ARQUIVO_AUXILIAR`, não em `NAO_INTERESSA`. Nenhum sidecar foi apagado ou movido.
- 102 MP4 estão em `REVISAR` / `VIDEO_PARA_ANALISE`; nenhum vídeo foi enviado ao Gemini nesta etapa.
- Contagem verificada na Data Table em 29/11/2026, 05:14 UTC: **1.024 imagens pendentes, 1.274 JSON pendentes, 382 MP4 pendentes**; 202 JSON em revisão de pareamento e 102 vídeos em revisão específica. A tabela contém 3.022 linhas, incluindo as 36 linhas históricas duplicadas já identificadas.
- Nenhum original foi movido, renomeado, sobrescrito, colocado em quarentena ou excluído. A automação altera apenas campos de sugestão/revisão na Data Table.

### Retomada
- Não é necessário pedir “continuar” a cada lote: os gatilhos n8n retomam os registros ainda sem classificação.
- Próxima verificação: conferir a primeira execução visual agendada após a renovação da cota, validar o retorno de até 20 IDs e reconciliar a quantidade de pendências.
- O workflow segue em segundo plano; o assistente não envia mensagens espontâneas quando terminar. Ao retornar, consultar o status do workflow e os contadores da Data Table.


## 20. Galeria visual integrada — candidata 0.1.4 (29/11/2026)

### Entrega implementada na branch desenvolvimento
- Adicionada a interface mobile-first em addon/web/index.html e bridge/web/index.html.
- O Gerenciador agora serve a galeria pela própria aplicação e pelo Home Assistant Ingress (porta interna 8090; ingress_entry omitido).
- A fronteira do Ingress valida o peer Supervisor 172.30.32.2 e o cabeçalho X-Ingress-Path dinâmico; o navegador não recebe nem armazena X-Bridge-Key.
- Navegação por pastas do acervo: Fotos de 2023, 2024, 2025, 2026, Produtos UmDois3D, Umdoislab - Brincos, Umdoislab, Sem título e Sem título(1).
- Miniaturas sob demanda, filtro local por nome/status, visualização ampliada e carregamento progressivo de 60 fotos.
- Revisão humana: 1-2_LAB, NAO_INTERESSA e REVISAR. Para 1-2_LAB é obrigatório escolher MINIATURAS_3D, BRINCOS ou INSTITUCIONAL.
- Decisões persistidas em /data/reviews.jsonl, append-only, modo 0600. O último evento por caminho é exibido na galeria.
- A galeria não move, renomeia, coloca em quarentena nem exclui arquivos. As operações de arquivo continuam protegidas pela chave privada e não são chamadas pela interface.
- As decisões da galeria ainda não importam automaticamente as sugestões preexistentes da Data Table n8n; a interface inicia com o estado de revisão próprio e não usa n8n para exibir ou revisar fotos.

### Validação pendente
- Testes unitários novos adicionados para persistência/validação de decisões e entrega do HTML.
- O build Docker do add-on executa py_compile e unittest; o resultado ARM64 do Supervisor ainda precisa ser observado após exportação autorizada.
- Homologação visual pelo botão Abrir interface do Home Assistant ainda pendente.
- Nenhuma imagem foi movida ou excluída nesta implementação.

### Commit de desenvolvimento
- f22409c71ad721e8f93ef187c72424e19b1593b0 — feat(media): add integrated photo review gallery


## 21. Correção pós-build da galeria — candidata 0.1.5 (29/11/2026)
- Publicação inicial 0.1.4 no catálogo foi reconhecida pelo Supervisor, mas o build ARM64 falhou na suíte: 35 testes, 5 falhas e 1 erro.
- Evidências: validação de busca não ocorria antes do cliente simulado; ReviewStore gravava literal \\n em vez de separador LF; modo seguro retornava 403 antes de 503 nas rotas sem configuração.
- Corrigido MediaBridge.search para validar caminho, consulta, limite e filtros; corrigido separador LF no JSONL; corrigida ordem de resposta safe-mode.
- Versão elevada para 0.1.5 para evitar reutilizar a versão com build falho. Alterações aplicadas em addon/service.py e bridge/service.py; manifesto atualizado.
- Commit de código da correção: 53a74cd039dc728f5103ccbe969f5419ab54a575.
- Build ARM64 0.1.5 ainda pendente. Nenhum arquivo do acervo foi alterado.


## 22. Correção de listagem da galeria — candidata 0.1.7 (29/11/2026)
- Versão 0.1.6 instalada e iniciada; Ingress ativo na porta 8090.
- Página da galeria respondeu HTTP 200 pelo proxy Ingress. Preview real de Fotos de 2025 respondeu HTTP 200, image/jpeg, 12.537 bytes.
- A listagem da pasta Fotos de 2025 respondeu HTTP 200 com 2.950 nomes na propriedade files (strings). A UI anterior esperava objetos e filtrava todos os itens; contagem exibida como zero.
- Corrigida a normalização de raw.files para itens {name}; manifesto elevado a 0.1.7. Commit e build pendentes.
- Nenhuma imagem foi alterada.


## 23. Galeria 0.1.7 — build e smoke test aprovados (29/11/2026)
- Catálogo hassio-addons/main/media-bridge atualizado para 0.1.7; commit de código/manifesto `de79e51e55e9c41af9158eb2d8540ea44516160d`; documentação de pacote atualizada no commit `05e25cd264fdb48c4988a154b6009f2d9fa8947e`.
- Supervisor instalou 0.1.7 no Raspberry Pi 4 ARM64: build `45c28620/aarch64-addon-umdoislab_media_bridge:0.1.7 done`; Dockerfile executou py_compile e unittest; build concluído sem erro (35 testes).
- Add-on instalado `0.1.7`, estado started, update_available=false; Ingress ativo na porta 8090.
- Smoke test Ingress: GET / retornou HTTP 200 text/html.
- GET /v1/items?path=Fotos de 2025 retornou HTTP 200; FileBrowser listou 2.950 nomes, dos quais 990 imagens por extensão.
- GET /v1/preview para JPEG real retornou HTTP 200, image/jpeg, 12.537 bytes.
- GET /v1/reviews retornou objeto vazio, confirmando que ainda não há decisões humanas persistidas na galeria.
- Nenhuma foto foi movida, renomeada, colocada em quarentena ou excluída.
- Estado: galeria publicada, instalada e com endpoints de navegação/preview respondendo. Homologação visual humana e teste de gravação de uma decisão ainda pendentes.
- Próxima ação do proprietário: abrir o app pelo botão Abrir interface e conferir as miniaturas; iniciar revisão apenas quando a visualização estiver adequada.


## 24. Integração efetiva galeria ↔ n8n — candidata 0.1.8 (29/11/2026)
- API n8n criada e publicada: workflow `wFuv1XubyU7IQxOo`, com GET de sugestões e POST de decisão humana, ambos autenticados pela credencial X-Bridge-Key existente.
- GET testado manualmente contra a Data Table: 636 registros com sugestão, agrupados em 600 fotografias; IDs pendentes retornados por fotografia.
- POST testado no caminho de ausência de registros: respondeu 409 controlado, sem alterar a Data Table.
- Media Bridge recebe novo cliente interno para consultar a API n8n e encaminhar decisões; chave nunca vai ao navegador.
- UI exibe sugestão, confiança, justificativa e observações; confirmação de Fase 1 sem seleção de grupo.
- Decisões são atualizadas por ID, não por asset_path, preservando os campos de IA.
- Workflow de triagem em massa permanece desativado; nenhuma chamada de IA adicional foi iniciada.
- Build ARM64, smoke test de leitura real pelo add-on e teste de gravação positiva ainda pendentes.


## 25. Correção da conexão interna com n8n — candidata 0.1.9 (29/11/2026)
- A API publicada do n8n respondeu 403 mesmo após remover a credencial X-Bridge-Key inválida; o teste interno confirmou que essa credencial não autentica na instância atual (`Authorization data is wrong!`).
- Como não há ferramenta disponível para criar/atualizar credenciais n8n nesta sessão e não é seguro copiar segredos, os webhooks foram restringidos por IP (`172.30.33.27`, IP atual do Media Bridge) e removida a dependência da credencial.
- Evidência Supervisor: n8n tem container port `80/tcp` mapeado para host port 5678. A ponte estava chamando a porta host 5678, passando pelo NAT; 0.1.9 corrige para `http://a0d7b954-n8n:80/webhook` para comunicação direta na rede dos add-ons.
- API GET/POST já testadas no n8n manualmente; o POST sem registros responde 409 sem mutar a tabela. A leitura real pela ponte depende da validação pós-instalação 0.1.9.
