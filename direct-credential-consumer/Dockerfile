FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
RUN apk add --no-cache openssl su-exec jq
WORKDIR /app
COPY direct-consumer.mjs direct-consumer-service.mjs direct-consumer-launcher.mjs run.sh prepare-identity.sh ./
RUN chmod 0555 run.sh prepare-identity.sh && sh -n run.sh && sh -n prepare-identity.sh && node --check direct-consumer-launcher.mjs && node --check direct-consumer-service.mjs && node --check direct-consumer.mjs
COPY shared-transfer/ ./shared-transfer/
RUN chmod 0555 shared-transfer/shared-transfer-run.sh shared-transfer/test.sh && sh -n shared-transfer/shared-transfer-run.sh && shared-transfer/test.sh
CMD ["/app/run.sh"]
