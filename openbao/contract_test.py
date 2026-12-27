import yaml
from pathlib import Path
m = yaml.safe_load(Path("config.yaml").read_text())
assert m["name"] == "Fábrica de Ideias - OpenBao"
assert m["arch"] == ["aarch64"] and m["boot"] == "manual"
assert m["ingress"] is True and m["ingress_port"] == 8099 and m["panel_admin"] is True
assert m["options"] == {"local_auto_unseal_enabled": False, "owner_https_url": "", "shared_current_memory_enabled": False, "shared_owner_warning_grants_json": "[]", "owner_vault_only": False, "kanban_personal_read_enabled": False, "backup_schedule_enabled": False, "credential_admin_enabled": False, "credential_qa_prepare": False, "credential_qa_peer_cert": "", "credential_qa_peer_sha": "", "owner_setup_enabled": False, "external_admin_prepare_enabled": False, "owner_peers_json": "{}"}
assert m["schema"] == {"local_auto_unseal_enabled": "bool", "owner_https_url": "str?", "shared_current_memory_enabled": "bool", "shared_owner_warning_grants_json": "str?", "owner_vault_only": "bool", "kanban_personal_read_enabled": "bool", "backup_schedule_enabled": "bool", "credential_admin_enabled": "bool", "credential_qa_prepare": "bool", "credential_qa_peer_cert": "str?", "credential_qa_peer_sha": "str?", "owner_setup_enabled": "bool", "external_admin_prepare_enabled": "bool", "owner_peers_json": "str?"}
for k in ("ports", "host_network", "privileged", "docker_api", "hassio_api", "homeassistant_api", "full_access", "map"):
    assert k not in m, k
print("OPENBAO_MANIFEST_CONTRACT=PASS", flush=True)

source = Path("runtime.py").read_text()
assert 'audit "file" "file"' in source
assert "unsafe_allow_api_audit_creation" not in source
assert 'client.put("sys/audit/' not in source

assert 'from memory_monitor import record, supervise' in source
assert 'VERSION = "0.1.0-test.3"' in source
