FROM ghcr.io/openbao/openbao@sha256:6a68ede0364092d8b93c12f8ea3b8ff1305925a8024511354a0d79a7cca68f23
USER root
RUN apk add --no-cache python3 openssl && bao version
WORKDIR /opt/openbao-ha
COPY --chmod=0644 runtime.py contract_test.py memory_monitor.py memory_test.py snapshot_backup.py snapshot_test.py provision.py provision_test.py n8n_lifecycle.py n8n_lifecycle_test.py credential_lifecycle.py credential_lifecycle_test.py credential_journal.py portal_grants.py backup_delivery.py credential_admin.py backup_job.py backup_scheduler.py backup_scheduler_test.py lease_identity.py admin_runtime.py bootstrap_credentials.py init_custody.py ./
COPY --chmod=0644 source-config.yaml ./config.yaml
RUN python3 -m py_compile runtime.py memory_monitor.py snapshot_backup.py snapshot_test.py provision.py provision_test.py && python3 contract_test.py && python3 memory_test.py && python3 n8n_lifecycle_test.py && python3 credential_lifecycle_test.py && python3 backup_scheduler_test.py
COPY run.sh /usr/local/bin/openbao-ha
RUN chmod 0555 /usr/local/bin/openbao-ha
# QA only: preserve the real launcher, stage synthetic trust locally.
RUN apk add --no-cache gnupg
COPY --chmod=0644 lab.py /opt/openbao-ha/lab.py
RUN python3 -m py_compile /opt/openbao-ha/lab.py
ENTRYPOINT ["/usr/bin/dumb-init","--","python3","/opt/openbao-ha/lab.py","bao"]
CMD []
