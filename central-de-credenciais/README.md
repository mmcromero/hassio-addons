# Candidata dev.38 — Universal metadata privado + compatibilidade de migração
**Não instalada.** Preserva transporte e opções dev35 (`qualification|active` e campos túnel), cofre, dados, UI e APIs existentes. Não ativa nem cria túnel. O sinalizador independente `mcp_universal_enabled=false` mantém a rede privada Universal desligada por padrão; quando habilitado com bearer técnico protegido em /config/universal-mcp-token, transporta somente metadados via bridge interna 18101, sem publicar porta, ingress ou novo túnel. Ambos usam a mesma fila e API de domínio; o transporte legado mantém exatamente as ferramentas antigas e o Universal acrescenta inventário/capabilities. A UI separa estados dos dois transportes. Não desabilitar legado antes de homologação Universal e decisão do proprietário. Nenhum secret read/write pela integração; gestão MCP limitada a solicitações de metadados vazias. Para rollback, desabilitar somente sinalizador novo e manter opções legadas. Build Supervisor ARM64 e validação física pendentes.

# Fábrica de Ideias - Central de Credenciais

Aplicação independente para inventariar metadados de credenciais e armazenar os respectivos segredos exclusivamente no OpenBao.

- **Repositório:** `mmcromero/central-de-credenciais`
- **Missão canônica:** [Issue #19](https://github.com/mmcromero/portal-governanca/issues/19)
- **Continuidade da missão:** [documento único](https://github.com/mmcromero/portal-governanca/blob/desenvolvimento/docs/CONTINUIDADE-CREDENTIAL-INVENTORY-001.md)
- **Acesso independente:** Ingress próprio do add-on.
- **Acesso integrado:** a rota `/embedded/` serve a mesma UI/API e está preparada no backend; o registro e a homologação do acesso pelo Portal ainda estão pendentes.

## Cadastro assistido dos tokens GitHub do Kanban

A Central prepara dois cadastros sem exigir o preenchimento manual dos metadados:

- Central-Kanban-Repo-Read: Fine-grained PAT, todos os repositórios e somente Actions, Contents, Issues, Metadata e Pull requests em leitura. Campo no Home Assistant: github_read_token.
- Central-Kanban-Projects: classic PAT, somente os scopes repo e project. O scope repo concede leitura e escrita nos repositórios acessíveis à conta. Campo no Home Assistant: github_projects_token.

A interface apresenta somente o campo protegido do token. O GitHub emite os PATs; o proprietário insere cada valor diretamente na Central. Nenhum terceiro token é previsto.

## Assistência à emissão de credenciais

O formulário rápido do cadastro assistido inclui uma seção de emissão quando há orientação verificada para o registro: botão "Gerar credencial no [fornecedor]", que abre a página oficial em nova aba, resumo de conta/permissões/validade e passos numerados dos campos manuais. A emissão acontece no site do fornecedor; a Central não recebe nem gera o valor. Voltar à Central não perde o pedido: o campo secreto permanece vazio e o envio do segredo continua gated pela verificação do OpenBao. O botão Abrir cadastro e a seção de emissão não dependem do cofre nem do gate de escrita de metadados.

### Contrato (extensível, independente do GitHub)

Metadados opcionais de orientação, definidos em `server/issuance-guidance.mjs`:

- `issuanceUrl` (string, até 500 caracteres): URL HTTPS oficial de emissão no fornecedor, quando conhecida e verificada.
- `issuanceSteps` (array de até 10 strings, até 300 caracteres cada): passos manuais de emissão, sem segredos.

Quando o registro não traz esses campos, a Central deriva a orientação dos campos existentes (nome, conta, escopo, finalidade, observações). Quando traz, o override é apenas validado (host/caminho/parâmetros/segredo): a URL exibida é sempre a canônica derivada dos dados autorizados do registro — um override integralmente equivalente não altera nada e qualquer outro override válido é ignorado, com fallback canônico; os passos exibidos são sempre os canônicos e passos livres nunca substituem a orientação autorizada. Um subconjunto nunca é retornado, porque o fornecedor aplicaria defaults não indicados no resumo. Campos vazios ou ausentes são omitidos do registro normalizado, para que snapshots antigos importem com digest idêntico e a idempotência de `credential_prepare` seja preservada. `credential_prepare` aceita os dois campos opcionais; `additionalProperties:false` e a rejeição de segredos são mantidos; nenhuma nova ferramenta de segredo foi criada.

Validação do URL de emissão: HTTPS, sem userinfo nem fragmento, sem parâmetro com aparência de segredo, host oficial verificado por fornecedor e caminho de emissão conhecido. Novos fornecedores exigem a adição do host oficial verificado, dos caminhos e da allowlist de parâmetros ao registro em `server/issuance-guidance.mjs` — um host arbitrário vindo de um registro nunca é aceito. Fornecedor desconhecido ou sem URL verificada não gera orientação nem link, e o cadastro segue normalmente.

### GitHub — valores verificados na documentação oficial

Fonte: https://docs.github.com/pt/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens (lida em 06/12/2026).

- Fine-grained PAT: endpoint https://github.com/settings/personal-access-tokens/new; parâmetros `name` (até 40 caracteres), `description` (até 1024), `target_name` (slug do usuário/organização), `expires_in` (inteiro de 1 a 366 dias ou `none`; padrão 30 dias quando omitido) e um parâmetro por permissão com nível `read`/`write`/`admin`. Para Central-Kanban-Repo-Read: `name`, `description` (finalidade), `target_name=mmcromero`, `expires_in=90` (derivado de "Validade solicitada: 90 dias"), `actions=read`, `contents=read`, `issues=read`, `pull_requests=read`. `metadata` é incluído automaticamente pelo GitHub e não é enviado como parâmetro. Não existe parâmetro para seleção de repositórios: All repositories permanece seleção manual. Somente níveis de leitura explicitamente declarados no escopo são pré-preenchidos; qualquer outro nível vira instrução manual.
- Classic PAT: endpoint https://github.com/settings/tokens/new. A documentação oficial não define parâmetros de pré-preenchimento para o Classic; por isso o link é usado sem parâmetros, com instruções manuais de Note, Expiration (90 dias solicitados) e scopes repo e project. O aviso informa que o scope repo concede leitura e escrita nos repositórios acessíveis à conta.
- A validade nunca é inventada: sem "Validade solicitada: N dias" nas observações, `expires_in` é omitido e a validade vira passo manual. Nenhuma data absoluta é presumida.

## Cadastro assistido dinâmico e MCP

O catálogo é a fonte única: registros sem segredo aparecem no cadastro assistido, independentemente do provedor. Os dois pedidos já autorizados são migrados uma vez como metadados (sem segredo nem data de expiração presumida). Novas solicitações não exigem compilação.

O MCP do túnel ativo permite `credential_prepare`, `credential_request_status`, `credential_edit` e `credential_delete` para solicitações MCP; edição e exclusão ficam limitadas a registros sem segredo. A interface do proprietário também permite excluir cadastros vazios. A exclusão remove o item ativo e preserva um evento de auditoria, sem tocar no OpenBao. Registros com vínculos ao cofre não podem ser excluídos por esta operação. O proprietário revisa e insere o valor na interface HTTPS. Não há rota MCP de emissão, leitura, gravação, rotação ou distribuição de segredos.

### MCP assistido via OpenAI Secure MCP Tunnel

O servidor MCP da Central usa o mesmo padrão operacional do SSH MCP: **OpenAI Secure MCP Tunnel + transporte STDIO**. Não expõe listener HTTP público, OAuth próprio, Tailscale Funnel nem porta MCP pública; a ponte interna HTTP é restrita a loopback.

Ferramentas exclusivas:
- `credential_prepare`: cria somente metadados para revisão e cadastro manual pelo proprietário.
- `credential_request_status`: consulta o estado local de uma solicitação criada pelo MCP.

Nenhuma ferramenta MCP recebe, grava, revela, lê ou distribui segredos. O segredo continua sendo inserido pelo proprietário na interface HTTPS da Central e persistido exclusivamente no OpenBao.

#### Configuração do túnel

1. Criar um túnel dedicado para a Central no OpenAI Platform. Não reutilizar o Tunnel ID nem a credencial de runtime do SSH MCP.
2. Manter o modo `qualification` até que o Tunnel ID e a credencial estejam disponíveis.
3. Depositar a credencial de runtime em `/config/tunnel-api-key`, arquivo regular, proprietário root e permissão `0600` (ou `0400`). O diretório `/config` é montado somente para leitura; o segredo não fica nas opções do Supervisor, no Git, nos logs ou no chat. No startup, o launcher faz uma cópia privada `central:central` em `/data/central/tunnel-api-key`.
4. Nas opções do aplicativo, informar `mcp_tunnel_id` e mudar `mcp_transport_mode` para `active`.
5. O cliente `tunnel-client` executa `node /app/server/metadata-mcp-stdio.mjs` por STDIO. A ponte local aceita somente loopback, token efêmero de uso interno e as duas ferramentas declaradas.
6. No ChatGPT Web, adicionar o servidor MCP personalizado pelo tipo **Túnel**, selecionando o Tunnel ID dedicado. Homologar descoberta, `credential_prepare` e `credential_request_status` com dados sintéticos.

O modo `qualification` não abre túnel nem conexão externa; apenas mantém a Central disponível e registra que o transporte local está pronto. Se a credencial ou o Tunnel ID estiver ausente/inválido, a interface da Central continua funcionando e o estado do MCP informa o impedimento sem interromper o catálogo.

Os campos antigos `mcp_public_origin` e `mcp_tunnel_mode` são legados e não participam do novo transporte STDIO. Não configurar Funnel ou proxy HTTPS para este MCP.

## Desenvolvimento

```sh
npm ci
npm test
npm run build
```

## Pareamento mTLS com o OpenBao existente

1. Abra a Central pelo Ingress e use **Gerar identidade mTLS própria**. A Central cria a chave privada dentro do volume persistente e mostra somente o certificado público e o fingerprint.
2. Abra o painel owner-only do OpenBao. Na seção **Central de Credenciais — identidade mTLS**, cole o certificado público da Central e confirme o cadastro.
3. Copie o certificado público do servidor OpenBao exibido no mesmo painel.
4. Volte à Central, cole o certificado do servidor e use **Configurar conexão mTLS**. A Central fixa o servidor esperado `45c28620-openbao:18447`, valida CN, SAN, uso TLS, validade e fingerprint.
5. Reabra Credenciais e confirme a leitura do inventário. A Central usa a mesma rota administrativa mTLS, mas o OpenBao limita essa identidade às operações `inventory_list`, `inventory_register` e `inventory_store`. Grants, credenciais e perfis de consumidores permanecem exclusivos do Portal.

A chave privada da Central nunca é exibida, enviada ao OpenBao ou copiada do Portal. O OpenBao recebe somente o certificado público da Central; a Central recebe somente o certificado público do servidor. Não habilite os gates de escrita nem migre o catálogo até a prova de leitura e os critérios da Issue #19.

## Migração do catálogo

`npm run import:catalog -- /caminho/catalogo-origem.json` valida e importa metadados, IDs e cadeia de auditoria, sem copiar segredos. O destino precisa estar vazio ou já conter exatamente a mesma cópia. Execute como o usuário do add-on, após transferir o arquivo de origem com permissão privada.

O add-on é ARM64 e usa o Supervisor do Home Assistant para runtime. Os gates `metadata_writes_enabled` e `secret_writes_enabled` iniciam desabilitados. Não habilitar escrita antes da migração íntegra do catálogo, corte do escritor anterior e comprovação da identidade mTLS própria da Central no OpenBao.

Não cadastrar credenciais reais durante desenvolvimento. Nenhum segredo, certificado privado ou dado de runtime pertence ao Git.

## Qualificação isolada e manifesto ARM64

O cliente de inventário carrega `origin`, `ca.pem` e o par em `identity/` do mesmo volume privado. O namespace OpenBao verifica mTLS, fingerprint e principal do proprietário. O cliente administrativo legado mantém seu verificador de reautenticação.

O limite do valor é 8 KiB em UTF-8 e o limite do pedido completo é 16 KiB. O cliente comporta até 144 KiB de resposta. O catálogo guarda a referência e marca o registro como `unconfirmed` antes de enviar o valor. Se o recibo for perdido, consulta o estado remoto uma vez. Uma nova tentativa na interface usa o ID do mesmo registro e só reconcilia se já houver referência no cofre.

Para repetir a prova entre repositórios, use checkouts de desenvolvimento do mesmo lote, Node.js, Python, OpenSSL, GnuPG e o binário `bao` da base fixada no Dockerfile OpenBao. Execute no diretório `addon-openbao` do Portal, com as portas de fixture de loopback livres.

```sh
CENTRAL_OPENBAO_E2E=/caminho/central-de-credenciais/tests/fixtures/openbao-e2e.mjs \
  python3 external_integration_test.py
```

A fixture gera certificados descartáveis, qualifica o inventário com OpenBao real e destrói seus volumes temporários. Os dois add-ons instalados e os gates de produção ficam fora dessa execução.

Para preparar a distribuição, execute no checkout limpo do commit qualificado, em executor ARM64 ou Buildx com emulação.

```sh
revision=$(git rev-parse HEAD)
mkdir -p artifacts
docker buildx build --platform linux/arm64 --provenance=false \
  --build-arg SOURCE_REVISION="$revision" \
  --build-arg SOURCE_DATE_EPOCH="$(git show -s --format=%ct "$revision")" \
  --output type=oci,dest=artifacts/oci,tar=false,rewrite-timestamp=true .
node scripts/prepare-addon-manifest.mjs artifacts/oci \
  ghcr.io/mmcromero/central-de-credenciais "$revision" artifacts/addon
```

O Dockerfile fixa as versões dos pacotes Alpine da aplicação e desativa o log de instalação dependente do relógio. O Buildx normaliza timestamps a partir do commit. O exportador valida arquitetura, revisão OCI, versões e hashes dos assets oficiais. Ele gera `config.yaml` com o repositório em `image:` e `BUILD-PROVENANCE.json` com a tag de distribuição e o digest verificado. O Supervisor acrescenta a tag de `version` ao repositório. Antes de distribuir o manifesto, confira no registry autorizado que essa tag resolve para o mesmo digest do recibo. O manifesto fonte serve de entrada ao exportador. A imagem só fica disponível ao Supervisor após autorização e publicação do mesmo artefato no registry.

Em um executor sem acesso direto aos repositórios de dependências, o mesmo Dockerfile aceita um contexto local somente leitura. Prepare `repositories` com `/offline/main` e `/offline/community`, os índices assinados e APKs das versões fixadas nos subdiretórios `main/aarch64` e `community/aarch64`. Prepare `npm/` com `npm cache add --cache /caminho/depot/npm URL` para as dependências HTTPS indicadas pelo lockfile. O `apk` verifica as assinaturas e o `npm ci --offline` usa as integridades do lockfile. Ao comando de build acima, acrescente `--build-arg DEPENDENCY_INPUTS=offline_inputs --build-context offline_inputs=/caminho/depot`. Repita com `--no-cache` e compare os digests de imagem e manifesto do recibo para testar a reprodução.
