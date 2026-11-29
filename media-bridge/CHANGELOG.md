# Changelog

## 0.1.0 — 2026-11-28
- Primeira versão do add-on interno Media Bridge.
- Modo seguro de inicialização sem credenciais.
- Integração FileBrowser Quantum com descoberta dinâmica do prefixo Ingress.
- Listagem, metadados, previews, criação de pastas, movimentação de arquivos e quarentena.
- SHA-256 antes/depois de movimentações.
- API interna protegida por chave dedicada; sem publicação de porta no host.

## 0.1.1 — candidata em desenvolvimento
- Exige identidade técnica não-administradora com `delete=true` somente no escopo da cópia de trabalho.
- Adiciona purga definitiva restrita a arquivos individuais previamente isolados em quarentena.
- Registra SHA-256 antes da exclusão e confirma ausência do item após o DELETE.
- Mantém sem endpoint de exclusão genérica, sem overwrite e sem acesso direto ao filesystem do host.
- Testes da candidata ainda pendentes; não publicada nem instalada.
