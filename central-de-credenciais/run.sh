#!/bin/sh
set -eu
umask 077
ulimit -c 0
if [ ! -e /data/central ]; then mkdir -m 0700 /data/central; chown central:central /data/central; fi
[ -d /data/central ] && [ ! -L /data/central ] && [ "$(stat -c '%u:%a' /data/central)" = "$(id -u central):700" ] || exit 1
metadata=$(jq -r '.metadata_writes_enabled == true' /data/options.json)
secrets=$(jq -r '.secret_writes_enabled == true' /data/options.json)
transport=$(jq -r '.mcp_transport_mode // "qualification"' /data/options.json)
tunnel_id=$(jq -r '.mcp_tunnel_id // ""' /data/options.json)
key_state=missing
if [ -e /config/tunnel-api-key ]; then
  key_mode=$(stat -c '%a' /config/tunnel-api-key 2>/dev/null || true)
  if [ -f /config/tunnel-api-key ] && [ ! -L /config/tunnel-api-key ] && [ "$(stat -c '%u' /config/tunnel-api-key)" = "0" ] && { [ "$key_mode" = "600" ] || [ "$key_mode" = "400" ]; }; then
    rm -f /data/central/tunnel-api-key
    if cp /config/tunnel-api-key /data/central/tunnel-api-key; then
      chown central:central /data/central/tunnel-api-key
      chmod 0600 /data/central/tunnel-api-key
      key_state=ready
    else
      rm -f /data/central/tunnel-api-key
      key_state=invalid
    fi
  else
    rm -f /data/central/tunnel-api-key
    key_state=invalid
  fi
else
  rm -f /data/central/tunnel-api-key
fi
exec su-exec central:central env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_ENV=production PORT=8099 CENTRAL_METADATA_WRITES_ENABLED="$metadata" CENTRAL_SECRET_WRITES_ENABLED="$secrets" CENTRAL_MCP_TRANSPORT_MODE="$transport" CENTRAL_MCP_TUNNEL_ID="$tunnel_id" CENTRAL_MCP_TUNNEL_API_KEY_FILE=/data/central/tunnel-api-key CENTRAL_MCP_TUNNEL_KEY_STATE="$key_state" CENTRAL_CATALOG_PATH=/data/central/credential-catalog.json CENTRAL_OPENBAO_ADMIN_DIRECTORY=/data/central/openbao-admin node /app/server/index.mjs
