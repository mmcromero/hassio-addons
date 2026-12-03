FROM ghcr.io/gitleaks/gitleaks:v8.24.3 AS scan
USER root
COPY scan/ /scan/
RUN set -eu; version="$(gitleaks version)"; case "$version" in *8.24.3*) ;; *) exit 2;; esac; test "$(uname -m)" = aarch64; gitleaks dir /scan --no-banner --redact=100 --exit-code=42; printf 'CREDENTIAL_FINAL_SCAN=PASS files=%s\n' "$(find /scan -type f | wc -l)" >/receipt
FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl
WORKDIR /opt/qa
COPY --from=scan /receipt /receipt
COPY scan/*.py ./
RUN python3 -m py_compile *.py
ENTRYPOINT ["/usr/bin/dumb-init","--","su-exec","openbao:openbao","sh","-c","set -e; cat /receipt; python3 direct_risk_gate_test.py; python3 credential_lifecycle_test.py; python3 direct_maintenance_test.py; echo CREDENTIAL_FINAL_RISK_QA=PASS"]
