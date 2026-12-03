FROM ghcr.io/gitleaks/gitleaks:v8.24.3 AS scan
USER root
COPY scan/ /scan/
RUN set -eu; version="$(gitleaks version)"; case "$version" in *8.24.3*) ;; *) exit 2;; esac; test "$(uname -m)" = aarch64; gitleaks dir /scan --no-banner --redact=100 --exit-code=42; printf 'GITLEAKS_RELEASE_SCAN=PASS files=%s\n' "$(find /scan -type f | wc -l)" >/receipt
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
RUN apk add --no-cache python3 openssl
COPY --from=scan /receipt /receipt
WORKDIR /qa
COPY scan/openbao/*.py ./
COPY scan/direct-credential-consumer/direct-consumer*.mjs ./
COPY scan/portal-governanca/server/direct-pilot.mjs ./
COPY check.mjs ./
RUN python3 -m py_compile direct_maintenance.py admin_runtime.py && node --check direct-consumer-service.mjs && node --check direct-consumer.mjs
CMD ["sh","-c","set -e; cat /receipt; python3 direct_maintenance_test.py; python3 credential_lifecycle_test.py; python3 direct_delivery_test.py; node check.mjs; echo DIRECT_MAINTENANCE_QA_RESULT=PASS"]
