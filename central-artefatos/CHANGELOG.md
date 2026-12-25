# Changelog

## 0.1.0-dev.4

- Rota privada Tailscale explícita, mantendo hostname, TLS validado, token e capability; sem DNS público ou proxy.

## 0.1.0-dev.3

- Aceita a porta 10001 autorizada da Forja no source_url, mantendo HTTPS,
  hostname Tailscale, token e capability obrigatórios.

## 0.1.0-dev.2

- Imagem-base fixada por digest ARM64 verificado.
- TEST-003 executado e aprovado (12/12).
- Runbook operacional G3 preparado; instalação aguarda autorização.

## 0.1.0-dev.1

- Catálogo independente e download binário direto de artefatos retidos no
  Factory Runner Agent, via Ingress, somente leitura.

