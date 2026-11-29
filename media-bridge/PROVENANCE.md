# Proveniência — Media Bridge 0.1.1

- Repositório-fonte: https://github.com/mmcromero/gerenciador-de-midias
- Branch-fonte: `desenvolvimento`
- Commit-fonte exportado: `67bfbdd21fb4edf9c2dd722605aea5871c7671fa`
- Versão: `0.1.1`; identidade `catalogo-bridge`; escopo `/MIDIAS2/UMDOISLAB-ACERVO`.
- `addon/service.py` blob: `2bbc779b956e9e1ff9ba955d8b8f1d2aa918c38f`.
- `addon/test_service.py` blob: `a68853dba47716f430885c32107043c4f58e4ba9`.
- `addon/entrypoint.py` blob: `3f66bc6cc6fdb5d309702612ae4e811730a189b4`.
- Dockerfile executa `py_compile` e `python3 -m unittest -v` durante o build.
- 25 métodos de teste definidos; execução ARM64 pelo Supervisor pendente até homologação.
- Implementa `POST /v1/purge-quarantine`, restrita a arquivo individual em quarentena, com SHA-256, auditoria write-ahead e verificação de ausência após DELETE.
- Política de disparo: a orquestração chama a purga após classificação e decisão de descarte; não há agendador/temporizador de retenção nesta versão.
- Assets oficiais preservados: icon blob `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a`; logo blob `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- Nenhum segredo, token ou chave real incluído.
