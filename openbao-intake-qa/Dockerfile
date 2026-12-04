FROM ghcr.io/openbao/openbao@sha256:ba4b133eb9586630024e71a617e66f37f29cc3534cdd46a6233e098ceded8dc9
USER root
RUN apk add --no-cache python3 py3-yaml openssl gnupg && bao version
WORKDIR /opt/openbao-ha
ARG BUILD_VERSION
RUN echo "OPENBAO_QA_BUILD_VERSION=$BUILD_VERSION"
COPY --chmod=0644 runtime.py contract_test.py candidate-config.yaml memory_monitor.py memory_test.py snapshot_backup.py snapshot_test.py provision.py provision_test.py n8n_lifecycle.py n8n_lifecycle_test.py credential_lifecycle.py credential_lifecycle_test.py credential_journal.py portal_grants.py portal_grants_test.py credential_admin_risk_gates_test.py backup_delivery.py credential_admin.py backup_job.py backup_scheduler.py backup_scheduler_test.py lease_identity.py service_identity.py bootstrap_service_identities.py direct_risk_gate.py direct_risk_gate_test.py direct_delivery.py direct_delivery_test.py direct_maintenance.py direct_maintenance_test.py universal_consumer.py private_lease_delivery.py universal_consumer_test.py admin_runtime.py bootstrap_credentials.py init_custody.py owner_recovery.py owner_identity.py owner_panel.py owner_pilot_gate.py external_credential_store.py external_credential_store_test.py external_intake.py external_intake_test.py external_intake_real_test.py external_namespace.py external_namespace_test.py namespace_admin.py namespace_admin_test.py external_admin_recovery.py external_profiles.py external_runtime.py bao_maintenance.py qa_channel.py n8n_tls_probe.py credential-identity-prepare.sh channel_test.py ./
RUN cp candidate-config.yaml config.yaml
RUN python3 -m py_compile runtime.py memory_monitor.py snapshot_backup.py snapshot_test.py provision.py provision_test.py portal_grants.py credential_admin.py admin_runtime.py
RUN python3 -c 'import tempfile; from pathlib import Path; from portal_grants import PortalGrants; d=tempfile.TemporaryDirectory(); PortalGrants(Path(d.name), "wrong", lambda _meta: True, consumer="portal-direct"); raise SystemExit("LEGACY_PROJECT_PIN_MISSING")'
RUN python3 contract_test.py
RUN python3 memory_test.py
RUN python3 direct_risk_gate_test.py
RUN python3 n8n_lifecycle_test.py
RUN python3 credential_lifecycle_test.py
RUN python3 portal_grants_test.py
RUN python3 credential_admin_risk_gates_test.py
RUN python3 direct_delivery_test.py
RUN python3 direct_maintenance_test.py
RUN python3 universal_consumer_test.py
RUN python3 external_credential_store_test.py
RUN python3 external_intake_test.py
RUN python3 external_intake_real_test.py
RUN python3 external_namespace_test.py
RUN python3 namespace_admin_test.py
RUN python3 backup_scheduler_test.py
RUN python3 -m py_compile qa_channel.py n8n_tls_probe.py owner_recovery.py owner_identity.py owner_panel.py
RUN python3 channel_test.py
COPY run.sh /usr/local/bin/openbao-ha
COPY --chmod=0644 owner_ceremony_test.py owner_panel_js_test.py namespace_admin_real_test.py external_integration_test.py ./
RUN apk add --no-cache --virtual .owner-ui-test nodejs && python3 owner_panel_js_test.py && apk del .owner-ui-test
RUN python3 owner_ceremony_test.py && python3 namespace_admin_real_test.py && python3 external_integration_test.py
RUN chmod 0555 /usr/local/bin/openbao-ha
RUN echo OPENBAO_CREDENTIAL_FINAL_QA=PASS
ENTRYPOINT ["/usr/bin/dumb-init","--","/bin/true"]
CMD []
