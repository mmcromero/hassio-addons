FROM ghcr.io/gitleaks/gitleaks:v8.24.3 AS scan
USER root
COPY scan/ /scan/
RUN set -eu; gitleaks dir /scan --no-banner --redact=100 --exit-code=42; printf 'OWNER_GATEWAY_SCAN=PASS files=%s\n' "$(find /scan -type f | wc -l)" >/scan-receipt
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023 AS gateway
WORKDIR /app
COPY scan/kanban_chatgpt_gateway/ ./
RUN node --check launcher.mjs && node qa/credential-final/gateway-test.mjs && printf 'CHATGPT_GATEWAY_BUILD=PASS\n' >/gateway-receipt
FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl gnupg
WORKDIR /opt/qa
COPY --from=scan /scan-receipt /scan-receipt
COPY --from=gateway /gateway-receipt /gateway-receipt
COPY scan/openbao/*.py ./
COPY scan/qa/credential-final/owner-recovery-test.py ./
RUN python3 -m py_compile init_custody.py owner-recovery-test.py
ENTRYPOINT ["/usr/bin/dumb-init","--","su-exec","openbao:openbao","sh","-c","set -e; cat /scan-receipt /gateway-receipt; python3 owner-recovery-test.py; echo OWNER_GATEWAY_QA=PASS"]
