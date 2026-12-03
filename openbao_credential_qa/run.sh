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
exec su-exec openbao:openbao python3 /opt/openbao-ha/runtime.py
