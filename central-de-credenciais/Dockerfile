ARG DEPENDENCY_INPUTS=scratch
FROM ${DEPENDENCY_INPUTS} AS dependency_inputs
FROM ghcr.io/openai/tunnel-client:v0.0.22 AS tunnel
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS build
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt \
    --mount=type=bind,from=dependency_inputs,target=/offline \
    if [ -f /offline/repositories ]; then set -- --no-network --repositories-file /offline/repositories; fi; \
    apk "$@" --logfile=no add --no-cache openssl=3.5.10-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0
WORKDIR /app
COPY package.json package-lock.json ./
COPY vendor/design-system ./vendor/design-system
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt \
    --mount=type=bind,from=dependency_inputs,target=/offline \
    if [ -d /offline/npm ]; then cp -a /offline/npm /tmp/npm-cache && npm ci --offline --cache /tmp/npm-cache && rm -rf /tmp/npm-cache; \
    else NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt npm ci; fi
COPY index.html tsconfig.json vite.config.ts vitest.config.ts ./
COPY src ./src
COPY server ./server
COPY tests ./tests
COPY clients ./clients
COPY scripts ./scripts
RUN npm test && npm run build && node --check server/index.mjs && node --check server/metadata-mcp-internal.mjs && node --check server/metadata-mcp-stdio.mjs && node --check server/metadata-stdio-tunnel.mjs && node --check server/metadata-mcp-native.mjs && node --check server/native-token-prepare.mjs && node --test tests/metadata-native.fixture.mjs tests/metadata-inventory.fixture.mjs tests/metadata-dual.fixture.mjs
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
ARG SOURCE_REVISION
LABEL org.opencontainers.image.revision=$SOURCE_REVISION
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt \
    --mount=type=bind,from=dependency_inputs,target=/offline \
    if [ -f /offline/repositories ]; then set -- --no-network --repositories-file /offline/repositories; fi; \
    apk "$@" --logfile=no add --no-cache ca-certificates su-exec=0.3-r0 jq=1.8.2-r0 oniguruma=6.9.10-r0 openssl=3.5.10-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 \
    && addgroup -S central && adduser -S -D -H -G central central \
    && sed -i -E 's/^(central:[^:]*):[0-9]+:/\1:0:/' /etc/shadow
WORKDIR /app
COPY --from=tunnel /usr/bin/tunnel-client /usr/local/bin/tunnel-client
COPY --from=build /app/dist ./dist
COPY server ./server
COPY clients ./clients
COPY scripts ./scripts
COPY run.sh ./run.sh
RUN chmod 0755 /app/run.sh
EXPOSE 8099
HEALTHCHECK --interval=30s --timeout=5s CMD node -e "fetch('http://127.0.0.1:8099/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["/app/run.sh"]
