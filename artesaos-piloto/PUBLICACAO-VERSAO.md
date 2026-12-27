# Candidata experimental — 0.2.0-dev.49

- Candidata integral em release-candidate: `75baa471a79e81c18815ebfc66d1ee5a3ba0e916`.
- Base publicada 0.2.0-dev.48: `0bd2d12fc5a1e6ca67f7dc60f8b7e931446482c6` (catálogo `74d8d36f01e28b96f1b3513bfee2325cdbdd0e72`). Transferência por delta exato.
- Entrada: logo maior dentro do cartão; rodapé sem logo e sem slogan.
- Só apresentação (`server/pilot/entry.ts`). Sem mudança de schema, dependências, autenticação, opções ou marca da loja.
- O exportador `prepare-ha-source.py` recusou o corte porque sua âncora (`79dbdaeb`) é anterior a mudanças de backend já publicadas; a proteção não foi alterada.
- Build no Supervisor (Plano C) e homologação no Home Assistant pendentes. Instalação é manual e separada.
