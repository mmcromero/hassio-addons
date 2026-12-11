# Proveniência — Central Instagram 0.1.66

- Fonte privada: `mmcromero/instagram-automacoes`, branch `release-candidate`.
- Commit da fonte: `b9bbf1f1e2d61e948b93fb7d009f1b3a6f4371c9`.
- Árvore da fonte: `c41d62bcf1d5f5979ad38471993e2a506ad27787`.
- Versão e slug: `0.1.66`, `umdoislab_instagram`.
- Catálogo público: `mmcromero/hassio-addons:main`, estado do pacote no commit `497d52eb312dbdb37cd204bf708b5638f8b8a799` (antes deste registro de proveniência).
- Escopo: agendamento prévio opcional; aprovação única no painel vinculada à revisão e ao horário; não aprovado até a hora é perdido; aprovação tardia não publica; recuperação de aprovações feitas antes do horário somente se o início da recuperação ocorrer em até 168 horas; recuperação iniciada dentro da janela pode terminar depois dela; falha definitiva não é repetida automaticamente; recibos registram aprovação, publicação e motivo.

## Arquivos exportados/atualizados

| Arquivo | Git blob SHA da fonte |
|---|---|
| `instagram-central/CHANGELOG.md` | `0a850859c5b69401bb98957853163c08da94a26c` |
| `instagram-central/Dockerfile` | `b80f90322431685ac2dcaa1b70da3a5cb3b480f7` |
| `instagram-central/README.md` | `ff720bba4dd0a1f3f92343afc9035be93f5a5e5c` |
| `instagram-central/config.yaml` | `faaa3b0641936a0d59e5ecbcfb891e8f9c1adf04` |
| `instagram-central/editorial-ui/editorial.js` | `cc60a21e6849a9a62a9ffdd0101ae09dc8535f38` |
| `instagram-central/editorial_core.py` | `e9e52a2487c0c5b8645f8e0ac3b091796479851b` |
| `instagram-central/editorial_http.py` | `6a428bf0c43f27dcf2a397567bde0d6cf7a4b54a` |
| `instagram-central/editorial_import.py` | `d0e31163bc06c137a35e6418090e0dccf7cc8307` |
| `instagram-central/editorial_publishing.py` | `0995995ec3bc8499d0b2e0c9c5f365e4f1890838` |
| `instagram-central/server.py` | `0d54ebedf566b0c6896686dd2760e9d455b6343b` |
| `instagram-central/tests/test_automation_wakeup.py` | `f80284f4b2accd0d75673f6ce100594d1f0bb054` |
| `instagram-central/tests/test_editorial_core.py` | `25a675277366c92f1c4f54665aab5e157b5761ac` |
| `instagram-central/tests/test_editorial_import.py` | `c740434ec9f912e9a75b85607098e9eabfd5feae` |
| `instagram-central/tests/test_editorial_publication_http.py` | `5e5c19c25721b7a2a95feaf951b07e9d270f32cc` |
| `instagram-central/tests/test_editorial_publishing.py` | `4856456f99a9c49e563f5bc61b0058991b86b9c7` |
| `instagram-central/tests/test_http.py` | `7f9fb4bdc3bdd0bbb7244408cb2684cc278075d0` |
| `instagram-central/tests/test_webhook_arrival.py` | `a88fbe2637feab20f0ccd9dff0aaa1fb9a981423` |

## Integridade do pacote

- Os 132 arquivos de código/teste dos diretórios Central e MCP no catálogo correspondem exatamente aos arquivos da RC; os 32 arquivos adicionais do catálogo (proveniências anteriores e assets) foram preservados.
- Assets oficiais verificados: `icon.png` blob `a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a`; `logo.png` blob `7e500016222b0a5bf395be8ed17447edeb3e2af9`.
- `name` usa o prefixo obrigatório `Fábrica de Ideias - `; `image:` não está declarado, portanto o Supervisor executou build local ARM64.
- `ingress: false`; a homologação específica de Ingress não se aplica.
- Nenhum outro add-on, `repository.yaml`, workflow, credencial, túnel, porta ou container foi alterado por esta exportação.

## Plano C — build e instalação no Home Assistant

- Plano A indisponível: Forja 01 falhou ao consultar manifesto GHCR com HTTP 403 / `proxy_forbidden`; depot local ausente.
- Plano B indisponível: Factory Runner add-on instalado em modo de planejamento somente leitura; execução/publicação desabilitadas.
- GitHub Actions e Codex não são executores permitidos nesta missão. O proprietário solicitou o Plano C em 07/12/2026.
- Supervisor ARM64: `Build 45c28620/aarch64-addon-umdoislab_instagram:0.1.66 done` às 22:13:20 -03.
- Supervisor confirmou atualização às 22:13:29 e 22:13:37 -03.
- Estado final consultado: versão `0.1.66`, `started`, sem atualização pendente.
- Log de inicialização: `Central internal HTTP ready: port=8099 version=0.1.66`.

## Testes e limites

- O gate completo de testes do Dockerfile concluiu com sucesso; build ARM64 terminou sem erro.
- Durante as tentativas, foram corrigidas asserções de versão antigas, a regra para não interromper recuperação já iniciada dentro das 168 horas e dois detalhes do harness HTTP. O build final foi concluído.
- Testes de publicação usam Meta simulada. **Nenhuma publicação real, nenhum agendamento real e nenhuma alteração de credencial Meta foram executados.**
- A publicação real via Graph API e o fluxo MCP externo ainda não foram homologados ponta a ponta nesta sessão.
