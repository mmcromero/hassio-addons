# Fábrica de Ideias - Teste Muse

Add-on de teste criado pelo Muse/Clit para validar a capacidade de ponta
a ponta: publicação no catálogo `mmcromero/hassio-addons` e instalação no
Supervisor do Home Assistant, com acompanhamento pelo log.

- Versão: 0.1.0-test.1
- Slug: `teste_muse`
- Arquitetura: `aarch64`
- Ingress: sim, porta interna 8099, sem `ingress_entry` (entrada na raiz)

O servidor é mínimo e inofensivo: só exibe a página "Teste Muse" e
responde `/api/health`. Não acessa dados de outros add-ons, não usa
rede de host e não guarda credenciais.

Os arquivos `icon.png` e `logo.png` são os blobs oficiais do catálogo
(`a0fdd10938db1b6a65aa60469e83ed1c7c9bd33a` e
`7e500016222b0a5bf395be8ed17447edeb3e2af9`).

## Publicação

Publicado direto na `main` do catálogo, somente a pasta `teste-muse/`,
conforme o procedimento único de CONTRIBUTING.md. A instalação no
Supervisor é uma etapa separada, feita pelo operador autorizado, e não
é comprovada pela publicação no GitHub.
