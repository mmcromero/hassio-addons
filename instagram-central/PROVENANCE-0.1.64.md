# Proveniência Central Instagram 0.1.64

- Fonte privada: `mmcromero/instagram-automacoes`, branch `release-candidate`, commit `3d4b81215a1ae0ae5cd644abc2bc8fdc4d58df2e`.
- Árvore da fonte privada: `682a180cb83e0b7a8e9a2629e1c79ef7cc12f90b`.
- Versão e slug: `0.1.64`, `umdoislab_instagram`.
- Escopo: substituir o Schedule Trigger de 10 segundos por Webhook interno autenticado; a Central emite evento genérico após persistir inbound; o adapter drena a fila e confirma somente quando não há claims ativos. O aviso transporta apenas evento e dispatchId, sem texto/IDs de clientes. Sem polling periódico.
- Preservados: modo TESTES, allowlist, exclusões, janela de 24h, claim, handoff, idempotência, núcleo compartilhado e workflows WhatsApp. Sem alterações Meta, NGINX ou novas credenciais.

## Arquivos exportados da RC

| Arquivo | Git blob SHA da fonte |
|---|---|
| `instagram-central/server.py` | `71d117d0e5cf7062ba6e02d5799f60054b2968d4` |
| `instagram-central/config.yaml` | `4f0751ef31dd0d259c48aaa2fbb5bf5aafafd2e2` |
| `instagram-central/Dockerfile` | `602a8afe935595e02462b91f5c0df1a44005f8c6` |
| `instagram-central/README.md` | `f11b7fd32c75b294cc592528fbfa9b58cbc4769c` |
| `instagram-central/CHANGELOG.md` | `4a57bd959a0b946407656423ab49bf97ac3804c7` |
| `instagram-central/tests/test_http.py` | `b7f3f3a9a1cf0f61a0afb12b8ee662a76acdf01e` |
| `instagram-central/tests/test_webhook_arrival.py` | `e6eefe41a007e6eb7225b11ca20a018f8b0a0bbd` |
| `instagram-central/automation_wakeup.py` | `644323e515b3aeee1b418d2438adf25dbb4fe6fa` |
| `instagram-central/tests/test_automation_wakeup.py` | `e6a060f9e4489ec703fcb1bdca6003186c4702ef` |

## Catálogo público

- Repositório: `mmcromero/hassio-addons`, branch `main`.
- HEAD após exportação dos nove arquivos e antes desta proveniência: `b82ec7bec154d8912cd93a8ed2ee39bd68271609`.
- Comparação com o HEAD anterior `e5671d4166a388d95176d38df9bde45d292ee0a0`: exatamente os nove caminhos listados foram alterados; nenhum outro add-on, `repository.yaml`, workflow, proveniência anterior ou arquivo compartilhado foi modificado.
- Pasta `instagram-central/`: 130 arquivos antes desta proveniência; os dois arquivos novos de código/teste foram adicionados, sem copiar `forja/Dockerfile` ou outros materiais fora do escopo.
- Assets oficiais conferidos e preservados: `icon.png` = `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a`; `logo.png` = `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- Os nove commits de exportação usam `[skip ci]`; nenhuma GitHub Action foi acionada.

## Validação e build

- Três cenários isolados do módulo de acionamento foram executados em Python local e passaram: payload genérico/autenticação, ausência de segredo e retry/ACK de conclusão.
- Plano A indisponível: Factory Runner Agent 0.1.30 sem alias/receita admitida para este repositório.
- Plano B indisponível: add-on Factory Runner do Home Assistant 0.1.0-rc.72 com execução desabilitada.
- Plano C contingencial selecionado: build e testes ARM64 pelo Supervisor, conforme o procedimento do catálogo.
- **Estado do build Supervisor: PENDENTE.** Não declarar a 0.1.64 instalada ou homologada antes da conclusão do build e da verificação operacional.
