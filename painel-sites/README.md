# Fábrica de Ideias - Painel dos Sites

Visitas e vendas de UmDoisLab, Artesão Digital, Avisaqui e Cartão Virtual numa tela só, feita primeiro para o celular. O app lê as fontes sozinho; nenhuma IA alimenta os números.

- **Quem abre:** só administrador do Home Assistant, pelo botão **Abrir interface** ou pela barra lateral. Sem porta aberta.
- **Fontes:** Web Analytics da Cloudflare, banco do Cartão Virtual (só somas), resumo da loja (`loja/resumo.php`) e Google Analytics. Cada uma é lida a cada 2 a 5 minutos.
- **Honestidade dos números:** a tela mostra a hora da última leitura de cada fonte. Fonte que falha aparece como falha, com o número antigo esmaecido e datado; fonte que não existe aparece como "sem leitura", nunca como zero. Dias anteriores ao início da medição aparecem como "sem medição".
- **Dados pessoais:** nenhum. Só contagens e somas por dia, em `/data/painel.db`.
- **Troca de contador:** em 01/01/2027 o Cartão Virtual passou da entrada de zona da Cloudflare, que podia incluir robôs, para o Web Analytics da página inicial. Os dias antigos ficam em `entrada_cartao`, sem leitura nova, e a tela mostra em coluna separada.

## Ligar as fontes

- **Cloudflare:** a tela mostra o link já preenchido, só de leitura, e um campo para a chave. Ela é conferida nos sites antes de ser guardada.
- **Loja:** copiar `loja/resumo.php` para o Code Snippets, trocando `RESUMO_DA_CHAVE` pelo valor de `LOJA_RESUMO` que aparece no registro do app. A chave nasce no app e não sai dele.
- **Google Analytics:** opção `propriedade_google` e conta de serviço com papel Leitor em `/data/chaves/google.json`.

As autorizações ficam em `/data/chaves`, com acesso só do app, e nunca voltam para a tela nem para o registro.

## Construção

Pacote mínimo de fonte, construído pelo Supervisor. Os testes rodam na construção.
