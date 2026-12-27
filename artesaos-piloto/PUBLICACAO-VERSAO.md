# Candidata experimental — 0.2.0-dev.46

- Candidata integral em release-candidate: `929c05a8fdf754bec8625b0a08cafa603a9bf546`.
- Base publicada 0.2.0-dev.45: `ca88d725a42655b9b1ba8c9bf50f1c50903c34c5` (catálogo `cf9eb7e04810234c13aac9b97f7a37dbdbe541e9`). Transferência por delta exato.
- Lista de produtos redesenhada: foto maior, um preço por coluna, ações juntas; layout próprio no celular.
- Só interface (`src/`). Sem mudança de schema, dependências, autenticação, opções ou marca da loja.
- O exportador `prepare-ha-source.py` recusou o corte porque sua âncora (`79dbdaeb`) é anterior a mudanças de backend já publicadas; a proteção não foi alterada.
- Build no Supervisor (Plano C) e homologação no Home Assistant pendentes. Instalação é manual e separada.
