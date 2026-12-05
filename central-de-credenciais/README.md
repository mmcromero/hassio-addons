# Fábrica de Ideias - Central de Credenciais

Aplicação independente para inventariar metadados de credenciais e armazenar os respectivos segredos exclusivamente no OpenBao.

- **Repositório:** `mmcromero/central-de-credenciais`
- **Missão canônica:** [Issue #19](https://github.com/mmcromero/portal-governanca/issues/19)
- **Continuidade da missão:** [documento único](https://github.com/mmcromero/portal-governanca/blob/desenvolvimento/docs/CONTINUIDADE-CREDENTIAL-INVENTORY-001.md)
- **Acesso independente:** Ingress próprio do add-on.
- **Acesso integrado:** a rota `/embedded/` serve a mesma UI/API e está preparada no backend; o registro e a homologação do acesso pelo Portal ainda estão pendentes.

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
