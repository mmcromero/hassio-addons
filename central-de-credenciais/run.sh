#!/bin/sh
set -eu
umask 077
ulimit -c 0
if [ ! -e /data/central ]; then mkdir -m 0700 /data/central; chown central:central /data/central; fi
[ -d /data/central ] && [ ! -L /data/central ] && [ "$(stat -c '%u:%a' /data/central)" = "$(id -u central):700" ] || exit 1
metadata=$(jq -r '.metadata_writes_enabled == true' /data/options.json)
secrets=$(jq -r '.secret_writes_enabled == true' /data/options.json)
mcp_origin=$(jq -r '.mcp_public_origin // ""' /data/options.json)
mcp_tunnel=$(jq -r '.mcp_tunnel_mode // "disabled"' /data/options.json)
exec su-exec central:central env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_ENV=production PORT=8099 CENTRAL_METADATA_WRITES_ENABLED="$metadata" CENTRAL_SECRET_WRITES_ENABLED="$secrets" CENTRAL_MCP_PUBLIC_ORIGIN="$mcp_origin" CENTRAL_MCP_TUNNEL_MODE="$mcp_tunnel" CENTRAL_CATALOG_PATH=/data/central/credential-catalog.json CENTRAL_OPENBAO_ADMIN_DIRECTORY=/data/central/openbao-admin node /app/server/index.mjs
