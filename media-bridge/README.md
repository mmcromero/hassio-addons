# Fábrica de Ideias - Gerenciador de Mídias

Galeria visual e painel de revisão humana do acervo UmDoisLab no MIDIAS2, integrado à ponte autenticada do FileBrowser Quantum.

## Segurança

- Não monta `/media`, não recebe acesso direto ao filesystem do host e não solicita privilégios.
- Não publica porta no host; a porta 8090/tcp fica disponível somente na rede interna do Home Assistant.
- Interface acessível pelo Ingress do Home Assistant na porta interna 8090; peer do Supervisor e cabeçalho dinâmico de sessão são validados.\n- Operações de arquivo continuam restritas à chave privada da ponte; a galeria não expõe movimentação, quarentena ou purga.
- Sem credenciais, inicia em modo seguro: health responde `configured=false`; operações respondem 503.
- Usa conta técnica não administradora do FileBrowser, com escopo único limitado à pasta final da cópia de trabalho.
- Não existe exclusão genérica: a purga definitiva é restrita a arquivos individuais previamente movidos para `_QUARENTENA/<operation-id>/`, com SHA-256 e auditoria.
- Movimentações aceitam apenas arquivos individuais e verificam SHA-256 antes/depois.
- A pasta dos originais no Windows permanece fora do escopo.

## Galeria 0.1.7\n\n- Navegação pelas pastas do acervo, miniaturas sob demanda, busca local e visualização ampliada.\n- Revisão humana: 1-2_LAB, NAO_INTERESSA e REVISAR.\n- Para 1-2_LAB, exige grupo MINIATURAS_3D, BRINCOS ou INSTITUCIONAL.\n- Decisões append-only em /data/reviews.jsonl, com permissão 0600.\n- A galeria não move, renomeia, coloca em quarentena ou exclui arquivos.\n\n## Galeria integrada ao manifesto n8n — 0.1.15+

- O n8n permanece como fonte oficial das classificações e decisões humanas.
- O workflow ativo envia periodicamente um snapshot agrupado do manifesto para o Media Bridge por HTTP interno autenticado com X-Bridge-Key.
- O Media Bridge mantém o snapshot em /data/manifest.json, escrita atômica e permissão 0600. A cópia local é cache de leitura; não substitui o manifesto.
- A galeria lê o cache local, exibe sugestão da IA, justificativa, confiança, miniaturas e estado real da sincronização.
- Decisões humanas entram em /data/decisions.jsonl, fila append-only persistente com permissão 0600.
- O n8n consulta a fila, atualiza cada linha do manifesto pelo ID, relê os registros e só então envia ACK. A interface distingue decisão aguardando sincronização de decisão confirmada.
- O navegador nunca recebe a chave. Não há webhooks experimentais expostos nem chamadas do Media Bridge para o n8n.
- O workflow de classificação automática permanece desativado; sincronizar o manifesto não dispara IA nem reclassificação em massa.
- O acervo de brincos permanece fora da galeria nesta etapa.

## Estado inicial

O add-on pode ser instalado antes da conclusão da cópia. Deixe token, escopo e chave da ponte vazios. Nesse estado, o serviço não chama o FileBrowser e não altera nenhum arquivo.

Consulte [DOCS.md](DOCS.md) para configurar a identidade técnica depois que a transferência terminar e a pasta final estiver definida.
