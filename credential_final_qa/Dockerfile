FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl
WORKDIR /opt/qa
COPY *.py ./
RUN python3 -m py_compile *.py
ENTRYPOINT ["/usr/bin/dumb-init","--","su-exec","openbao:openbao","sh","-c","set -e; python3 service-test.py; python3 credential_lifecycle_test.py; python3 direct_delivery_test.py; python3 direct_maintenance_test.py; python3 backup_scheduler_test.py; echo CREDENTIAL_FINAL_F1_QA=PASS"]
