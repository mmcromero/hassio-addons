FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS build
RUN apk add --no-cache openssl
WORKDIR /app
COPY package.json package-lock.json ./
COPY vendor/design-system ./vendor/design-system
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
COPY server ./server
COPY tests ./tests
COPY scripts ./scripts
RUN npm test && npm run build && node --check server/index.mjs
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
RUN apk add --no-cache su-exec jq openssl && addgroup -S central && adduser -S -D -H -G central central
WORKDIR /app
COPY --from=build /app/dist ./dist
COPY server ./server
COPY scripts ./scripts
COPY run.sh ./run.sh
RUN chmod 0755 /app/run.sh
EXPOSE 8099
HEALTHCHECK --interval=30s --timeout=5s CMD node -e "fetch('http://127.0.0.1:8099/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["/app/run.sh"]
