# Arquitetura — Central de Credenciais

## Responsabilidade

A Central é uma aplicação independente: add-on Home Assistant, UI, API e catálogo próprios. O Portal de Governança não deve duplicar essas peças; a integração prevista é uma entrada para a mesma aplicação.

## Modos de acesso

- **Direto:** Ingress do add-on, servindo `/`.
- **Integrado:** `/embedded/`, servindo os mesmos assets e as mesmas APIs com prefixos relativos. O backend está preparado, mas o registro/roteamento do Portal e a homologação da navegação ainda estão pendentes.
- Os dois modos devem compartilhar a mesma implementação, sem segundo backend ou segunda base.

## Dados e segredos

- O catálogo local em `/data/central/credential-catalog.json` guarda somente metadados, referências, versões e auditoria encadeada.
- O valor secreto é enviado pelo servidor à API owner-only do OpenBao via mTLS; não deve ser devolvido, listado, persistido no catálogo ou registrado em logs.
- `metadata_writes_enabled` e `secret_writes_enabled` são gates distintos. Ambos iniciam desabilitados. A gravação de segredo exige os dois gates e o OpenBao confirmar que está pronto.
- O comando `npm run import:catalog -- /caminho/catalogo-origem.json` importa apenas um arquivo regular e privado, valida os metadados e a cadeia de auditoria, preserva IDs e rejeita um destino que já contenha dados diferentes. O corte só ocorre depois de validar a cópia e desabilitar o escritor anterior. Não migrar segredos.

## Identidade OpenBao e consumo

A Central tem identidade mTLS própria para o endpoint administrativo `/v1/external-profiles`. O OpenBao valida o certificado autorizado e o principal de proprietário do namespace. Leitura de valores no fluxo compartilhado exige o certificado específico do aplicativo, vinculado no OpenBao por alias e escopo.

O [consumo integrado](CONSUMO-INTEGRADO.md) confere a permissão por identidade do Universal, destino e finalidade antes de encaminhar um pedido à aplicação. O OpenBao entrega a versão atual diretamente ao aplicativo autorizado. A Central e o Universal usam recibos com metadados sanitizados.

As integrações G6 e Kanban, o piloto #21 e a custódia do OpenBao seguem seus contratos vigentes.

### Interface por tarefas — dev.42 candidata

O App Shell do Design System permanece; navegação lateral (compacta no celular), catálogo, solicitações, acessos, cofre e atividade têm superfícies distintas. O catálogo resume cada registro; dados secundários são expansíveis. A leitura periódica não chama `render()` e não substitui a página: compara os dados, atualiza a contagem, e reconcilia linhas por ID apenas fora de interação. Solicitações, filtros e posição não pulam durante o clique. Quando o usuário está interagindo ou há mudanças nos gates, a interface apresenta o aviso de atualização e não altera controles em uso.

Cancelar solicitação vazia usa a proteção já existente de `catalog.removeEmpty`, com confirmação contextual; registros vinculados, valores e histórico seguem protegidos. O proprietário pode consultar e autorizar acesso no cadastro armazenado mediante o vínculo de origem explícito do OpenBao. A autorização direta utiliza o mesmo `applyUse` de pedidos preparados e a sessão administrativa; não é método MCP. Sem a associação de origem comprovada não se adivinham aliases por nome. A atualização complementar do OpenBao é de metadados, compatível com listagens antigas; não altera autenticação, grants existentes, valores ou transporte.

Referências: DS-STD-SCREEN-PATTERNS, DS-STD-SETTINGS, DS-STD-RECORD-LIST e DS-STD-APP-SHELL no repositório Design System. O componente `ds-app-shell` já faz parte do snapshot fixado; não foi criada segunda biblioteca. Ensaio browser sintético `tests/browser-navigation.py` (requer Playwright Python e navegador; servir dist via HTTPS local, definir CENTRAL_QA_URL/CHROMIUM_PATH conforme ambiente). Não usar contra dados reais; a rota API é simulada. Verifica 320/360/390/768/899/1024/1280/1440, navegação, ausência de overflow, identidade de nó durante leitura, inclusão incremental, acesso contextual e cancelamento.
