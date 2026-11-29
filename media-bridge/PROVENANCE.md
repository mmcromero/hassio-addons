# Proveniência — Media Bridge 0.1.27

- Repositório-fonte: https://github.com/mmcromero/gerenciador-de-midias
- Branch de fonte: `main` (promoção aprovada da `release-candidate` 0.1.27).
- Commit de promoção da fonte: `c833a52ce12502fad12bacf7c4bd8c87fc943c68`.
- Versão: `0.1.27`; slug: `umdoislab_media_bridge`; nome: `Fábrica de Ideias - Gerenciador de Mídias`.
- Arquiteturas declaradas: `aarch64`, `amd64`; build local pelo Supervisor a partir do Dockerfile.
- Fonte FileBrowser: `Default`; escopo configurado: `/MIDIAS2/UMDOISLAB-ACERVO`.
- Fonte canônica e pacote espelhado sincronizados byte a byte:
  - `bridge/service.py` / `addon/service.py`: blob `3b2954293d862003ee645e58031529ad5bd0db8b`.
  - `bridge/test_service.py` / `addon/test_service.py`: blob `3b3e06f6b8ec972e14495e7d76d4a2d06e7fd7fa`.
  - `bridge/web/index.html` / `addon/web/index.html`: blob `bbfc9c22cdd3d93bc51e852ee1e52a9f4ec87d60`.
  - `addon/config.yaml`: blob `44ed2a182ff5fde6c269805e61ec44aface873ae`.
  - `addon/Dockerfile`: blob `6ccf5061ed290d2c4a468bff4f1c453cbed33636`.
  - `addon/entrypoint.py`: blob `41764e3dd66c9d7d4339ead187542a954c08986f`.
- A Galeria consulta o inventário local completo e mantém visíveis todas as fotografias, com estado e categoria; o Tinder consulta somente as fotografias sem classificação local.
- As três categorias são `NAO_INTERESSA`, `UM_DOIS_LAB_PRODUTOS` e `UM_DOIS_LAB_INSTITUCIONAL`.
- Nenhuma consulta ao manifesto, Data Tables ou workflows n8n participa da Galeria ou do Tinder manual.
- Dockerfile executa `py_compile` e `python3 -m unittest -v` durante o build.
- Assets oficiais do catálogo preservados e conferidos por Git blob SHA:
  - `icon.png`: `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a`.
  - `logo.png`: `7e500016222b0a5bf395be8ed17447edeb3e2af9`.

## Estado da distribuição
- Pacote exportado para `mmcromero/hassio-addons:main/media-bridge/` em commits restritos à pasta do add-on.
- Build ARM64 no Supervisor, instalação e homologação visual/HTTP da 0.1.27: ainda não executados nesta proveniência.
- Não foram incluídos tokens, chaves, opções de runtime, banco de dados ou mídias privadas.

## Correção pós-primeiro build — 0.1.27 (29/11/2026)
- Primeiro build Supervisor: falhou com 50/51 testes aprovados; o único teste restante exigia indevidamente o grupo legado `MINIATURAS_3D` no HTML. A implementação atual usa as três categorias de classificação aprovadas.
- Corrigida a asserção em `bridge/test_service.py` e `addon/test_service.py`; ambos sincronizados byte a byte. Blob do teste: `8d3c4383a7810f62e88b829944fcf6a1f57a0bf8`.
- Changelog atualizado; blob `53193375e5a9dc7d673b049befbbe7572f11e768`.
- Commit da fonte corrigida na main: `60b6c1083762b963e5c43a573bfe38143b291e08`.
- Novo build Supervisor pendente; a versão 0.1.26 permanece instalada até a conclusão do build da 0.1.27.

## Candidata 0.1.28 — inicialização automática do Tinder (29/11/2026)
- Fonte principal promovida: `mmcromero/gerenciador-de-midias:main`, commit `e7e74e7adbf0d2ee55004def0cb42f9774cb61d4`.
- Versão do manifesto: `0.1.28`.
- Correção: o carregamento inicial chama `tinderLoad()` para preencher imediatamente o painel Tinder que já aparece aberto; a Galeria permanece acessível pela aba própria.
- Teste estático atualizado e sincronizado entre `bridge/test_service.py` e `addon/test_service.py`: blob `e44b4a52827a0ce7a50f40f9ae7ac49c8daedeac`.
- Interface sincronizada entre `bridge/web/index.html` e `addon/web/index.html`: blob `5783ab15a1364202595f4b5a458c09583f1da138`.
- Configuração `addon/config.yaml`: blob `db0d34a7489d685b56146a199dc6828a8e79b0e4`.
- Changelog: blob `4eef4d2b025ee66b4e2743d99be9ebb2ac98df1f`.
- Build ARM64, instalação e homologação da 0.1.28 ainda pendentes neste registro.

## Resultado real da 0.1.28 — 29/11/2026
- Catálogo atualizado na pasta `media-bridge/` com config, teste e interface 0.1.28; assets oficiais preservados.
- Supervisor reconheceu 0.1.28, construiu imagem ARM64 com sucesso (`Build ...:0.1.28 done`) e concluiu a atualização; app instalado `0.1.28`, estado `started`, sem update pendente.
- O Dockerfile executa `py_compile` e `python3 -m unittest -v`; o build concluiu sem erro após a correção da asserção legada e do startup.
- HTML via Ingress: HTTP 200; verificado Tinder e Galeria, chamada inicial `tinderLoad()` e ausência do grupo legado `MINIATURAS_3D`.
- `GET /v1/media`: HTTP 200; total 3.934; classificadas 2; pendentes 3.932; categorias: `NAO_INTERESSA=2`, `UM_DOIS_LAB_PRODUTOS=0`, `UM_DOIS_LAB_INSTITUCIONAL=0`; contagens anuais 594, 1.312, 990 e 1.038.
- `GET /v1/tinder`: HTTP 200; total 3.934, concluídas 2, pendentes 3.932.
- A foto `Fotos de 2023/1700720316920.jpg`, classificada como `NAO_INTERESSA`, foi conferida na Galeria e ausente da fila Tinder. Preview real HTTP 200, MIME `image/jpeg`, 7.797 bytes.
- Nenhum original foi movido, renomeado ou apagado. O n8n/manifesto/Data Tables não é consultado pela Galeria nem pelo Tinder manual.
