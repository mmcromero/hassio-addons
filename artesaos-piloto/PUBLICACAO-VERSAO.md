# Candidata experimental — 0.2.0-dev.47

- Candidata integral em release-candidate: `a7344b3ac5196bdd73abfa437c711d5fb1126ef1`.
- Base publicada 0.2.0-dev.46: `929c05a8fdf754bec8625b0a08cafa603a9bf546` (catálogo `dfb2167bfe2d56cc7d1bc67f24949a17bdef7939`). Transferência por delta exato.
- Lista de produtos: preços empilhados com o nome ao lado; botões na ordem Editar, Fabricar, Arquivar.
- Só interface (`src/`). Sem mudança de schema, dependências, autenticação, opções ou marca da loja.
- O exportador `prepare-ha-source.py` recusou o corte porque sua âncora (`79dbdaeb`) é anterior a mudanças de backend já publicadas; a proteção não foi alterada.
- Build no Supervisor (Plano C) e homologação no Home Assistant pendentes. Instalação é manual e separada.
