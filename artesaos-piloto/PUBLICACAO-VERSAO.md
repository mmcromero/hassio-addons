# Candidata experimental — 0.2.0-dev.45

- Candidata integral em release-candidate: `ca88d725a42655b9b1ba8c9bf50f1c50903c34c5`.
- Base publicada 0.2.0-dev.44: `e33a417785021a14c34c86beea0853efeb3a68e8` (catálogo `8516f72662a42851c595f77de589df45b53d6276`). Transferência por delta exato.
- Cabeçalho estável: o PDV não troca mais o logo; navegar entre as áreas não recarrega a página nem move o cabeçalho; sair de tela com dados não salvos pede confirmação.
- Só interface (inclui CSS em `server/pilot/brand.ts`). Sem mudança de schema, dependências, autenticação, opções ou marca da loja.
- O exportador `prepare-ha-source.py` recusou o corte porque sua âncora (`79dbdaeb`) é anterior a mudanças de backend já publicadas; a proteção não foi alterada.
- Build no Supervisor (Plano C) e homologação no Home Assistant pendentes. Instalação é manual e separada.
