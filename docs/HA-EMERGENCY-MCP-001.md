# HA-EMERGENCY-MCP-001 — recuperação independente do Home Assistant

**Tipo:** estudo técnico e proposta de arquitetura  
**Estado:** DOCUMENTADO — implementação não iniciada  
**Data do levantamento:** 29/11/2026  
**Issue canônica:** [#79 — HA-EMERGENCY-MCP-001](https://github.com/mmcromero/hassio-addons/issues/79)  
**Autoridade:** Issue #79 define escopo, decisões e critérios de aceite. O checkpoint operacional único fica em [CONTINUIDADE-HA-EMERGENCY-MCP-001.md](CONTINUIDADE-HA-EMERGENCY-MCP-001.md).  
**Local deste registro:** documentação operacional compartilhada em `mmcromero/hassio-addons`. O catálogo não é a fonte de código do novo serviço.

## 1. Objetivo

Preservar dois caminhos de recuperação diferentes:

1. **Reiniciar o Home Assistant Core:** aproveitar a ferramenta `ha_restart` já existente no HA-MCP, depois de habilitar sua exposição ao agente e atualizar o catálogo de ferramentas do ChatGPT.
2. **Core indisponível:** desenvolver futuramente um segundo canal MCP, independente do Core, para consultar o estado do Supervisor/host e, se tecnicamente suportado, solicitar reinício do Core ou reboot do Raspberry Pi.

O objetivo não é criar um terminal remoto genérico. O serviço futuro deve expor somente operações de recuperação previamente delimitadas, com autenticação forte, confirmação explícita para ações disruptivas e sem portas públicas de entrada.

## 2. Ambiente e evidências disponíveis

### 2.1 Ambiente Home Assistant

- Hardware informado e registrado no inventário central: Raspberry Pi 4, ARM64, Home Assistant OS.
- HA-MCP instalado no Supervisor: slug `81f33d0f_ha_mcp`, versão observada `9.2.0`, estado `started` na última consulta desta conversa.
- Opções observadas: `read_only_mode=false`, `enable_tool_search=false`, `disabled_tools=""`, `pinned_tools=""`.
- A consulta de saúde anterior retornou `config_check.result=valid` e `is_valid=true`. É evidência daquele instante, não garantia permanente.
- Permissão do conector ChatGPT consultada: **Allow all actions**.
- Mesmo assim, `ha_restart` não estava presente no catálogo de ferramentas desta conversa.

### 2.2 Descoberta no HA-MCP v9.2.0: a ferramenta de reinício do Core já existe

A consulta direta à tag upstream `v9.2.0` de `homeassistant-ai/ha-mcp` confirmou:

- `ha_restart` existe em `src/ha_mcp/tools/tools_system.py`.
- A chamada exige confirmação explícita (`confirm=True`).
- A ferramenta valida a configuração antes de iniciar o reinício. A verificação também pode ser consultada por `ha_get_system_health(include="config_check")`.
- `src/ha_mcp/llm_exposure.py` inclui `ha_restart` no conjunto `LLM_API_DEFAULT_OFF_TOOLS`: por padrão fica oculta para agentes de conversa/LLM API, embora exista no servidor.
- O usuário pode habilitar a exposição individual pela interface web de configurações do HA-MCP, aba **Tools**.
- `read_only_mode=false` e `disabled_tools=""` não provam que a ferramenta esteja exposta ao agente. A exposição LLM individual é uma camada separada.
- Depois de alterar a exposição, o cliente MCP mantém a lista anterior em cache. É necessário atualizar/refresh as ferramentas no conector ChatGPT e iniciar nova conversa. Reiniciar o app ou o Core, isoladamente, não substitui esse refresh.
- A permissão **Allow all actions** no ChatGPT não sobrepõe o filtro de ferramentas do próprio HA-MCP.

**Conclusão:** não precisamos desenvolver uma ferramenta própria para reiniciar o Core. A primeira ação futura é conferir a UI do HA-MCP, habilitar `ha_restart` se estiver oculta e atualizar o catálogo do conector ChatGPT. O estado individual atual da ferramenta na UI ainda não foi inspecionado.

Fontes upstream fixadas:
- [HA-MCP v9.2.0 — exposição de ferramentas](https://github.com/homeassistant-ai/ha-mcp/blob/v9.2.0/src/ha_mcp/llm_exposure.py)
- [HA-MCP v9.2.0 — ferramenta `ha_restart`](https://github.com/homeassistant-ai/ha-mcp/blob/v9.2.0/src/ha_mcp/tools/tools_system.py)
- [HA-MCP v9.2.0 — opções, UI Tools e refresh do cliente](https://github.com/homeassistant-ai/ha-mcp/blob/v9.2.0/homeassistant-addon/DOCS.md)

### 2.3 Limite do túnel MCP atual

A documentação operacional existente registra:

`ChatGPT → OpenAI Secure MCP Tunnel → integração HACS hass_codex_tunnel_mcp → HA-MCP`

- A integração `hass_codex_tunnel_mcp` é executada dentro do Home Assistant Core.
- Existem duas entradas independentes, uma para HA-MCP e outra para n8n, com Tunnel IDs, endpoints e autenticações distintos.
- A entrada n8n foi migrada para o Raspberry e homologada separadamente; não deve ser recriada nem misturada com a entrada HA-MCP.
- Como o cliente do túnel atual é uma integração do Core, ele não oferece independência quando o Core está parado ou indisponível.
- O add-on Advanced SSH é uma via administrativa separada. Nesta ocorrência, a tentativa do Windows terminou com `Corrupted MAC on input`; portanto, a conexão SSH não deve ser considerada homologada como canal confiável de emergência.
- A Forja 01 permanece isolada na rede Guest. Não criar rota para a LAN residencial nem mover esse túnel para a Forja.

Fonte operacional: [manual HA-MCP](HA-MCP-ACESSO-SOMENTE-LEITURA.md).

## 3. Arquitetura proposta

### 3.1 Caminho A — reiniciar o Core pelo HA-MCP existente

1. Abrir o app HA-MCP pela ação oficial **Open Web UI** no Supervisor.
2. Na aba **Tools**, localizar `ha_restart` e conferir sua exposição ao agente.
3. Habilitar a ferramenta se estiver oculta, sem ativar ferramentas de risco não relacionadas.
4. Salvar conforme o fluxo da versão instalada.
5. No ChatGPT, atualizar/refresh o catálogo de ferramentas do conector HA-MCP e iniciar nova conversa.
6. Confirmar que `ha_restart` aparece. Antes de uma operação real, consultar a saúde/configuração e respeitar a confirmação explícita da ferramenta.
7. Depois de uma reinicialização necessária, reconectar e verificar Core, Supervisor e túnel.

A ferramenta upstream executa a validação de configuração antes de reiniciar. Não duplicar essa função no MCP novo.

### 3.2 Caminho B — MCP independente do Core para recuperação do host

Desenvolver futuramente um add-on/serviço dedicado no Home Assistant OS, executado como processo supervisionado pelo Supervisor e fora do ciclo de vida do Core. O add-on deve conter:

- Servidor MCP com catálogo fechado e pequeno.
- Cliente de túnel de saída próprio, executado no mesmo contexto independente do Core.
- Identidade e credenciais próprias para o túnel, sem reutilizar os Tunnel IDs ou segredos atuais de HA-MCP e n8n.
- Integração com a Supervisor API usando o token fornecido ao add-on pelo Supervisor, com o menor conjunto de permissões possível.
- Operações de leitura para estado do Supervisor, host e Core.
- Ação nominada para solicitar reinício do Core, caso a Supervisor API da versão instalada ofereça endpoint suportado.
- Ação nominada para solicitar reboot do host, somente com confirmação explícita e quando o Supervisor estiver acessível.
- Reconexão automática do servidor e do túnel após reinício do Core; retorno automático após reboot do host quando o Supervisor voltar.

**Independência exigida:** tanto o servidor MCP quanto o processo do túnel precisam estar fora do Core. Apenas mover o servidor MCP para um add-on e continuar dependendo de `hass_codex_tunnel_mcp` não resolve o problema.

### 3.3 Contrato de operações candidato

| Operação | Natureza | Condição |
|---|---|---|
| Consultar estado do host | Leitura | Supervisor respondendo |
| Consultar estado do Supervisor | Leitura | Supervisor respondendo |
| Consultar estado do Core | Leitura | Supervisor respondendo |
| Validar configuração do Core | Leitura/validação | Somente se houver endpoint suportado fora do Core |
| Reiniciar Core | Disruptiva | Confirmação explícita; validar configuração antes, se suportado |
| Reiniciar host | Altamente disruptiva | Confirmação explícita e apresentação do impacto |

Referências CLI identificadas: `ha core check`, `ha core restart`, `ha host reboot` e `ha supervisor info`. São referências operacionais, não prova de que o executável `ha` esteja disponível dentro do contêiner do novo add-on. A implementação deve preferir endpoints documentados da Supervisor API. Endpoints, métodos HTTP, escopos e comportamento de reboot ainda precisam ser verificados contra a versão efetiva do Supervisor antes de escrever código.

## 4. Limite real da recuperação

O MCP independente poderá agir enquanto o Home Assistant OS/Supervisor e o add-on de emergência estiverem operacionais, mesmo com o Core indisponível.

Ele não poderá recuperar:
- Raspberry Pi sem energia;
- falha física ou de alimentação;
- kernel/host completamente travado;
- Supervisor ou sistema operacional que não consiga executar o add-on.

Esses cenários exigiriam gestão out-of-band externa (por exemplo, infraestrutura física de energia/UPS), fora desta missão.

## 5. Segurança obrigatória

- Somente conexões de saída autenticadas; nenhuma porta MCP exposta diretamente à internet.
- Não criar port forwarding, regras de firewall amplas ou rotas entre Forja 01 e a LAN doméstica.
- Preservar os dois túneis atuais e suas credenciais; não reutilizar IDs, não rotacionar por tentativa e não registrar segredos no Git.
- Não fornecer shell, terminal, execução arbitrária, Python genérico ou ferramenta `exec`.
- Allowlist fechada de operações, parâmetros tipados, validação de entrada e autenticação forte.
- Reboot do host exige confirmação explícita em cada chamada e apresentação clara do impacto.
- Usar o menor escopo possível da Supervisor API; token e configurações sensíveis permanecem no mecanismo de opções/segredos do Supervisor.
- Logs sanitizados, sem token, URL privada, Tunnel ID secreto, cabeçalhos ou dados pessoais.
- Se distribuído no catálogo `mmcromero/hassio-addons`, o nome visível do add-on deve iniciar literalmente com `Fábrica de Ideias - `.
- O código-fonte do serviço deverá viver em repositório dedicado; `hassio-addons` permanece como catálogo/distribuição e documentação operacional.

## 6. Plano de execução futuro

1. **Fase 0 — caminho Core existente:** conferir a UI do HA-MCP, habilitar `ha_restart` se necessário, atualizar o catálogo de ferramentas no ChatGPT e registrar evidência.
2. **Fase 1 — prova de independência:** validar a Supervisor API e confirmar endpoints/permissões para host info, Core restart e host reboot. Provar um túnel OpenAI Secure MCP iniciado como processo independente do Core.
3. **Fase 2 — fonte e implementação:** selecionar/criar repositório-fonte; implementar add-on mínimo, servidor MCP, túnel independente, autenticação, allowlist e logs sanitizados.
4. **Fase 3 — testes isolados:** testes unitários e de integração em ambiente descartável/staging, incluindo Core indisponível e recuperação após reboot. Não provocar reinício do Raspberry residencial somente para produzir evidência.
5. **Fase 4 — homologação residencial:** instalar e testar no Raspberry somente depois da revisão do pacote e com autorização explícita para cada ação disruptiva.

## 7. Critérios de aceite

- `ha_restart` existente aparece no conector ChatGPT após habilitação e refresh.
- A validação prévia de configuração antes do reinício do Core é comprovada.
- O novo servidor MCP permanece acessível enquanto o Core está parado, com Supervisor/host ativos.
- Consultas de host e Supervisor retornam estado real e rastreável.
- Reinício do Core e reboot do host são ações separadas, nominadas e protegidas por confirmação explícita.
- O serviço e o túnel retornam automaticamente após reinício do Core e após reboot do host, respectivamente.
- Não há shell arbitrário, porta pública de entrada, vazamento de segredos ou interferência nas entradas atuais HA-MCP/n8n.

## 8. Decisões e limites desta etapa

- O proprietário solicitou preservar o levantamento e abrir uma missão separada para desenvolvimento futuro.
- **Autorizado agora:** documentação, rastreabilidade e abertura da Issue #79.
- **Não executado:** habilitação da ferramenta na UI, alteração de opções HA-MCP, alteração da integração/túneis, criação de credenciais, instalação de add-on, mudança de rede, reinício do Core ou reboot do host.
- Estado individual da exposição de `ha_restart`, endpoints de host reboot da Supervisor API e viabilidade do túnel independente permanecem pontos a comprovar.

## 9. Referências

- [Issue #79 — HA-EMERGENCY-MCP-001](https://github.com/mmcromero/hassio-addons/issues/79)
- [HA-MCP upstream v9.2.0](https://github.com/homeassistant-ai/ha-mcp/tree/v9.2.0)
- [HA-MCP — exposição de ferramentas v9.2.0](https://github.com/homeassistant-ai/ha-mcp/blob/v9.2.0/src/ha_mcp/llm_exposure.py)
- [HA-MCP — ferramenta de reinício v9.2.0](https://github.com/homeassistant-ai/ha-mcp/blob/v9.2.0/src/ha_mcp/tools/tools_system.py)
- [HA-MCP — documentação do app v9.2.0](https://github.com/homeassistant-ai/ha-mcp/blob/v9.2.0/homeassistant-addon/DOCS.md)
- [OpenAI — Secure MCP Tunnels](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
- [Manual operacional HA-MCP neste catálogo](HA-MCP-ACESSO-SOMENTE-LEITURA.md)
- [Inventário operacional central do Raspberry](HOME-ASSISTANT-RASPBERRY-INVENTARIO-CENTRAL.md)
