# Build completo dentro do Supervisor/Home Assistant: sem checkout irmão ou executor externo.
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS frontend-build
WORKDIR /build
COPY package.json package-lock.json ./
COPY vendor/design-system ./vendor/design-system
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
COPY public ./public
COPY tests ./tests
COPY server ./server
COPY scripts ./scripts
COPY config ./config
COPY Dockerfile run.sh ./
COPY config.yaml ./
COPY icon.png logo.png ./
COPY BUILD-PROVENANCE.json ./
RUN npm run build:design-system
RUN npm test -- --reporter=default --reporter=json --outputFile=/build/vitest-results.json
RUN node -e 'const r=require("/build/vitest-results.json"); console.log("[Vitest] "+JSON.stringify({success:r.success,total:r.numTotalTests,passed:r.numPassedTests,failed:r.numFailedTests,pending:r.numPendingTests,suites:r.numTotalTestSuites,passedSuites:r.numPassedTestSuites,failedSuites:r.numFailedTestSuites}));'
RUN npm run build:portal
RUN node -e 'console.log("[Build environment] "+JSON.stringify({architecture:process.arch,node:process.version}));'
RUN node server/build-evidence.mjs

FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS runtime
RUN apk add --no-cache bash su-exec jq openssl \
 && addgroup -S portal \
 && adduser -S -D -H -G portal -s /sbin/nologin portal \
 && addgroup -S portal-consumer \
 && adduser -S -D -H -G portal-consumer -s /sbin/nologin portal-consumer
WORKDIR /app
COPY --from=frontend-build --chown=portal:portal /build/dist/ /app/dist/
COPY --chown=root:root server/ /app/server/
COPY --chown=root:root --chmod=0644 config/portfolio.json /app/config/portfolio.json
COPY --chown=root:root --chmod=0644 config/home-assistant-addons.json /app/config/home-assistant-addons.json
COPY --chown=root:root run.sh /app/run.sh
RUN chmod 0755 /app /app/config /app/run.sh \
 && chmod 0644 /app/config/portfolio.json /app/config/home-assistant-addons.json \
 && su-exec portal:portal node -e 'for(const p of ["/app/config/portfolio.json","/app/config/home-assistant-addons.json"])JSON.parse(require("fs").readFileSync(p,"utf8"))' \
 && bash -n /app/run.sh \
 && node --version \
 && node -e 'const v=process.versions.node.split(".").map(Number); if(v[0]<20||(v[0]===20&&v[1]<11)) process.exit(1)' \
 && node --check /app/server/index.mjs \
  && node --check /app/server/agent-events.mjs \
  && node --check /app/server/agent-event-processor.mjs \
  && node --check /app/server/agent-event-poller.mjs \
  && node --check /app/server/kanban-g6-runtime.mjs \
  && node --check /app/server/agent-kanban-sync.mjs \
 && node --check /app/server/kanban.mjs \
 && node --check /app/server/credential-catalog.mjs \
 && node --check /app/server/qa-channel-probe.mjs \
 && node --check /app/server/github.mjs \
 && node --check /app/server/ingress.mjs \
 && node --check /app/server/supervisor-data.mjs \
 && node --check /app/server/supervisor-bridge.mjs \
 && node --check /app/server/runner-bridge.mjs \
 && node --check /app/server/build-evidence.mjs \
 && test -s /app/dist/index.html
EXPOSE 8099
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
 CMD node -e "fetch('http://127.0.0.1:8099/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["/app/run.sh"]
