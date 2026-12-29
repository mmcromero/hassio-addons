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
key_state=$(CENTRAL_MCP_TUNNEL_SERVICE_UID="$(id -u central)" CENTRAL_MCP_TUNNEL_SERVICE_GID="$(id -g central)" /usr/local/bin/node /app/server/tunnel-credential.mjs)
native_enabled=$(jq -r '.mcp_universal_enabled == true' /data/options.json)
delivery_enabled=$(jq -r '.credential_delivery_enabled == true' /data/options.json)
https_url=$(jq -r '.owner_https_url // ""' /data/options.json)
native_state=missing
if [ "$native_enabled" = true ]; then
  native_state=$(CENTRAL_SERVICE_UID="$(id -u central)" CENTRAL_SERVICE_GID="$(id -g central)" /usr/local/bin/node /app/server/native-token-prepare.mjs) || native_state=unavailable
fi
exec su-exec central:central env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_ENV=production PORT=8099 CENTRAL_METADATA_WRITES_ENABLED="$metadata" CENTRAL_SECRET_WRITES_ENABLED="$secrets" CENTRAL_MCP_TRANSPORT_MODE="$transport" CENTRAL_MCP_TUNNEL_ID="$tunnel_id" CENTRAL_MCP_TUNNEL_API_KEY_FILE=/data/central/tunnel-api-key CENTRAL_MCP_TUNNEL_KEY_STATE="$key_state" CENTRAL_NATIVE_MCP_ENABLED="$native_enabled" CENTRAL_NATIVE_MCP_KEY_STATE="$native_state" CENTRAL_DELIVERY_ENABLED="$delivery_enabled" CENTRAL_HTTPS_URL="$https_url" CENTRAL_CATALOG_PATH=/data/central/credential-catalog.json CENTRAL_OPENBAO_ADMIN_DIRECTORY=/data/central/openbao-admin node /app/server/index.mjs
