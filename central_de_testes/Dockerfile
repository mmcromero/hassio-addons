FROM ghcr.io/mmcromero/central-de-testes-fixture@sha256:4050c3ddc47b7742d39a3e57c4d8e92606df44786faab7356789cc2d56eab8fa
WORKDIR /opt/qa/control
COPY host-preflight.mjs preflight-entry.mjs fixture-pin.json verify-fixture-files.mjs ./
USER 1000:1000
COPY execution-admission.mjs execution-profiles.json ./
COPY test/preflight.test.mjs test/execution-admission.test.mjs ./test/
RUN node --check host-preflight.mjs && node --check preflight-entry.mjs && node --test test/preflight.test.mjs test/execution-admission.test.mjs
ENTRYPOINT ["/usr/local/bin/node","/opt/qa/control/preflight-entry.mjs"]
CMD []
