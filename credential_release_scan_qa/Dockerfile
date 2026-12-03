FROM ghcr.io/gitleaks/gitleaks:v8.24.3
USER root
WORKDIR /review
COPY scan/ /scan/
RUN set -eu; version="$(gitleaks version)"; echo "GITLEAKS_VERSION=$version"; case "$version" in *8.24.3*) ;; *) exit 2;; esac; test "$(uname -m)" = aarch64; echo "GITLEAKS_ARCH=ARM64"; gitleaks dir /scan --no-banner --redact=100 --exit-code=42; echo "GITLEAKS_RELEASE_SCAN=PASS"; sha256sum /scan/portal/package-lock.json; echo "GITLEAKS_INPUT_FILES=$(find /scan -type f | wc -l)"
ENTRYPOINT ["/bin/sh","-c","echo GITLEAKS_BUILD_COMPLETED; exit 0"]
