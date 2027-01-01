# Norma de publicação de apps do Home Assistant — Fábrica de Ideias

**Vigência:** 27/12/2026. **Origem:** regra do proprietário (Marco). **Vale para:** qualquer pessoa ou agente de IA que crie, altere, empacote ou publique um app (add-on) do Home Assistant do Marco. Siga esta norma sem consultar o Marco; ela já é a decisão dele.

## 1. Em qual catálogo publicar

| Tipo de app | Catálogo | Endereço |
|---|---|---|
| **Produto comercial** (o Marco vai vender) | **Privado** | `mmcromero/catalogo-privado-produtos` |
| **Uso pessoal** (UmDoisLab e ferramentas do Marco) | **Público** | `mmcromero/hassio-addons` |
| **App novo sem classificação, ou na dúvida** | **Privado** | `mmcromero/catalogo-privado-produtos` |

- App novo: classifique, publique e **registre a classificação na tabela da seção 3** no mesmo commit. Se ficou na dúvida, vá de privado e anote "classificar com o Marco" na tabela; não pare o trabalho por isso.
- Mudar um app de catálogo troca o identificador dele no Home Assistant e cria um app novo, sem os dados. Não mude um app de catálogo por conta própria; isso só com ordem do Marco e plano de cópia dos dados.

## 2. Regras para os dois catálogos

1. **Sem segredos e sem dados no Git:** nada de token, senha, chave, `.env`, `options.json` real, banco, exportação de dados, e-mail, telefone ou endereço reais. Antes de publicar no **público**, faça varredura de segredos e dados no que vai sair; se achar algo, retire antes do commit.
2. **Nome:** `name` do `config.yaml` (e `panel_title`, se existir) no padrão `Fábrica de Ideias - <Nome do app>`. Ex.: `Fábrica de Ideias - Avisaqui`.
3. **Logotipo:** cada app usa o **próprio** logotipo em `icon.png` (quadrado, 128×128) e `logo.png`. O logotipo da Fábrica de Ideias só vale para app que ainda não tem logotipo próprio. Ao publicar, preserve o `icon.png` e o `logo.png` que já estão na pasta do app.
4. **Catálogo, não add-on local:** prefira sempre o catálogo. Add-on local só como exceção, com o motivo registrado.
5. **Identificador:** não renomeie a pasta nem o `slug` de um app já instalado, e não troque o endereço do catálogo no Home Assistant.
6. **Repositório privado continua privado.** O token de leitura do catálogo privado fica só no Home Assistant, colado pelo Marco; nunca no Git, no cofre ou no chat.

## 3. Classificação atual

**Catálogo privado (produtos comerciais)**

| App | Pasta | Fonte de desenvolvimento |
|---|---|---|
| Fábrica de Ideias - Artesão Digital | `artesaos-piloto/` | `mmcromero/fabricacao_e_orcamentos` |
| Fábrica de Ideias - Avisaqui | `pager-virtual/` | `mmcromero/pager-virtual` |

Enquanto a instalação antiga estiver no Home Assistant, as pastas desses dois continuam no catálogo público só para ela; **não publique versões novas lá**.

**Catálogo público (uso pessoal)**

Portal de Governança, Central Instagram, WhatsApp Umdoislab, Evolution API, Gerenciador de Mídias, Central Editorial MCP, Sissy Me, Central Kanban, MCP Kanban, Design System Lab, Factory Runner, OpenBao, OpenBao QA Ingresso, OpenBao QA Operacional, OpenBao QA Cliente, Cofre de Credenciais, Central de Credenciais, Consumidor de Credenciais, Central de Testes, Central de Artefatos, SSH MCP Forja, SSH MCP Raspberry, Permissões dos Agentes, MCP Universal, Memória Compartilhada, Painel dos Sites, Túnel UmDoisLab, Teste Muse.

## 4. Onde esta norma está

- Git (fonte): `mmcromero/hassio-addons/docs/NORMA-PUBLICACAO-HOME-ASSISTANT.md`.
- Apontada por: `CONTRIBUTING.md` e `AGENTS.md` do `hassio-addons`; `README.md` e `AGENTS.md` do `catalogo-privado-produtos`; `AGENTS.md` de `pager-virtual` e de `fabricacao_e_orcamentos`.
- Cofre: nota canônica `20-Projetos/Projeto - Home Assistant`.
