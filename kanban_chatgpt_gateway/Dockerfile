FROM tailscale/tailscale:v1.104.7 AS tailscale
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
RUN apk add --no-cache openssl jq su-exec
COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/
WORKDIR /app
COPY server/chatgpt-kanban-gateway.mjs server/
COPY scripts/direct-kanban-stdio.mjs scripts/
COPY qa/credential-final/gateway-test.mjs qa/credential-final/
COPY launcher.mjs run.sh addon/
RUN chmod 0555 addon/run.sh && sh -n addon/run.sh && node --check addon/launcher.mjs && node qa/credential-final/gateway-test.mjs
CMD ["/app/addon/run.sh"]
