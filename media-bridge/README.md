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

## Galeria 0.1.7\n\n- Navegação pelas pastas do acervo, miniaturas sob demanda, busca local e visualização ampliada.\n- Revisão humana: 1-2_LAB, NAO_INTERESSA e REVISAR.\n- Para 1-2_LAB, exige grupo MINIATURAS_3D, BRINCOS ou INSTITUCIONAL.\n- Decisões append-only em /data/reviews.jsonl, com permissão 0600.\n- A galeria não move, renomeia, coloca em quarentena ou exclui arquivos.\n\n## Galeria integrada ao manifesto n8n — 0.1.8

- As sugestões já gravadas no manifesto `UmDoisLab_Acervo_Manifesto` são exibidas junto às fotos, com confiança, justificativa, observações e sugestão de grupo quando disponível.
- As decisões humanas da Fase 1 são gravadas diretamente na Data Table do n8n por IDs únicos. A galeria não mantém uma segunda fonte de verdade local.
- A confirmação de pertencimento não exige grupo; o agrupamento comercial fica para a etapa seguinte.
- Fotografias sem sugestão da IA ficam identificadas como aguardando classificação; a galeria não inicia classificação em massa.

## Estado inicial

O add-on pode ser instalado antes da conclusão da cópia. Deixe token, escopo e chave da ponte vazios. Nesse estado, o serviço não chama o FileBrowser e não altera nenhum arquivo.

Consulte [DOCS.md](DOCS.md) para configurar a identidade técnica depois que a transferência terminar e a pasta final estiver definida.
