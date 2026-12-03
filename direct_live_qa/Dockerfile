FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl
WORKDIR /opt/qa
COPY *.py run.sh ./
RUN python3 -m py_compile *.py && chmod 0555 run.sh && sh -n run.sh
ENTRYPOINT ["/usr/bin/dumb-init","--","/opt/qa/run.sh"]
