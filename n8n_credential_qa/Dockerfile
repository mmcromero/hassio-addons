# Official HA Community app v0.6.0 (upstream package.json pins n8n 2.47.3).
# No upstream HA initialization: no credentials, mounts or integrations imported.
FROM ghcr.io/hassio-addons/n8n:0.6.0
USER root
RUN apk add --no-cache python3 openssl su-exec && addgroup -S qa && adduser -S -D -H -G qa -s /sbin/nologin qa \
 && test "$(uname -m)" = aarch64 \
 && test "$(/opt/node_modules/.bin/n8n --version | tail -n 1)" = 2.47.3
COPY --chmod=0644 lab.py /opt/credential-qa/lab.py
RUN python3 -m py_compile /opt/credential-qa/lab.py
HEALTHCHECK NONE
ENTRYPOINT ["python3","/opt/credential-qa/lab.py","n8n"]
CMD []
