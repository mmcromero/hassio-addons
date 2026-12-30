# Fábrica de Ideias - Permissões dos Agentes

Tela do Home Assistant para escolher o que cada agente de IA pode fazer em cada serviço. É só a tela: as permissões ficam guardadas e valem na Forja. Se o Raspberry parar, continuam valendo; se a Forja parar, a tela avisa e nada muda.

- **Quem abre:** só administrador do Home Assistant, pelo botão **Abrir interface** ou pela barra lateral.
- **Ligação com a Forja:** rede privada, certificado conferido e chave própria. A chave nasce em `/data/chave` e não sai do app; o log mostra só o resumo dela (`LIGACAO_RESUMO`), que é cadastrado na Forja.
- **Endereço:** `/data/ligacao.json`, com `nome`, `porta` e `ip`, gravado na instalação.
- **Refazer a ligação** (app reinstalado): gravar `ligacao.json` e cadastrar o novo resumo na Forja. O passo a passo está no manual da memória, no repositório da Forja.
- **Construção:** pacote mínimo de fonte, sem segredos, construído pelo Supervisor. Os testes rodam na construção.
