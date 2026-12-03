FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS node
FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl libstdc++ libgcc
COPY --from=node /usr/local/bin/node /usr/local/bin/node
WORKDIR /opt/direct-qa
COPY runtime.py provision.py kanban-mcp.mjs kanban-agent.mjs probe.py handler.mjs ./
RUN python3 -m py_compile probe.py runtime.py provision.py && node --check handler.mjs && node --check kanban-mcp.mjs
ENTRYPOINT ["/usr/bin/dumb-init","--","su-exec","openbao:openbao","python3","/opt/direct-qa/probe.py"]
