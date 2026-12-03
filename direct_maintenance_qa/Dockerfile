FROM ghcr.io/gitleaks/gitleaks:v8.24.3 AS scan
USER root
COPY scan/ /scan/
RUN set -eu; version="$(gitleaks version)"; case "$version" in *8.24.3*) ;; *) exit 2;; esac; test "$(uname -m)" = aarch64; gitleaks dir /scan --no-banner --redact=100 --exit-code=42; printf 'GITLEAKS_FINAL_CANDIDATE_SCAN=PASS files=%s\n' "$(find /scan -type f | wc -l)" >/receipt
FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
COPY --from=scan /receipt /receipt
WORKDIR /app
COPY scan/portal-governanca/scripts/direct-kanban-stdio.mjs scripts/
COPY scan/qa/direct-maintenance/bridge-test.mjs qa/direct-maintenance/
RUN node --check scripts/direct-kanban-stdio.mjs
CMD ["sh","-c","set -e; cat /receipt; node qa/direct-maintenance/bridge-test.mjs; echo DIRECT_FINAL_SCAN_BRIDGE_RESULT=PASS"]
