# Proveniência — Media Bridge 0.1.2

- Repositório-fonte: https://github.com/mmcromero/gerenciador-de-midias
- Branch-fonte: `desenvolvimento`
- HEAD de origem no corte da candidata: `df1a03c502ffd6e8f9555b2a2bb507a60762fa2f`
- Código canônico: `bridge/service.py` blob `cb3e8d80a70b0135595d3b2589ec0f6b8e56677f`; `bridge/test_service.py` blob `878ede0930d3a5d4bcd0b0248f609cf2220ec0b4`; `bridge/entrypoint.py` permanece inalterado.
- Pacote espelhado: `addon/service.py` e `addon/test_service.py` sincronizados byte a byte com os arquivos canônicos acima.
- Manifesto: versão `0.1.2`; slug `umdoislab_media_bridge`; nome `Fábrica de Ideias - Gerenciador de Mídias`; arquiteturas `aarch64`, `amd64`.
- Fonte FileBrowser: `Default`.
- Dockerfile executa `py_compile` e `python3 -m unittest -v` durante o build.
- Correção: aceitar MIME types de arquivos retornados por FileBrowser e rejeitar somente `type=directory` em operações que exigem arquivos individuais.
- Sem segredos no pacote; assets oficiais do catálogo permanecem os blobs `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a` e `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- Build ARM64, instalação e validação funcional da candidata: pendentes.
