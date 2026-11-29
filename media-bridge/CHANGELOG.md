# Changelog

## 0.1.0 — 2026-11-28
- Primeira versão do add-on interno Media Bridge.
- Modo seguro de inicialização sem credenciais.
- Integração FileBrowser Quantum com descoberta dinâmica do prefixo Ingress.
- Listagem, metadados, previews, criação de pastas, movimentação de arquivos e quarentena.
- SHA-256 antes/depois de movimentações.
- API interna protegida por chave dedicada; sem publicação de porta no host.

## 0.1.1 — 2026-11-28
- Na configuração instalada, o identificador de fonte FileBrowser foi confirmado como `Default` (sensível a maiúsculas/minúsculas); o valor inicial `default` foi corrigido no branch `desenvolvimento` para a próxima candidata.
- Exige identidade técnica não-administradora `catalogo-bridge` com permissões view/download/modify/create/delete no escopo exclusivo da cópia de trabalho.
- Adiciona `POST /v1/purge-quarantine`, restrita a arquivos individuais diretamente dentro de quarentena identificada.
- Registra intenção antes da exclusão, calcula SHA-256 e confirma ausência do arquivo após DELETE.
- Mantém sem endpoint de exclusão genérica, sem overwrite e sem acesso direto ao filesystem do host.
- Build ARM64 do Supervisor concluído; `py_compile` e suíte unitária executados com sucesso no Dockerfile.

## 0.1.2 — 2026-11-29
- Corrige a validação de tipo de recurso: o FileBrowser Quantum retorna MIME types para arquivos (`image/jpeg`, `application/json`) e `directory` para pastas; a ponte agora rejeita somente diretórios nas operações que exigem arquivo.
- Sincroniza o pacote add-on com os arquivos canônicos `bridge/service.py` e `bridge/test_service.py`.
- Mantém o identificador da fonte FileBrowser como `Default`.
- Sem mudanças no contrato de API, escopo, permissões ou política de quarentena/purga.
- Build ARM64 e suíte unitária pelo Supervisor: pendentes nesta candidata.


## 0.1.2 — 2026-11-29
- Corrige validação dos MIME types FileBrowser em movimentação e purga: arquivos usam MIME type; somente `directory` é rejeitado.
- Corrige valor padrão da fonte FileBrowser para `Default`.
- Build ARM64 e 25 testes executados com sucesso no Supervisor.
- Teste real de movimentação e restauração aprovado com SHA-256 idêntico; nenhuma mídia excluída.
