# Memória Compartilhada — candidata de distribuição

Pacote mínimo aprovado para o catálogo Home Assistant, versão 0.1.0-dev.5. Fonte de build e testes iguais à revisão de desenvolvimento identificada no manifesto de proveniência; o único ajuste no config.yaml é boot manual para o ciclo de migração.

Este pacote não contém dados persistentes, notas, configurações reais, identidades nem credenciais. Não inicie duas instâncias LiveSync sobre os mesmos dados. A migração de uma instalação local existente exige backup, preparação do novo estado e corte controlado; não remover a instalação anterior até aceite funcional e rollback verificado.

A candidata deve passar revisão e build do Supervisor ARM64 antes da homologação; a publicação em Git não significa instalação.
