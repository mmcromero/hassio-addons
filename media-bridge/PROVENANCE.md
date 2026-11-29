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
