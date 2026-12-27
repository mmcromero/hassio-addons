# Memória Compartilhada — candidata não publicada

**NÃO-GO para instalação.** Esta pasta é apenas uma candidata de catálogo. Não integre à main e não aponte o Supervisor para esta branch enquanto a imagem OCI privada não tiver sido produzida, verificada e publicada sob autorização exata.

A distribuição contém somente manifesto, assets oficiais e documentação. A imagem prevista é privada, e o código da aplicação permanece no repositório de desenvolvimento. Não há imagem disponível comprovada para a referência deste manifesto.

O app usa armazenamento persistente próprio. Uma migração de instalação local anterior exige procedimento separado, com parada controlada e backup. Não iniciar duas instâncias LiveSync sobre o mesmo conjunto de dados. Preserve as credenciais e os dados de produção fora do Git.
