# Candidate build: pin the actual ARM64 base image digest at RC qualification.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd -g 10001 gateway && useradd -M -u 10001 -g 10001 -s /usr/sbin/nologin gateway \
    && groupadd -g 10002 mcpoperator && useradd -M -u 10002 -g 10002 -s /usr/sbin/nologin mcpoperator
WORKDIR /opt/gateway
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ssh_raspberry_adapter.py test_ssh_raspberry_adapter.py gateway.py atlas_equivalence.py test_atlas_equivalence.py owner_panel.py test_owner_panel.py atlas_policy.py n8n_policy.py d6_private.py media_adapter.py wallet_adapter.py atendimento_adapter.py cloudflare_adapter.py ha_app_policy.py client_oauth.py manual_access.py test_gateway.py test_client_oauth.py test_manual_access.py test_memory_project_policy.py test_d6_private.py test_media_adapter.py test_wallet_adapter.py test_atendimento_adapter.py test_cloudflare_adapter.py test_ha_app_policy.py startup.py config.example.json config.yaml ./
COPY operator/migrate-shared-routes.py ./operator/migrate-shared-routes.py
# Optional privileged-operator code is copied from one canonical source;
# the production routes are not enabled without an explicit protected registry.
COPY operator/owner_operations.py operator/service_transfer.py operator/private_file_adapter.py operator/tailnet_policy.py operator/tailnet_transaction.py operator/tailnet_api.py operator/operation_coordinator.py operator/operation_panel.py operator/operation_mcp.py operator/transfer_wire.py operator/operation_registry.py operator/operator_rpc.py operator/operator_worker.py operator/tailnet_oauth.py ./
COPY operator/test_owner_operations.py operator/test_private_file_adapter.py operator/test_tailnet_policy.py operator/test_tailnet_transaction.py operator/test_tailnet_api.py operator/test_operation_panel.py operator/test_transfer_wire.py operator/test_operation_registry.py operator/test_operator_rpc.py operator/test_tailnet_oauth.py ./
RUN FR_REQUIRE_OPERATOR_SOCKET_TESTS=1 python -m unittest -q && rm test_ssh_raspberry_adapter.py test_operator_rpc.py test_tailnet_oauth.py test_atlas_equivalence.py test_transfer_wire.py test_operation_registry.py test_owner_operations.py test_private_file_adapter.py test_tailnet_policy.py test_tailnet_transaction.py test_tailnet_api.py test_operation_panel.py test_owner_panel.py test_gateway.py test_client_oauth.py test_manual_access.py test_memory_project_policy.py test_d6_private.py test_media_adapter.py test_wallet_adapter.py test_atendimento_adapter.py test_ha_app_policy.py config.example.json config.yaml
# Only startup.py provisions the dedicated data directory, then drops UID.
USER root
ENV MCP_GATEWAY_CONFIG=/config/gateway.json MCP_GATEWAY_HOST=127.0.0.1 MCP_GATEWAY_PORT=8790
ENTRYPOINT ["python","/opt/gateway/startup.py"]

