FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl
WORKDIR /opt/pair
COPY runtime.py provision.py pair_common.py bao.py ./
RUN python3 -m py_compile bao.py pair_common.py
ENTRYPOINT ["/usr/bin/dumb-init","--","python3","/opt/pair/bao.py"]
