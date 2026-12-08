# AGENTS — hassio-addons

## Governança

- Este repositório é o catálogo/distribuição de add-ons. O código-fonte upstream e as fontes específicas de cada produto devem permanecer identificados nos respectivos manuais.
- Não publicar uma versão candidata apenas porque o Dockerfile ou o catálogo foi alterado.
- Preservar os fluxos de desenvolvimento, homologação e promoção definidos para cada produto.
- Não modificar add-ons fora do escopo autorizado.
- Não armazenar credenciais, tokens ou chaves privadas no Git ou em logs.
- Não usar GitHub Actions para publicar add-ons Home Assistant; usar Supervisor e evidências de build/instalação/homologação.

## SSH MCP Forja

- O add-on roda no Home Assistant/Raspberry Pi e acessa exclusivamente a Forja 01.
- O perfil restrito é o padrão e deve permanecer funcional.
- O perfil administrativo temporário só pode ser ativado pelo seletor do proprietário, com lease de 15/30/60 minutos, revogação efetiva no host e expiração independente do add-on.
- Nunca conceder sudo permanente geral, forwarding, túneis ou acesso a outros hosts.
- Não confundir o SSH MCP Forja com o Advanced SSH & Web Terminal do Raspberry Pi.
- Não solicitar comandos manuais ao proprietário quando uma conexão MCP autorizada estiver disponível.
