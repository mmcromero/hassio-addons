# Build ARM64 no ciclo do add-on; nenhuma ação GitHub substitui esta etapa.
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS frontend-build
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html tsconfig.json vite.config.ts vitest.config.ts ./
COPY src ./src
COPY server ./server
COPY tests ./tests
RUN npm test -- --reporter=default
RUN npm run build

FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS runtime
RUN apk add --no-cache openssl \
 && addgroup -S kanban \
 && adduser -S -D -H -G kanban -s /sbin/nologin kanban
WORKDIR /app
COPY --from=frontend-build --chown=root:root /build/dist/ /app/dist/
COPY --chown=root:root server/ /app/server/
COPY --chown=root:root run.sh /app/run.sh
RUN chmod 0755 /app /app/server /app/dist /app/run.sh \
 && chmod 0644 /app/server/*.mjs
COPY --from=frontend-build /build/tests/universal-peer.fixture.mjs /app/tests/universal-peer.fixture.mjs
RUN node --test /app/tests/universal-peer.fixture.mjs && rm /app/tests/universal-peer.fixture.mjs
EXPOSE 8099 8444
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
 CMD node -e "fetch('http://127.0.0.1:8099/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["/app/run.sh"]
