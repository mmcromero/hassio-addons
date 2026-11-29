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


## 0.1.3 — candidata em desenvolvimento (29/11/2026)
- Adiciona `GET /v1/search`, consulta somente leitura ao índice do FileBrowser Quantum, limitada ao escopo autorizado da identidade técnica.
- Retorna resultados com caminho, tamanho, datas, tipo MIME e disponibilidade de preview, permitindo inventário em páginas pela interface HA MCP.
- Limite por consulta: 1–1000 resultados; consultas que atingirem 1000 devem ser subdivididas para não omitir itens.
- Não altera arquivos do acervo, não calcula hashes em lote e não executa movimentações.
- **Ainda não publicada nem instalada.** `py_compile`, suíte unitária (29 testes definidos) e build ARM64 do Supervisor pendentes.


## 0.1.4 — candidata Galeria visual (29/11/2026)
- Interface visual mobile-first integrada ao próprio Gerenciador de Mídias via Ingress do Home Assistant.
- Navegação pelas nove pastas do acervo, miniaturas sob demanda, busca local, filtros de revisão e visualização ampliada.
- Registra decisões humanas append-only em /data/reviews.jsonl: 1-2_LAB, NAO_INTERESSA e REVISAR.
- Para 1-2_LAB, exige grupo MINIATURAS_3D, BRINCOS ou INSTITUCIONAL.
- Não move, renomeia, coloca em quarentena ou exclui fotos; operações de arquivo continuam protegidas pela chave privada da ponte.
- Valida peer e cabeçalho dinâmico do Ingress; não expõe segredos no navegador.


## 0.1.5 — candidata de correção (29/11/2026)
- Corrige validação de parâmetros da busca na camada MediaBridge, para que testes com cliente simulado e clientes reais apliquem os mesmos limites.
- Corrige persistência JSONL das decisões da galeria, gravando separadores de linha reais para permitir leitura do histórico.
- Corrige resposta de modo seguro: rotas operacionais retornam 503 quando não há configuração, sem exigir chave antes de informar o estado.
- Build 0.1.4 falhou em 5 testes e 1 erro; correções registradas antes de nova tentativa. Build 0.1.5 pendente.
