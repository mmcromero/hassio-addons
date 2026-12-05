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

## Cadastro assistido dinâmico e MCP

O catálogo é a fonte única: registros sem segredo aparecem no cadastro assistido, independentemente do provedor. Os dois pedidos já autorizados são migrados uma vez como metadados (sem segredo nem data de expiração presumida). Novas solicitações não exigem compilação.

O MCP tem somente `credential_prepare` (cria metadados; idempotente, não sobrescreve) e `credential_request_status` (estado local pelo ID de uma solicitação criada pelo MCP). O proprietário revisa e insere o valor na interface HTTPS. Não há rota MCP de emissão, leitura, gravação, rotação ou distribuição de segredos.

**Autorização ChatGPT (OAuth):** instale o plugin e, em uma conversa com ele habilitado, solicite a preparação de uma credencial. O ChatGPT primeiro descobre as ferramentas e, ao tentar chamar uma ferramenta protegida sem autorização, inicia automaticamente o fluxo OAuth e abre a página **Conectar Central de Credenciais ao ChatGPT** com os parâmetros necessários. Somente quando esse formulário estiver aberto, clique em **Gerar código de conexão** na Central e cole o código no campo **Código de conexão** dessa página. Não abra `/oauth/authorize` diretamente: sem os parâmetros enviados pelo ChatGPT, ela apenas explica como iniciar o fluxo. O código expira em 10 minutos; gere-o somente quando o formulário estiver visível.

O listener separado 8100 não abre porta de host. O parâmetro `mcp_public_origin` inicia vazio. Para conectar ChatGPT: configurar uma origem HTTPS dedicada e um proxy TLS confiável que encaminhe exclusivamente para o listener 8100 (nunca para a interface Ingress 8099), preservando Host; informar a origem no parâmetro; conectar o endpoint /mcp no cliente via OAuth code+PKCE e gerar o código de autorização de uso único no painel privado da Central. A revogação é local. Nenhuma chave do OpenBao ou PAT é usada nessa conexão. A configuração do proxy e a autorização real do proprietário precisam ser homologadas; não considerar a conexão ativa só pela instalação do add-on. Outros clientes OAuth precisam de qualificação própria.

### Entrada HTTPS dedicada

Alternativa ao proxy manual: manter `mcp_public_origin` vazio e escolher `mcp_tunnel_mode: funnel` no app. O nó dedicado `central-credenciais-mcp` usa Tailscale userspace e estado persistente privado, sem alterar o nó principal. Autorizar a conexão no painel Ingress privado; o Funnel 443 encaminha apenas para o MCP em 127.0.0.1:8100, nunca a UI ou OpenBao. A opção `prepare` autoriza somente o nó sem publicação, e `disabled` desativa a entrada. Não combinar com origem externa manual. Validar a rota HTTPS externamente e parear o assistente antes de declarar operação.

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
