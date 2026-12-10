## 0.1.41 — 10/12/2026

- Fonte estável: `3a3e60bd293a0a4fc3bbe696b47e42a82b36309e` (PR #40). O código, os testes, a interface e o Dockerfile são byte a byte idênticos à candidata instalada e homologada. Foram rodados 67 testes em cada espelho, com sintaxe Python e JavaScript verificada.
- Distribuição: compilação no Supervisor como contingência documentada no repositório de origem. O Publicador OCI não aceita a tag estável sem sufixo; o Dockerfile e o digest da base são os mesmos já compilados para ARM64 e AMD64 na Forja. Sem alteração de serviços, credenciais, permissões, dados ou arquivos da Central Instagram.
- A instalação e a verificação de runtime da versão estável são registradas separadamente após o update.

---

## 0.1.41-rc.1 — download de originais de Produtos

- Fonte testada: `0941bde9f1c662e7fb756fba8c6f4cb95a985da2`. Os blobs do código coincidem com os da RC `7dd71809226f77f88b4ecf5aa82cdede9fd38773` (PR #39).
- Forja: candidato `080cfd8af158bae352bb99d6402575f9`, job `2aaa568662e24b83a03f6c6574fcdf14`; proveniência verificada, result=passed, linux/amd64+linux/arm64.
- Registro privado: `ghcr.io/mmcromero/gerenciador-de-midias:0.1.41-rc.1`; índice `sha256:f737485fab714186c7262f97dc14d52589f1cf04de8ede55170a3721b7f664c3`.
- Assets oficiais do catálogo preservados sem alteração; Ingress e permissões existentes mantidos. Homologação funcional da transferência ainda não concluída.

---

## 0.1.40-rc.1 — autoplay opcional no visualizador (04/12/2026)

- Código-fonte: `mmcromero/gerenciador-de-midias`, commit testado `fe3361c24a053bfb00367d2bad7c7fcc2c8a145e`; PR #38 incorporada à `release-candidate` no merge `957a555556cb6ecdc79a669100c6d9ab765ceeaf`. Os arquivos de execução `addon/` foram conferidos contra o commit usado no build; sem divergências.
- Build OCI offline ARM64/AMD64: job `422c5dc0cffd46eda4c3473c3254cbca`, candidato `dfb71a78a6452e011e29bd835a6e13ff`, plano `f0144853e21f36176480b63abb9f60e2366f51fe3707dccb775427d696aeb072`; proveniência `passed`. Dockerfile executou `py_compile` e `python3 -m unittest -v`; 65 testes PASS.
- Imagem privada publicada: `ghcr.io/mmcromero/gerenciador-de-midias:0.1.40-rc.1`; índice multiarch `sha256:4cd7360911fe977739693c2a81059d449696f99a14c1a7bed55e94b87fd945ec`.
- Manifestos: AMD64 `sha256:c94aa0b4745ac45b4e5db0129aff51749758c1842b54fda1a531b91098cae126`; ARM64 `sha256:2526006bf8afb7ca0674a0398b95451ba53e46bf85b5931b35de9cf50c089796`. Provenance SHA-256 `f5deb7181eda0add768095e7c3788f4b280a2288970f52c1fbc927792dced4a3`.
- Checkbox Autoplay desmarcado por padrão. Ao navegar por botão ou seta do teclado para um vídeo, inicia `play()` na mesma interação do usuário; imagens não são reproduzidas. A abertura inicial não dá play. Se o navegador bloquear, a interface orienta iniciar pelo controle do player. Preferência mantida apenas enquanto a página está aberta.
- Mantidos visualizador quase fullscreen, pausa das miniaturas e antecipação limitada dos vídeos vizinhos. Nenhuma mídia, classificação, credencial ou permissão foi alterada.
- Instalação no Home Assistant e aceite visual do proprietário ainda pendentes neste checkpoint.

---

## 0.1.39-rc.1 — visualizador amplo e carregamento otimizado (04/12/2026)

- Fonte do build: `mmcromero/gerenciador-de-midias`, branch `desenvolvimento`, commit `72f39b1bdde8c9c86e5819b2cbc6ba53cf5f499c`. Promovida pela PR #37 à branch `release-candidate`, merge commit `231164f44463c3e5d5f8ea3afef5f80cadd72d1a`. Os arquivos de execução em `addon/` foram conferidos contra o commit usado no build; a única diferença é o documento `addon/PROVENANCE.md`, fora da imagem.
- Forja OCI offline: job `ed6090f5f00f431d8d22fd1dc2ce3db5`, candidato `9d066bfb132be118677a8ead79226b7f`, plano `c6e7b1369954db33cb52ddf3a06fcfa4ce824ef895339a347007042858e6b621`; rede desabilitada. Build Dockerfile concluído com resultado `passed`, incluindo `py_compile` e `python3 -m unittest -v`.
- Export/import local e publicação GHCR PASS. Imagem privada `ghcr.io/mmcromero/gerenciador-de-midias:0.1.39-rc.1`; índice `sha256:cc04817a58714882cb631da77cc316cfe3907534a2518181a32ede6e11631857`.
- Manifestos: AMD64 `sha256:af3a57913f2e0b74713602f0fbff1e640dc9d4d62dbe36f9a0019abdc384f9b6`; ARM64 `sha256:b89a34b3bbdc87d1cafd7497ab4ab4a0c7b6e7e183f1da0aa5efc9b587f0ccca`. Provenance SHA-256 `1d74502661aa3bf0f4f58e2e977f0b89ffd2d388b08ba543b0bfe5fb9642437a`.
- Modal quase em tela cheia; miniaturas da Galeria pausadas durante visualização; metadados de no máximo dois vídeos vizinhos antecipados e reutilizados. Sem download antecipado integral, cópia persistente ou alteração de arquivos, classificações, credenciais e permissões.
- Instalada no Home Assistant em `0.1.39-rc.1`, estado `started`, sem update pendente; `GET /health` HTTP 200 `configured=true`; `GET /v2/libraries` HTTP 200; HTML servido confirma CSS e funções de otimização. Opções preservadas. Homologação visual manual desktop/mobile ainda pendente.

---

## 0.1.38-rc.1 — ajustes de UX na Galeria e no Tinder (04/12/2026)

- Fonte do build: `mmcromero/gerenciador-de-midias`, branch `desenvolvimento`, commit `5ea2a133379eee031f486cbbbc8c0466414a3f7d`. A atualização foi promovida à branch `release-candidate` pela PR #36, merge commit `1efdfbe7e5f0e66a27cd53ee14269d35df181732`. Os arquivos de execução em `addon/` são idênticos; a única diferença entre as árvores é o histórico documental `addon/PROVENANCE.md`, não copiado para a imagem.
- Forja OCI offline: job `b2152f813fc54fc8992ef36d483db28d`, candidato `3010d551527992f19873410574b3b0cc`, plano `94797e9d02f1272ecf2cbbcec40dbd1b11a7b3604499cadf2ff18fbcab4a11a9`; rede desabilitada. Build Dockerfile concluído com exit 0, incluindo `py_compile` e `python3 -m unittest -v`.
- Export/import local e publicação GHCR PASS. Imagem privada `ghcr.io/mmcromero/gerenciador-de-midias:0.1.38-rc.1`; índice `sha256:6994fca0c7ba3d9c52a75c5d55531e4dba79ea361c5dc4831fba1c37ac37827e`.
- Manifestos: AMD64 `sha256:c83a9efd05a839f3a9166dc1df031cb55b2406c938faf873088c542d27161643`; ARM64 `sha256:4701e5258be6c4f3257f12ef15959d9656faee13119084db4d98c8c5773dbde3`. Provenance SHA-256 `2c54b5c7f5c3d04c3de77b15cec49cb0a6bc1f43f882f6a7d3c4b15c0c36679f`.
- Candidata mantém opções, API, banco, categorias, permissões, arquivos e mídias originais. Nenhuma alteração de acervo executada. Instalação e teste manual no Home Assistant ainda pendentes.

---

# Proveniência — Media Bridge (histórico de releases)

## 0.1.37-rc.1 — perfil integrado (02/12/2026)

- Fonte testada `713a3856ec8cd908989b9a9ea56ca0282f66265a`; RC PR #35 `338388d05ac80408bddd1b58c47fc321240e334b`. Forja offline AMD64/ARM64 PASS job e482f0d5ff5542a5b83bc42b786ab0f1, candidato 7112485f8bb4c4d435cbe9ad6cf024f8, plano ab9ae5c38620bfab3f7c61a84c0cd7c18309cf503e519dc8d6c012097d477d92, provenance SHA 6b9c502fd9633e13f0f823e2de08aee79f507d3a533d130b2ab307b96abdbca2. Export/import local e publicação GHCR PASS.
- Imagem ghcr.io/mmcromero/gerenciador-de-midias:0.1.37-rc.1, índice sha256:3a5eaccaf2699c130cf9fc58a6ceb863a8ebc1833d137d5e7a883821f077afc3; AMD64 sha256:87aa5c5c6e601fe430edff096cb7a1d329eaf20491e616e13ccfb9dd68eadcdf, ARM64 sha256:7bc9173d5755fdf6d42401296af5faa67091939fb01d4340b969482a793be71d.
- Interface compartilhada /embedded/, allowlist v2 e handshake autenticado. Homologação real do navegador pendente. Sem alteração de arquivos ou dados.

---


## 0.1.36-rc.1 — tamanho lógico do streaming (02/12/2026)

- Fonte testada `95688c3b8c8e8c9d7966f6c990a823ccb3075731`; RC PR #34 `1c881ce735d92bc3a576a27c261489b5c3696f5d`. Manifesto de distribuição aponta para imagem pré-construída.
- Forja offline AMD64/ARM64 PASS job 4af80d7a7b164427bbdcedb9762c5b4b, candidato 2a3ea2224bcfe7cc32c70e8a33abf8df, plano 3253ac26cfbd3f7e5ad2d383738554bfe53ae2a35bce0bbda626d7431755e9d4, provenance SHA f7d8dbb58b7cb05cb09c5f7d63ae768bbe90a1474435fb0e7d874fb35fd00de1. Export/import local e publicação GHCR PASS.
- Imagem ghcr.io/mmcromero/gerenciador-de-midias:0.1.36-rc.1, índice sha256:b1874fcdf8ec9a9b558df8e7996686293a45df8890d765958ec85bb27fc807aa, AMD64 sha256:e7609f2726da8b30d33ec7af6e82f03520f435b0564cd71d662ec32a813f8c69, ARM64 sha256:fe6296deffea9531eb2cd1999f9d60ad0e8bc15e01eb57ccc605fff45ca3de14. Não compilar no Supervisor.
- Sondagem Range 0-0 da representação autenticada antes de validar intervalos. Sem alterações de arquivos ou classificações. Runtime a conferir.

---


## 0.1.35-rc.1 — streaming corrigido (02/12/2026)

- Fonte testada `dbb67f944ff1701b01f356e1d69b9fd857364b4c`; RC PR #33 `9a6aa4168667bcaeb05f0ab683d56f4cd4b6bbe3`. Delta posterior de documentação apenas. Manifesto de distribuição aponta para imagem pré-construída.
- Forja offline AMD64/ARM64 PASS job cf179e785a8440c4b2d72802819218a1, candidato ab6331478739c4e0c8fc4787b922b580, plano 7565509c7dd83058268ac2accb1ab7724a55725e68548a958cd54aa1c9e43246, provenance SHA 4bdaab018a1397a7ee4f141a4edd1db49e4c5f7fc681ff72c9abb2957e5807bf. Export/import local e publicação GHCR PASS. Store já importado por job anterior confirmado; não substituir store.
- Imagem ghcr.io/mmcromero/gerenciador-de-midias:0.1.35-rc.1, índice sha256:5da10d83d3dcc49428ba10bcfd0daebf63d9146c326824ec555e8ab866bde4ea, AMD64 sha256:597f31573c3ef5efb1b834a298a9b208594ff5e897edb0fd7f3fa6365b638eb2, ARM64 sha256:d363ff47e51a6e63e61912bae64bff46146a3df88a22860ef71c585ddeb70fe4. Não compilar no Supervisor.
- Corrige divergência de tamanho entre montagem e FileBrowser usando download autenticado canônico e Range validado. Sem alterações de arquivos ou classificações. Runtime a conferir.

---


## 0.1.34-rc.1 — vídeos (02/12/2026)

- Fonte testada `b6d97ca816113697af3a03c87f66e931a2f2bf99`; RC PR #32 `7f552aa2b24510f77f22ef57eb7a62307404f121`. Arquivos executáveis idênticos; manifesto de distribuição ajustado apenas para tag e imagem OCI.
- Forja build offline AMD64/ARM64 job af5cb79381ca45929ce9bff5779e90ad, candidato 7fba8661d2aeda32e90720d33c61cd06, plano 46aa7812267cd3d589feeb720c83ab6e6707dcac0632a67262bca52a7f2c24d7, provenance PASS SHA bc66ecc64475d6f901b14569b005efcb4c5f80e63bf1245dc4bbf45e426910de; export/import local verificados, publicação GHCR PASS.
- Imagem ghcr.io/mmcromero/gerenciador-de-midias:0.1.34-rc.1, índice sha256:481a3828cbb258a5b472b1385c1d2551ad9cc7a5cdc7b697f0bd06e5fc49ac2f; AMD64 sha256:c0741bcdb62e3250e4e9071ff46a54f1ae843cbbec500497bbc398dcbf02ab4b, ARM64 sha256:725fa1481260ba40861aaae4a554f5f13f0ed71c9ba6cea5f656f4aa3ab66b0d. Não compilar no Supervisor.
- Inventário de fotos e limpeza inalterados; vídeos em biblioteca independente; streaming Range, miniaturas e duração nativas do navegador, fallback download original sem transcodificação. Sem mudanças de mídia real.

---


## 0.1.33 — bibliotecas e Tinder de Categorias (02/12/2026)

- Fonte testada: `24e6b9a0e781447b34fa9a54b6e68970c3ecb7da`; RC PR #31 `57462d58319eec8ac51e6abc28eba466c8dd716e`. Arquivos de execução idênticos.
- Forja 01: candidato 9532e3f028c6825a2206c89cdda4495d; build offline amd64/arm64 job ede0c97e9ef84cfbb869f9e9e7b049e9, result=passed, provenance SHA 68b2aa556381f00a5da876b7dfb08a41666a34cd5398f9d13a465bb9884b4cdf; artefatos importados.
- Publicador OCI bloqueou prepare (publisher_guard_or_operation_failed); nenhuma publicação GHCR para a nova versão. Plano B e Actions indisponíveis para esta missão; contingência C no Supervisor registrada na Issue #1 antes da publicação. A evidência do piloto OCI 0.1.33-test.1 permanece abaixo.
- Configuração: /media e /share somente leitura, sem portas novas ou privilégios. Snapshot anterior 85b39328 confirmado no HA. Contagem imediatamente antes: 3.934 imagens, 617 categorias de produto, 20 pendentes. Nenhuma mídia alterada.
- service.py: blob ef725d2115ef32b5321d4c59b9c833ceb180b9ac
- web/index.html: blob 95dc47af68c3c2127cc0c5e4ec19dc6054c5f311
- test_service.py: blob 0c9a9c2676af88753884bd730d7e7566938b8919
- config.yaml: blob 2a94e2feb5195261ec1d5777eca9beeb0246a874
- CHANGELOG.md: blob bfc7ebc4b85de5d08ab32b98146ca0c98a75a4ab
- README.md: blob 09b209f3e8a17eb9e3fb7a3888952b08974f3ddd
- DOCS.md: blob 22fd5469bf9a19772ad5febb8e1b7a1d2619ec34
- Dockerfile: blob a94d47da829587d5163372cb27d026581389a588
- entrypoint.py: blob 41764e3dd66c9d7d4339ead187542a954c08986f
- Assets oficiais mantidos; JS syntax PASS; publicação/instalação/homologação runtime a conferir.

---


## Candidata 0.1.33-test.1 — homologação OCI (02/12/2026)

- Fonte: mmcromero/gerenciador-de-midias, desenvolvimento, `2b5701cf51acf13d97fb75a8d69eb3aea6b059c6`, arquivos do add-on idênticos à RC `7cd86e4e79fa3fa32c5b8ff6709a0ac9142523f3` da versão 0.1.32. Código, testes, Dockerfile e assets preservados.
- Imagem: `ghcr.io/mmcromero/gerenciador-de-midias:0.1.33-test.1`, índice `sha256:5b85c5f5f222204410d4702496f5af08ca895786566d7ff346eac7cdf054c8ec`; AMD64 `sha256:33c664d6db1d19aa26dc0c897cb10285c9e18fa71178047030a3d8c05eb8c955`; ARM64 `sha256:a89601c0d2a8fa9ed6a0ef75588a4e819989ae45f5a9387a421ded3fb4b90d2d`.
- Build offline Forja job `9d87ea200de24b4d84692ba60ee6c534`, candidato `df25b624cf600d52b955f8b77575cbdd`, plano `e5e076a736f95465945a1b9798810ef770d2066b5cc424665c8fa626575c7c70`. Handoff integral e publicação GHCR PASS. Não executar build no Supervisor.
- Configuração de leitura GHCR e autorização de backup, publicação, instalação e homologação confirmadas pelo proprietário. Backup exclusivo 0.1.32 `85b39328` concluído; nenhuma operação de mídia. Instalação/pull/runtime pendentes no corte. Issue de engenharia https://github.com/mmcromero/factory-runner-agent/issues/6.

---

## Candidata 0.1.32 — limpeza e categorias (01/12/2026)

- Fonte: mmcromero/gerenciador-de-midias, release-candidate, SHA `7cd86e4e79fa3fa32c5b8ff6709a0ac9142523f3` (PR #30).
- `addon/service.py` blob `dd814c4554c7848d75e6cd5f987bab145b6e0ad4`.
- `addon/web/index.html` blob `6ad9e686aab0dd26621ad6c53275b1221c8c2232`.
- `addon/test_service.py` blob `6fd78a06dc9b4a5ecbe19477e99e8e3d99c66529`.
- `addon/config.yaml` blob `b1b5ed359306ce463ae3f3ef3d604a87cb7d3b80`.
- `addon/CHANGELOG.md` blob `90fde50df088e977b6ef66fa8472e613d1614add`.
- `addon/README.md` blob `d1c13f408ac68a0dc3f95dfaeefdddc3517b9ebd`.
- `addon/DOCS.md` blob `41b16237fdd13e1918b3c40b1c2d3d1e7111a575`.
- `addon/Dockerfile` blob `a94d47da829587d5163372cb27d026581389a588`.
- Assets de distribuição oficiais preservados: icon.png a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a; logo.png 7e500016222b0a5bf395be8ed17447edeb3e2af9. Não existem no diretório addon/ da fonte privada; o catálogo mantém os assets canônicos.
- Espelhos bridge conferidos; entrypoint e assets inalterados. JS syntax PASS. Build ARM64 de contingência no Supervisor: Forja retornou oci_bases_broker_unavailable; Factory Runner HA não homologado para esta missão; Actions não autorizadas. Python/testes pendentes do build. Sem reset ou remoção de mídia na instalação.

---


## Candidata 0.1.31 — Pular foto (29/11/2026)

- Fonte: mmcromero/gerenciador-de-midias, release-candidate, SHA `65f59aa42b64a3f1391bb3f8b303d57bc2a08d7e` (PR #29).
- `addon/web/index.html` blob `4cf4f1744a26cb2f6e194a00af9d1b618aeacab9`; `addon/test_service.py` blob `2c08bfc38fefa68399af904a0385823d69d759a3`; `addon/config.yaml` blob `c265ba85b39be891b12e73777dba9d574661ea68`; `addon/CHANGELOG.md` blob `39042deb2a6a06206051dd3897a8bd3914675f4f`.
- Espelhos bridge conferidos; service.py, Dockerfile, entrypoint.py e assets oficiais preservados.
- Pulo temporário sem POST/decisão; contador separado; ações ocultas em falha de prévia; buffer mantém as próximas imagens. Sem migração de dados ou conversão DNG.
- Build/testes ARM64 na atualização autorizada. Jornada visual a verificar.

---


## Candidata 0.1.30 — Tinder rápido (29/11/2026)

- Fonte: mmcromero/gerenciador-de-midias, release-candidate, SHA `06b4d403597b3c8111c6a5c44896d21df3be43e3` (PR #28).
- `addon/web/index.html` blob `483c7a4fc9419c90f1440b24eee7759cbed8a553`; `addon/test_service.py` blob `e4e0ccc5db33c59fd478c3e368b2262e88b68842`; `addon/config.yaml` blob `66ec96322d762be667b9862807665b4187915afe`; `addon/CHANGELOG.md` blob `57230906c3b7f592e86729b7673e245b61be7e28`.
- Espelhos bridge conferidos; service.py, Dockerfile, entrypoint.py e assets oficiais preservados.
- Buffer de três miniaturas pequenas, decodificação antecipada, atualização local após POST confirmado; sem zoom no Tinder. Sem migração de dados.
- Build e testes ARM64 serão executados pelo Supervisor na atualização autorizada; homologação visual e latência real ainda não medidas.

---


## Candidata 0.1.29 — Tinder mobile UX (29/11/2026)

- Fonte: `mmcromero/gerenciador-de-midias`, branch `release-candidate`, corte `80ce4ab304a6cee1bff8b7db264df89bf3c9a2d6`.
- Manifesto do pacote: `addon/config.yaml`, versão `0.1.29`, nome `Fábrica de Ideias - Gerenciador de Mídias`, slug `umdoislab_media_bridge`, arquiteturas `aarch64` e `amd64`.
- Interface: `addon/web/index.html` blob `24228eb46907f81736bac261cfe72fb084701daa`; espelho canônico `bridge/web/index.html` conferido com o mesmo blob.
- Testes: `addon/test_service.py` blob `744c5e05bb28b2da339111f56343662588e8ab7b`; espelho `bridge/test_service.py` conferido com o mesmo blob.
- Changelog: `addon/CHANGELOG.md` blob `ffea969dcd3019873f76609bec5431b7613b169b`.
- Alteração: três botões existentes sobre a parte superior da fotografia; cabeçalho global oculto somente no Tinder; abas permanecem no topo; título/contador/caminho abaixo da foto; cabeçalho reaparece na Galeria.
- Dockerfile preservado: executa `py_compile` e `python3 -m unittest -v` durante o build do Supervisor.
- Manifesto preserva Ingress na porta interna 8090, sem mapeamento de porta no host. Assets oficiais do catálogo devem permanecer nos blobs `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a` (`icon.png`) e `7e500016222b0a5bf395be8ed17447edeb3e2af9` (`logo.png`).
- Nenhum segredo incluído. Nenhuma fotografia, classificação ou dado persistente do add-on foi alterado pela candidata.
- Estado no corte: build/testes pelo Supervisor, publicação, instalação e homologação ainda pendentes.

---

## Histórico — primeira versão 0.1.2

- Repositório-fonte: https://github.com/mmcromero/gerenciador-de-midias
- Branch-fonte: `desenvolvimento`
- HEAD de origem no corte da candidata: `e207e2d9044fee4660e3d34eadd1a958f3c5e37f`
- Código canônico: `bridge/service.py` blob `0bc2571a4096b3cc5aca8e33e5be748d5598b565`; `bridge/test_service.py` blob `878ede0930d3a5d4bcd0b0248f609cf2220ec0b4`; `bridge/entrypoint.py` permanece inalterado.
- Pacote espelhado: `addon/service.py` e `addon/test_service.py` sincronizados byte a byte com os arquivos canônicos acima.
- Manifesto: versão `0.1.2`; slug `umdoislab_media_bridge`; nome `Fábrica de Ideias - Gerenciador de Mídias`; arquiteturas `aarch64`, `amd64`.
- Fonte FileBrowser: `Default`.
- Dockerfile executa `py_compile` e `python3 -m unittest -v` durante o build.
- Correção: aceitar MIME types de arquivos retornados por FileBrowser e rejeitar somente `type=directory` em operações que exigem arquivos individuais.
- Sem segredos no pacote; assets oficiais do catálogo permanecem os blobs `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a` e `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- Build ARM64, instalação e validação funcional da candidata: pendentes.


## Evidência de build e operação — 29/11/2026
- Fonte da correção final: `bridge/service.py` blob `0bc2571a4096b3cc5aca8e33e5be748d5598b565`; espelho add-on sincronizado byte a byte. Testes: `bridge/test_service.py` blob `878ede0930d3a5d4bcd0b0248f609cf2220ec0b4`.
- Catálogo: commits `765d00b55cc112efe5a2b9e36abe4fa0d39c783a` e `88956ffebe7cef175482cc3b862e05939399756e`.
- Supervisor ARM64 build `0.1.2` concluído; os comandos `py_compile` e `unittest` do Dockerfile finalizaram sem erro. 25 testes.
- Instalado no Home Assistant: `0.1.2`, `started`, sem atualização pendente.
- Teste reversível real: mover e restaurar um JPEG de 299.008 bytes; SHA-256 idêntico nas duas operações `15e22ea85ce5a8f1fa3b2bec765bf856a531672389e1440f9845fd0ee16f0022`. Metadados confirmaram retorno ao caminho original.
- Nenhuma exclusão de mídia executada. Purga destrutiva não foi testada em arquivo real.


## Candidata 0.1.3 — inventário por busca indexada (29/11/2026)
- Código canônico `bridge/service.py`: blob `29589bce091258524f1c927e6973df04af22f351`.
- Testes canônicos `bridge/test_service.py`: blob `70bdac97a93d08d21980066d0c41fe90e0bc8cda`; 29 métodos `test_*` definidos.
- Espelhos `addon/service.py` e `addon/test_service.py` conferidos byte a byte com os arquivos canônicos.
- Nova rota `GET /v1/search` encaminha consulta ao endpoint oficial `/api/tools/search` do FileBrowser Quantum, sempre com `scope` vinculado à identidade técnica e caminho relativo.
- Limite local da ponte: 1–1000 resultados; filtros temporais opcionais.
- Estado: candidata somente em `desenvolvimento`; testes, build ARM64, publicação e instalação ainda não executados.


## Candidata 0.1.4 — Galeria (29/11/2026)
- Interface addon/web/index.html servida pelo Media Bridge.
- addon/service.py e bridge/service.py adicionam Ingress autenticado, leitura de imagens e persistência append-only das decisões em /data/reviews.jsonl.
- O browser não recebe X-Bridge-Key; a sessão Home Assistant Ingress autoriza apenas leitura e gravação de decisões.
- Operações de mover/quarentena/purga continuam exigindo a chave privada e não são expostas na galeria.
- Build ARM64 e homologação visual ainda pendentes.


## Candidata 0.1.5 — correções pós-build (29/11/2026)
- Corrigida validação de parâmetros em MediaBridge.search para não depender apenas do cliente FileBrowser real.
- Corrigida gravação de newline no reviews.jsonl para permitir leitura de eventos consecutivos.
- Modo seguro retorna HTTP 503 nas rotas operacionais sem configuração, preservando o contrato anterior.
- Build 0.1.4 falhou: 5 testes e 1 erro. Build 0.1.5 pendente.


## Candidata 0.1.7 — normalização da listagem (29/11/2026)
- Evidência runtime 0.1.6: GET /v1/items?path=Fotos de 2025 retornou HTTP 200 e objeto com files: array de 2.950 nomes (strings).
- Evidência runtime: GET /v1/preview para JPEG real retornou HTTP 200, MIME image/jpeg e 12.537 bytes.
- Interface corrigida para normalizar files[] em objetos de galeria antes do filtro por extensão.
- Build 0.1.7 e homologação visual pendentes.


## Candidata 0.1.8 — integração n8n (29/11/2026)
- Workflow API: `wFuv1XubyU7IQxOo` (publicado), endpoints autenticados GET sugestões e POST decisão humana.
- Data Table: `SBJAgB7Rz8d1VHxn` (`UmDoisLab_Acervo_Manifesto`).
- Media Bridge consulta n8n pelo host interno `a0d7b954-n8n:5678` com a mesma credencial privada X-Bridge-Key já usada na ponte.
- Decisões atualizam somente colunas humanas por IDs únicos; sugestões e campos de IA permanecem intactos.
- Build ARM64 e smoke test de integração no Home Assistant pendentes.


## Candidata 0.1.9 — porta interna n8n (29/11/2026)
- Evidência Supervisor: n8n expõe container port 80/tcp, mapeado para host port 5678; a ponte deve acessar diretamente a porta 80 do container.
- A API de galeria permanece restrita ao IP interno atual do Media Bridge 172.30.33.27 via webhook ipWhitelist.


## Candidata 0.1.10 — cabeçalho de origem Ingress
- O Media Bridge encaminha `X-Hass-Source: core.ingress` apenas para requisições cuja origem foi validada pelo proxy Supervisor.
- A API n8n mantém `ipWhitelist` restrito a 172.30.33.27 e `authentication: none`; acesso direto fora do add-on não é permitido.


## Candidata 0.1.11 — diagnóstico de erro da API
- Media Bridge extrai `error.message`/`error.code` do JSON de erro n8n e limita a mensagem a 240 caracteres; não inclui cabeçalhos ou credenciais.
