# Candidata experimental — 0.2.0-dev.48

- Candidata integral em release-candidate: `0bd2d12fc5a1e6ca67f7dc60f8b7e931446482c6`.
- Base publicada 0.2.0-dev.47: `a7344b3ac5196bdd73abfa437c711d5fb1126ef1` (catálogo `0cb08855db4407a6d5a2ae582428bd0d8e9f3b09`). Transferência por delta exato.
- Lista de produtos: preços no meio da linha; cabeçalho corrigido em janelas estreitas.
- Só interface (`src/`). Sem mudança de schema, dependências, autenticação, opções ou marca da loja.
- O exportador `prepare-ha-source.py` recusou o corte porque sua âncora (`79dbdaeb`) é anterior a mudanças de backend já publicadas; a proteção não foi alterada.
- Build no Supervisor (Plano C) e homologação no Home Assistant pendentes. Instalação é manual e separada.
