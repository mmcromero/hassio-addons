# Disposable n8n POC, exact image used by previously approved ARM64 QA.
FROM ghcr.io/hassio-addons/n8n:0.6.0@sha256:b7a2f8389121f3d2593aa64b3f28cc9a2e21f5e898b079d4290d12a7d2e4f34c
USER root
RUN apk add --no-cache libcrypto3 libssl3 python3 openssl su-exec && addgroup -S qa && adduser -S -D -H -G qa -s /sbin/nologin qa
WORKDIR /opt/pull-poc
COPY --chmod=0644 PullQa.node.js PullQaApi.credentials.js poc.py ./
RUN test "$(uname -m)" = aarch64 && test "$(/opt/node_modules/.bin/n8n --version | tail -n 1)" = 2.47.3 && node --check PullQa.node.js && node --check PullQaApi.credentials.js && python3 -m py_compile poc.py && python3 poc.py
HEALTHCHECK NONE
ENTRYPOINT ["python3","/opt/pull-poc/poc.py","--real"]
CMD []
