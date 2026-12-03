FROM ghcr.io/openbao/openbao@sha256:ba4b133eb9586630024e71a617e66f37f29cc3534cdd46a6233e098ceded8dc9
USER root
RUN apk add --no-cache python3 openssl gnupg && bao version
WORKDIR /opt/openbao-ha
COPY --chmod=0644 runtime.py contract_test.py config.yaml memory_monitor.py memory_test.py snapshot_backup.py snapshot_test.py provision.py provision_test.py n8n_lifecycle.py n8n_lifecycle_test.py credential_lifecycle.py credential_lifecycle_test.py credential_journal.py portal_grants.py backup_delivery.py credential_admin.py backup_job.py backup_scheduler.py backup_scheduler_test.py lease_identity.py service_identity.py bootstrap_service_identities.py direct_risk_gate.py direct_risk_gate_test.py direct_delivery.py direct_delivery_test.py direct_maintenance.py direct_maintenance_test.py admin_runtime.py bootstrap_credentials.py init_custody.py owner_recovery.py owner_identity.py owner_panel.py owner_pilot_gate.py qa_channel.py n8n_tls_probe.py credential-identity-prepare.sh channel_test.py ./
RUN python3 -m py_compile runtime.py memory_monitor.py snapshot_backup.py snapshot_test.py provision.py provision_test.py && python3 contract_test.py && python3 memory_test.py && python3 direct_risk_gate_test.py && python3 n8n_lifecycle_test.py && python3 credential_lifecycle_test.py && python3 direct_delivery_test.py && python3 direct_maintenance_test.py && python3 backup_scheduler_test.py && python3 -m py_compile qa_channel.py n8n_tls_probe.py owner_recovery.py owner_identity.py owner_panel.py && python3 channel_test.py
COPY run.sh /usr/local/bin/openbao-ha
COPY --chmod=0644 owner_ceremony_test.py owner_panel_js_test.py ./
RUN apk add --no-cache --virtual .owner-ui-test nodejs && python3 owner_panel_js_test.py && apk del .owner-ui-test
RUN python3 owner_ceremony_test.py
RUN chmod 0555 /usr/local/bin/openbao-ha
ENTRYPOINT ["/usr/bin/dumb-init","--","/usr/local/bin/openbao-ha"]
CMD []
