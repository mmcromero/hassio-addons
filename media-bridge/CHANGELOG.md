# Changelog

## 0.1.0 — 2026-11-28
- Primeira versão do add-on interno Media Bridge.
- Modo seguro de inicialização sem credenciais.
- Integração FileBrowser Quantum com descoberta dinâmica do prefixo Ingress.
- Listagem, metadados, previews, criação de pastas, movimentação de arquivos e quarentena.
- SHA-256 antes/depois de movimentações.
- API interna protegida por chave dedicada; sem publicação de porta no host.

## 0.1.1 — 2026-11-28
- Exige identidade técnica não-administradora `catalogo-bridge` com permissões view/download/modify/create/delete no escopo exclusivo da cópia de trabalho.
- Adiciona `POST /v1/purge-quarantine`, restrita a arquivos individuais diretamente dentro de quarentena identificada.
- Registra intenção antes da exclusão, calcula SHA-256 e confirma ausência do arquivo após DELETE.
- Mantém sem endpoint de exclusão genérica, sem overwrite e sem acesso direto ao filesystem do host.
- Build do Supervisor executará `py_compile` e a suíte unitária; resultado pendente.
