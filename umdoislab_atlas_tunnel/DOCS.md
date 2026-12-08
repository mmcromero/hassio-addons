# Túnel UmDoisLab
       
Cliente isolado para a conexão MCP da UmDoisLab.
Usa o tunnel-client oficial, com identificação própria nos pedidos MCP,
autenticação Bearer do Atlas e chave de runtime OpenAI separadas. O destino
da loja é fixo. Não monta a configuração do Home Assistant, não escuta
portas na rede, não abre Ingress e inicia apenas manualmente. A imagem
não contém credenciais. A versão do cliente está fixada e o build verifica
a integridade do executável distribuído pela OpenAI.

## Operação após publicação autorizada

1. Instalar somente este pacote, sem atualizar a integração compartilhada.
   Na configuração protegida do add-on, usar o ID e a chave de runtime do
   túnel UmDoisLab e o bearer dedicado ao ChatGPT, sem prefixo. Não usar a
   credencial do Muse, nem copiar segredos para chat, Git ou logs.
2. Antes de iniciar, desabilitar **somente** a entrada antiga UmDoisLab
   no Home Assistant para evitar dois clientes no mesmo túnel. Não excluir
   a entrada, não reiniciar o Core e não recriar o túnel.
3. Validar prontidão, initialize, descoberta e tools/list no ChatGPT e
   executar apenas uma leitura inofensiva. Confirmar que os demais três
   túneis seguem prontos. Não executar operações de escrita.
4. Se a validação falhar, parar este add-on e habilitar novamente a
   entrada UmDoisLab anterior. Nenhuma outra entrada precisa mudar.
