## 0.1.0-dev.22 — 06/12/2026

- Diagnóstico por etapa da credencial de runtime do OpenAI Secure MCP Tunnel, sem registrar conteúdo secreto.
- Validação explícita de origem, proprietário, permissões, tamanho, cópia e destino privado.
- Logs sanitizados de erros do cliente do túnel para distinguir autenticação, autorização, Tunnel ID e conectividade.
- Estado da credencial e mensagens específicas apresentados no painel Cadastro assistido por IA.

# Changelog

## 0.1.0-dev.21

- Corrige a expectativa do teste do Secure MCP Tunnel para o caminho absoluto do Node no contêiner (`/usr/local/bin/node`); sem alterar o runtime.
- Mantém identidade, Tunnel ID, credencial de runtime e processo independentes da instância SSH MCP.


## 0.1.0-dev.20

- Substitui o gateway MCP OAuth/Tailscale Funnel pelo OpenAI Secure MCP Tunnel com transporte STDIO, seguindo o padrão do SSH MCP.
- Mantém somente `credential_prepare` e `credential_request_status`; a ponte interna usa loopback e token efêmero, sem expor nova porta.
- Mantém a chave de runtime fora do Git, das opções do Supervisor e dos logs; o modo inicial permanece `qualification`.

## 0.1.0-dev.19

- Estabiliza a prova de inventário mTLS no build ARM64: timeout de teste dimensionado para o host e diagnóstico explícito do estado do inventário.

## 0.1.0-dev.18

- Completa o repasse da resposta HTTP de sessão não autorizada, evitando referência fora do escopo do request.

## 0.1.0-dev.17

- Corrige o tratamento HTTP de sessão inválida no gateway OAuth, mantendo o desafio de autenticação associado à resposta.

## 0.1.0-dev.16

- Corrige o fluxo OAuth do ChatGPT: inicialização e descoberta MCP anônimas, desafio de autorização por ferramenta em `_meta[\"mcp/www_authenticate\"]` e vínculo da sessão após consentimento.
- A URL OAuth aberta sem parâmetros apresenta orientação em HTML; erro de digitação do código não consome a solicitação pendente.

## 0.1.0-dev.15

- Entrada HTTPS MCP dedicada por Tailscale userspace, isolada do Ingress e dos outros nós; modo desativado por padrão.
- Painel proprietário indica autorização pendente, estado do Funnel e endereço MCP; nenhum login é registrado nos logs.

## 0.1.0-dev.14

- Cadastros assistidos dinâmicos a partir do catálogo persistente; migração idempotente dos dois pedidos iniciais.
- MCP exclusivo de metadados: criação sem sobrescrita e consulta de estado de solicitação, com OAuth PKCE separado, sem ferramentas de segredo.
- Conexão remota desabilitada por padrão; configurar entrada HTTPS dedicada e parear no painel privado.

## 0.1.0-dev.13

- Verifica automaticamente identidade persistida, confiança e leitura autenticada do OpenBao; exibe estado, validade e horário da consulta.
- Oculta ações de pareamento quando a identidade já está configurada; não cria nem substitui certificados durante a verificação.
- Permite cadastro rápido dos PATs somente após verificação positiva e escrita disponível.

## 0.1.0-dev.12

- Corrige a regressão do teste de isolamento para permitir os atalhos de intake dos PATs do Kanban sem habilitar integração automática com MCP/G6.
- Ajusta o timeout do teste de geração da identidade mTLS para acomodar a geração RSA em ARM64.

## 0.1.0-dev.10

- Carrega a identidade mTLS persistida da Central pelo cliente de inventário e mantém a reautenticação do cliente administrativo legado.
- Valida a identidade do servidor, limita o transporte em bytes e reconcilia perda de resposta sem reenvio automático.
- Qualifica o contrato com OpenBao descartável e gera manifesto de distribuição a partir do digest OCI ARM64.

## 0.1.0-dev.9
- Restores the complete Central-to-OpenBao mTLS configuration flow: API route, Ingress allowlist, client method and UI form for pinning the OpenBao server certificate.
- Adds a wiring regression test so the UI/API route cannot be omitted from a package export again.


## 0.1.0-dev.7

- Gera identidade mTLS exclusiva da Central no volume persistente do add-on.
- Mantém a chave privada local e disponibiliza somente o certificado público e fingerprint para pareamento owner-only com o OpenBao.
- Inclui validação de integridade, uso de cliente, validade, correspondência entre chave/certificado e testes automatizados.


## 0.1.0-dev.6

- Corrige o escopo do diagnóstico de disponibilidade do OpenBao na tela do catálogo.
- Garante que o gate local de escrita de segredos também seja aplicado na interface e impede reenvio quando o estado permanece não confirmado.


## 0.1.0-dev.5

- Primeira extração para repositório independente e add-on ARM64.
- Catálogo genérico e API próprias, com UI direta e rota `/embedded/` para incorporação futura pelo Portal.
- Gates separados para escrita de metadados e segredos, ambos fechados por padrão.
- Importador de catálogo com validação de metadados e cadeia de auditoria, preservando IDs e recusando sobrescrita divergente.
- Reconciliação do estado OpenBao preserva registros previamente confirmados quando a leitura remota fica indisponível; bloqueia reenvio em estado não confirmado.
- Integração mTLS dedicada da Central e incorporação efetiva pelo Portal ainda pendentes.
- Nenhum segredo ou certificado privado incluído.
