FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
RUN apk add --no-cache python3 openssl
WORKDIR /opt/pair
COPY pair_common.py portal.py handler.mjs kanban-mcp.mjs kanban-agent.mjs ./
RUN python3 -m py_compile portal.py pair_common.py && node --check handler.mjs
CMD ["python3","/opt/pair/portal.py"]
