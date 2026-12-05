# Changelog — Fábrica de Ideias - Teste Muse

## 0.1.0-test.1

- Versão inicial de teste.
- Servidor mínimo em Python (stdlib) com página "Teste Muse" e
  `/api/health`, compatível com o contrato de Ingress do catálogo.
- Manifesto com `ingress: true`, `ingress_port: 8099`, sem
  `ingress_entry`, `arch: [aarch64]`, `boot: manual`,
  `stage: experimental`.
- Assets oficiais de identidade do catálogo (`icon.png` e `logo.png`)
  pendentes: o conector GitHub do Muse não envia binários; copiar os
  arquivos de outro add-on do catálogo para completar a validação P0.
