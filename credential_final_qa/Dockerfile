FROM ghcr.io/gitleaks/gitleaks:v8.24.3 AS scan
USER root
COPY scan/ /scan/
RUN set -eu; gitleaks dir /scan --no-banner --verbose --redact=100 --exit-code=42; printf 'OWNER_SETUP_SCAN=PASS files=%s\n' "$(find /scan -type f | wc -l)" >/receipt
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS js
WORKDIR /app
COPY scan/portal-governanca/server/owner-pilot-prepare.mjs ./
RUN node --check owner-pilot-prepare.mjs
COPY scan/kanban_chatgpt_gateway/ gateway/
RUN node --check gateway/launcher.mjs && node gateway/qa/credential-final/gateway-test.mjs && echo OWNER_SETUP_NODE=PASS >/receipt
FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl gnupg
WORKDIR /opt/qa
COPY --from=scan /receipt /scan-receipt
COPY --from=js /receipt /js-receipt
COPY scan/openbao/*.py ./
COPY scan/qa/*.py ./
RUN python3 -m py_compile *.py
ENTRYPOINT ["/usr/bin/dumb-init","--","su-exec","openbao:openbao","sh","-c","set -e; cat /scan-receipt /js-receipt; python3 owner-gate-test.py; python3 owner-panel-test.py; python3 credential_lifecycle_test.py; python3 direct_maintenance_test.py; echo OWNER_SETUP_QA=PASS"]
