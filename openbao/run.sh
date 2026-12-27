#!/bin/sh
set -eu
umask 077
ulimit -c 0
dir=/data/openbao
if [ -L "$dir" ]; then echo 'OPENBAO_START=FAIL unsafe_data_path'; exit 1; fi
mkdir -p "$dir"
chown openbao:openbao "$dir"
chmod 0700 "$dir"
# Read only the opt-in flag before dropping privileges.
OPENBAO_BACKUP_SCHEDULE_ENABLED="$(python3 -c 'import json, pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("backup_schedule_enabled") is True else "false")')"
OPENBAO_CREDENTIAL_ADMIN_ENABLED="$(python3 -c 'import json, pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("credential_admin_enabled") is True else "false")')"
export OPENBAO_BACKUP_SCHEDULE_ENABLED OPENBAO_CREDENTIAL_ADMIN_ENABLED
OPENBAO_CREDENTIAL_QA_PREPARE="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("credential_qa_prepare") is True else "false")')"
OPENBAO_CREDENTIAL_QA_PEER_CERT="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); v=json.loads(p.read_text()).get("credential_qa_peer_cert","") if p.is_file() else ""; print(v if isinstance(v,str) and len(v)<=8192 else "")')"
OPENBAO_CREDENTIAL_QA_PEER_SHA="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); v=json.loads(p.read_text()).get("credential_qa_peer_sha","") if p.is_file() else ""; print(v if isinstance(v,str) and len(v)<=64 else "")')"
export OPENBAO_CREDENTIAL_QA_PREPARE OPENBAO_CREDENTIAL_QA_PEER_CERT OPENBAO_CREDENTIAL_QA_PEER_SHA
OPENBAO_OWNER_SETUP_ENABLED="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("owner_setup_enabled") is True else "false")')"
OPENBAO_OWNER_PEERS="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); v=json.loads(p.read_text()).get("owner_peers_json","{}") if p.is_file() else "{}"; print(v if isinstance(v,str) and len(v)<=32768 else "{}")')"
OPENBAO_EXTERNAL_ADMIN_PREPARE="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("external_admin_prepare_enabled") is True else "false")')"
OPENBAO_KANBAN_PERSONAL_READ="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("kanban_personal_read_enabled") is True else "false")')"
OPENBAO_OWNER_VAULT_ONLY="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("owner_vault_only") is True else "false")')"
OPENBAO_OWNER_HTTPS_URL="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); v=json.loads(p.read_text()).get("owner_https_url","") if p.is_file() else ""; print(v if isinstance(v,str) and len(v)<=512 else "")')"
OPENBAO_SHARED_CURRENT_MEMORY="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("shared_current_memory_enabled") is True else "false")')"
OPENBAO_LOCAL_AUTO_UNSEAL="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print("true" if p.is_file() and json.loads(p.read_text()).get("local_auto_unseal_enabled") is True else "false")')"
OPENBAO_SHARED_OWNER_WARNING_GRANTS="$(python3 -c 'import json,pathlib; p=pathlib.Path("/data/options.json"); print(json.loads(p.read_text()).get("shared_owner_warning_grants_json", "[]") if p.is_file() else "[]")')"
export OPENBAO_SHARED_OWNER_WARNING_GRANTS
export OPENBAO_SHARED_CURRENT_MEMORY OPENBAO_LOCAL_AUTO_UNSEAL
export OPENBAO_OWNER_VAULT_ONLY OPENBAO_OWNER_HTTPS_URL
export OPENBAO_OWNER_SETUP_ENABLED OPENBAO_OWNER_PEERS OPENBAO_EXTERNAL_ADMIN_PREPARE OPENBAO_KANBAN_PERSONAL_READ
exec su-exec openbao:openbao python3 /opt/openbao-ha/runtime.py
