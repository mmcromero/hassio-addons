FROM tailscale/tailscale:v1.104.7@sha256:72c1e19e0aedca96b8533bbb0b4368564410ff20b17e53b804eb6c1f04a31be4 AS tailscale
FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a
RUN apk add --no-cache openssl jq su-exec
COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/
WORKDIR /app
COPY server/chatgpt-kanban-gateway.mjs server/
COPY scripts/direct-kanban-stdio.mjs scripts/central-kanban-shared-transport.mjs scripts/
COPY qa/credential-final/gateway-test.mjs qa/credential-final/central-shared-transport-test.mjs qa/credential-final/
COPY launcher.mjs run.sh tailnet-test.mjs addon/
RUN chmod 0555 addon/run.sh && sh -n addon/run.sh && node --check addon/launcher.mjs && node addon/tailnet-test.mjs && node qa/credential-final/gateway-test.mjs && node qa/credential-final/central-shared-transport-test.mjs
CMD ["/app/addon/run.sh"]
