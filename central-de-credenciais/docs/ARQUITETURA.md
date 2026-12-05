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

## Identidade OpenBao — dependência identificada

O transporte atual da Issue #19 usa o endpoint mTLS `/v1/external-profiles`. A implementação vigente do OpenBao associa a administração owner-only ao fingerprint do cliente Portal e ao principal do proprietário registrado no namespace. A Central não pode copiar o certificado/chave privada do Portal.

Para acesso independente, é necessário provisionar uma identidade mTLS própria da Central, autorizar o novo fingerprint no OpenBao e manter o fingerprint Portal existente. O principal de proprietário continua vinculado ao recibo do namespace. Essa mudança aditiva ainda precisa ser implementada e qualificada no OpenBao; até lá, a Central permanece sem acesso administrativo ao cofre e com escrita de segredos desabilitada.

## Fora desta missão

- Grants, leases e distribuição automática para consumidores.
- Integração G6/MCP Kanban e alterações do piloto #21.
- Alterações no swap, host, bootstrap/unseal ou custódia do OpenBao.
- Remoção do fluxo antigo do Portal antes da validação e rollback da Central.
