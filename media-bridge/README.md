# Fábrica de Ideias - Gerenciador de Mídias

## 0.1.40 — Autoplay opcional na Galeria

A Galeria oferece um checkbox Autoplay, desligado por padrão. Quando ativado, vídeos iniciam ao navegar para eles por botões ou setas do teclado. O primeiro vídeo aberto não inicia automaticamente; a preferência vale enquanto a página estiver aberta.

## 0.1.39 — Visualizador amplo e carregamento otimizado

A Galeria usa quase toda a tela para exibir a mídia. A geração de miniaturas pausa durante a visualização e o player antecipa metadados apenas das mídias vizinhas, sem baixar vídeos inteiros.

## 0.1.33 — Bibliotecas e Tinder de Categorias

Cadastre pastas de mídia ou compartilhamentos do Home Assistant em somente leitura, configure categorias por biblioteca e corrija decisões com Voltar. As classificações existentes continuam disponíveis; o acervo original mantém sua Galeria e limpeza restrita. Consulte DOCS.md para os limites operacionais.

## Operação vigente — Tinder manual e organização pós-triagem

O acervo de trabalho fica em MIDIAS2/UMDOISLAB-ACERVO. O Tinder e a Galeria usam exclusivamente o inventário das quatro pastas anuais (2023–2026) e decisões locais em /data/reviews.jsonl. A segunda triagem usa /data/product_reviews.jsonl e não substitui a primeira. Categorias: Kits, Dichavadores, Capas para isqueiros, Cases e Mocós, Porta beck e Slick, Outros produtos. Nenhuma dependência de n8n ou IA.

Na Galeria, a área Limpeza permite conferir a lista das 20 pendentes, marcar apenas o lote exato e preparar a exclusão dos arquivos classificados como Não interessa. A exclusão requer confirmação literal e verifica o estado de cada arquivo, a identidade técnica, a movimentação para quarentena e a ausência após a purga. Falha interrompe a sequência. A pasta original no Windows fica fora do escopo. As decisões persistentes permanecem no histórico; os contadores refletem apenas arquivos presentes.

O navegador usa Ingress autenticado, sem acesso a tokens. As operações genéricas de arquivo exigem chave privada; apenas a limpeza seletiva, limitada ao plano gerado pelo servidor, pode ser acionada pelo Ingress real com confirmação. O proxy diagnóstico não executa essa operação sem chave. Não monta /media e não publica porta no host.

Consulte DOCS.md para configuração e operação. A documentação de integração n8n anterior permanece no histórico Git e não rege o fluxo manual atual.
