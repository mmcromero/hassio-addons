# Memória Compartilhada — candidata de distribuição

Pacote mínimo de fonte e testes para o catálogo Home Assistant, versão 0.1.0-dev.6, identificado pelo manifesto BUILD-PROVENANCE.json. O único ajuste de distribuição é boot manual para a migração. O transporte privado opcional do código dev6 não altera as rotas legadas e depende de configuração protegida separada.

Este pacote não contém dados persistentes, notas, configurações reais, identidades nem credenciais. Não inicie duas instâncias LiveSync sobre os mesmos dados. A migração da instalação local exige backup, preparação do novo estado e corte controlado; não remover a instalação anterior até aceite funcional e rollback verificado.

A candidata deve passar revisão e build do Supervisor ARM64 antes da homologação; a publicação em Git não significa instalação.
