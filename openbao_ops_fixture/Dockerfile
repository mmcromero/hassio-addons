FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl && bao version
WORKDIR /opt/openbao-ha
COPY runtime.py ops.py backup_ops.py contract_test.py config.yaml ./
RUN python3 -m py_compile runtime.py ops.py backup_ops.py && python3 contract_test.py
COPY run.sh /usr/local/bin/openbao-ops
RUN chmod 0555 /usr/local/bin/openbao-ops
ENV OPS_ROLE=server
ENTRYPOINT ["/usr/bin/dumb-init","--","/usr/local/bin/openbao-ops"]
CMD []
