# Continuidade ativa — HA-EMERGENCY-MCP-001

**Issue canônica:** [#79 — HA-EMERGENCY-MCP-001](https://github.com/mmcromero/hassio-addons/issues/79)  
**Atualizado:** 29/11/2026  
**Repositório de documentação/distribuição:** `mmcromero/hassio-addons`, branch `main`  
**Commit de publicação do estudo e referência no manual:** `310956eade456a789e7739cb13afef29cf6d2ab0`  
**Documento técnico:** [HA-EMERGENCY-MCP-001.md](HA-EMERGENCY-MCP-001.md)  
**Estado:** DOCUMENTADO / PLANEJADO — desenvolvimento não iniciado. Nenhuma configuração ou serviço do Home Assistant foi alterado por esta missão.

## Último checkpoint confirmado

- Issue #79 criada para separar o desenvolvimento do MCP de emergência.
- Estudo técnico publicado em `docs/HA-EMERGENCY-MCP-001.md`.
- Manual operacional existente atualizado para apontar para a Issue #79 e para o estudo.
- HA-MCP observado na última consulta desta conversa: slug `81f33d0f_ha_mcp`, versão `9.2.0`, estado `started`.
- Opções observadas pelo Supervisor: `read_only_mode=false`, `enable_tool_search=false`, `disabled_tools=""`, `pinned_tools=""`.
- Permissão do conector ChatGPT: `Allow all actions`.
- `ha_restart` não estava presente no catálogo de ferramentas desta conversa.
- Consulta direta à tag upstream v9.2.0 confirmou que `ha_restart` existe, exige `confirm=True`, valida configuração antes do reinício e é ocultada por padrão para agentes de conversa/LLM API. Pode ser exposta pela UI Tools do HA-MCP e exige refresh do catálogo no ChatGPT.
- O estado individual de exposição de `ha_restart` na UI ainda não foi inspecionado.
- A integração de túnel atual `hass_codex_tunnel_mcp` executa dentro do Core; não é canal independente quando o Core está indisponível.
- O novo canal proposto precisa executar servidor MCP e cliente de túnel fora do Core, como add-on sob o Supervisor.
- Endpoints/métodos/permissões da Supervisor API para host info, Core restart e host reboot ainda não foram validados contra a versão instalada.
- O repositório-fonte do novo add-on ainda não foi selecionado/criado. `hassio-addons` permanece catálogo e local de documentação, não fonte de código.

## Próxima ação exata quando a missão for retomada

1. Conferir a UI **Open Web UI → Tools** do HA-MCP e habilitar somente `ha_restart`, se estiver oculta.
2. Atualizar/refresh as ferramentas no conector ChatGPT e confirmar que `ha_restart` aparece; não reiniciar o Core apenas para atualizar o catálogo.
3. Em paralelo, pesquisar e validar os endpoints e permissões da Supervisor API e a possibilidade de executar um cliente OpenAI Secure MCP Tunnel como processo de add-on independente do Core.
4. Selecionar/criar o repositório-fonte dedicado antes de iniciar código.
5. Só depois iniciar implementação e testes isolados. Não reiniciar o Raspberry residencial para produzir evidência sem autorização específica.

## Limites preservados

- Não alterar nem recriar as entradas atuais de túnel HA-MCP e n8n.
- Não reutilizar nem registrar Tunnel IDs, tokens, URLs privadas ou chaves.
- Não alterar a rede, o firewall, o roteador ou a conectividade da Forja 01.
- Não expor porta MCP publicamente nem criar shell/exec genérico.
- Não instalar add-on, modificar runtime, reiniciar Core ou fazer reboot do host nesta etapa.
- Reboot do host só será disponibilizado com confirmação explícita em cada chamada e se o Supervisor estiver operacional. Não resolve falta de energia, falha física ou indisponibilidade do próprio Supervisor/OS.

**Critério de retomada:** continuar pela Issue #79 e atualizar este mesmo arquivo. Não criar continuidade V2 nem copiar o estado para outros documentos.
