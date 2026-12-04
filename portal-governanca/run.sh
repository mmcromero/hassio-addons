#!/bin/bash
set -euo pipefail
OPTIONS_FILE="/data/options.json"
if [ ! -r "$OPTIONS_FILE" ]; then
  echo "[ERROR] Opções do add-on indisponíveis; início recusado" >&2
  exit 1
fi
GITHUB_TOKEN="$(jq -r '.github_token // empty' "$OPTIONS_FILE")"
GITHUB_WRITE_TOKEN="$(jq -r '.github_write_token // empty' "$OPTIONS_FILE")"
GITHUB_PROJECTS_TOKEN="$(jq -r '.github_projects_token // empty' "$OPTIONS_FILE")"
N8N_BASE_URL="$(jq -r '.n8n_base_url // empty' "$OPTIONS_FILE")"
N8N_API_KEY="$(jq -r '.n8n_api_key // empty' "$OPTIONS_FILE")"
N8N_INTERNAL_PEER="$(jq -r '.n8n_internal_peer // empty' "$OPTIONS_FILE")"
FACTORY_RUNNER_DISPATCH_TOKEN="$(jq -r '.factory_runner_dispatch_token // empty' "$OPTIONS_FILE")"
# O ledger é persistente e append-only. Preparar o arquivo como root e transferir
# somente sua propriedade ao usuário não-root do BFF, sem alterar seu conteúdo.
LEDGER_PATH="/data/portal-ledger.ndjson"
if [ -L "$LEDGER_PATH" ] || { [ -e "$LEDGER_PATH" ] && [ ! -f "$LEDGER_PATH" ]; }; then
  echo "[ERROR] Caminho do ledger não é um arquivo regular; início recusado" >&2
  exit 1
fi
if [ ! -e "$LEDGER_PATH" ]; then
  : > "$LEDGER_PATH"
fi
chown portal:portal "$LEDGER_PATH"
chmod 0600 "$LEDGER_PATH"
# Cache GitHub: /data pertence ao Supervisor; liberar somente este diretório dedicado.
CACHE_DIR="/data/portal-cache"
if [ -L "$CACHE_DIR" ] || { [ -e "$CACHE_DIR" ] && [ ! -d "$CACHE_DIR" ]; }; then
  echo "[ERROR] Caminho do cache GitHub não é um diretório regular; início recusado" >&2
  exit 1
fi
mkdir -p "$CACHE_DIR"
if [ -L "$CACHE_DIR" ] || [ ! -d "$CACHE_DIR" ]; then
  echo "[ERROR] Diretório do cache GitHub não é seguro; início recusado" >&2
  exit 1
fi
chown portal:portal "$CACHE_DIR"
chmod 0700 "$CACHE_DIR"
CACHE_FILE="$CACHE_DIR/portfolio-snapshot.json"
if [ -L "$CACHE_FILE" ] || { [ -e "$CACHE_FILE" ] && [ ! -f "$CACHE_FILE" ]; }; then
  echo "[ERROR] Caminho do cache GitHub não é um arquivo regular; início recusado" >&2
  exit 1
fi
if [ -e "$CACHE_FILE" ]; then
  chown portal:portal "$CACHE_FILE"
  chmod 0600 "$CACHE_FILE"
fi
# MCP Kanban: opt-in explícito, sem novos ports e sem reutilizar tokens existentes.
CREDENTIAL_ADMIN_ENABLED="$(jq -r '.credential_admin_enabled == true' "$OPTIONS_FILE")"
CREDENTIAL_ADMIN_DIRECTORY="/data/credential-admin"
if [ "$(jq -r '.owner_pilot_prepare == true' "$OPTIONS_FILE")" = true ]; then
  if jq -e '(.credential_admin_enabled == true) or (.kanban_mcp_enabled == true) or (.credential_qa_prepare == true) or ((.live_direct_qa // "") != "")' "$OPTIONS_FILE" >/dev/null; then
    echo "OWNER_PORTAL_IDENTITIES=DISABLED_CONFLICT"
  else
    if [ ! -e "$CREDENTIAL_ADMIN_DIRECTORY" ] && [ ! -L "$CREDENTIAL_ADMIN_DIRECTORY" ]; then
      mkdir -m 0700 "$CREDENTIAL_ADMIN_DIRECTORY" && chown portal:portal "$CREDENTIAL_ADMIN_DIRECTORY"
    fi
    if ! su-exec portal:portal env -i PATH=/usr/local/bin:/usr/bin:/bin PORTAL_OWNER_PEERS="$(jq -r '.owner_peers_json // "{}"' "$OPTIONS_FILE")" node /app/server/owner-pilot-prepare.mjs; then
      echo "OWNER_PORTAL_IDENTITIES=PREPARE_FAILED"
    fi
  fi
fi
if [ "$CREDENTIAL_ADMIN_ENABLED" = true ] && { [ -L "$CREDENTIAL_ADMIN_DIRECTORY" ] || [ ! -d "$CREDENTIAL_ADMIN_DIRECTORY" ]; }; then
  echo "[WARN] Administração de credenciais desativada: configuração protegida indisponível" >&2
  CREDENTIAL_ADMIN_ENABLED=false
fi
EXTERNAL_PROFILE_ADMIN_DIRECTORY=""
if [ "$CREDENTIAL_ADMIN_ENABLED" = true ]; then
  EXTERNAL_PROFILE_ADMIN_DIRECTORY="$CREDENTIAL_ADMIN_DIRECTORY"
fi
KANBAN_MCP_MANAGED_GRANTS="$(jq -r '.kanban_mcp_managed_grants == true' "$OPTIONS_FILE")"
KANBAN_DIRECT_ENABLED="$(jq -r '.kanban_direct_enabled == true' "$OPTIONS_FILE")"
KANBAN_MCP_TLS_ENABLED="$(jq -r '.kanban_mcp_tls_enabled == true' "$OPTIONS_FILE")"
KANBAN_MCP_ENABLED="$(jq -r '.kanban_mcp_enabled == true' "$OPTIONS_FILE")"
KANBAN_MCP_ALLOW_N8N="$(jq -r '.kanban_mcp_allow_n8n == true' "$OPTIONS_FILE")"
KANBAN_G6_MCP_ENABLED="$(jq -r '.kanban_g6_mcp_enabled == true' "$OPTIONS_FILE")"
KANBAN_EVENT_SYNC_ENABLED="$(jq -r '.kanban_event_sync_enabled == true' "$OPTIONS_FILE")"
KANBAN_EVENT_SYNC_TARGETS="$(jq -r '.kanban_event_sync_targets // "[]"' "$OPTIONS_FILE")"
KANBAN_EVENT_SYNC_JOURNAL_DIR="/data/kanban-event-sync-journal"
KANBAN_EVENT_SYNC_AGENT_JOURNAL_DIR="/data/kanban-event-sync-operations"
AGENT_EVENT_POLL_JOURNAL_DIR="/data/agent-event-poll-journal"
if [ "$KANBAN_EVENT_SYNC_ENABLED" = true ]; then
  prepare_private_directory() {
    local directory="$1"
    if [ -L "$directory" ] || { [ -e "$directory" ] && [ ! -d "$directory" ]; }; then return 1; fi
    mkdir -p "$directory" || return 1
    chown portal:portal "$directory" || return 1
    chmod 0700 "$directory" || return 1
  }
  if ! prepare_private_directory "$KANBAN_EVENT_SYNC_JOURNAL_DIR" || \
     ! prepare_private_directory "$KANBAN_EVENT_SYNC_AGENT_JOURNAL_DIR" || \
     ! prepare_private_directory "$AGENT_EVENT_POLL_JOURNAL_DIR"; then
    echo "[WARN] Sincronização automática do Kanban desativada: journals privados indisponíveis" >&2
    KANBAN_EVENT_SYNC_ENABLED=false
  fi
fi
KANBAN_G6_CREDENTIAL_DIRECTORY="/data/kanban-g6-credentials"
KANBAN_G6_JOURNAL_DIR="/data/kanban-g6-journal"
if [ "$KANBAN_G6_MCP_ENABLED" = true ]; then
  if [ "$CREDENTIAL_ADMIN_ENABLED" != true ] || [ "$KANBAN_MCP_MANAGED_GRANTS" != true ] || \
     [ "$KANBAN_MCP_TLS_ENABLED" != true ] || [ "$KANBAN_DIRECT_ENABLED" = true ]; then
    echo "[WARN] MCP G6 desativado: exige administração mTLS, grants gerenciados e listener TLS privado" >&2
    KANBAN_G6_MCP_ENABLED=false
  elif [ -L "$KANBAN_G6_JOURNAL_DIR" ] || { [ -e "$KANBAN_G6_JOURNAL_DIR" ] && [ ! -d "$KANBAN_G6_JOURNAL_DIR" ]; }; then
    echo "[WARN] MCP G6 desativado: journal isolado inválido" >&2
    KANBAN_G6_MCP_ENABLED=false
  elif ! mkdir -p "$KANBAN_G6_JOURNAL_DIR" || ! chown portal:portal "$KANBAN_G6_JOURNAL_DIR" || ! chmod 0700 "$KANBAN_G6_JOURNAL_DIR"; then
    echo "[WARN] MCP G6 desativado: journal isolado indisponível" >&2
    KANBAN_G6_MCP_ENABLED=false
  fi
fi
KANBAN_MCP_GRANTS_JSON=""
KANBAN_MCP_JOURNAL_DIR="/data/kanban-agent-journal"
if [ "$KANBAN_MCP_ENABLED" = true ]; then
  if [ -L "$KANBAN_MCP_JOURNAL_DIR" ] || { [ -e "$KANBAN_MCP_JOURNAL_DIR" ] && [ ! -d "$KANBAN_MCP_JOURNAL_DIR" ]; }; then
    echo "[WARN] MCP Kanban desativado: diretório de journal inválido" >&2
    KANBAN_MCP_ENABLED=false
  elif mkdir -p "$KANBAN_MCP_JOURNAL_DIR" && chown portal:portal "$KANBAN_MCP_JOURNAL_DIR" && chmod 0700 "$KANBAN_MCP_JOURNAL_DIR"; then
    KANBAN_MCP_GRANTS_JSON="$(jq -r '.kanban_mcp_grants_json // empty' "$OPTIONS_FILE")"
  else
    echo "[WARN] MCP Kanban desativado: journal indisponível" >&2
    KANBAN_MCP_ENABLED=false
  fi
fi
# Synthetic identity preparation, independent of credential administration.
# Only public peer certificates/fingerprints are accepted in options.
if [ "$(jq -r '.credential_qa_prepare == true' "$OPTIONS_FILE")" = true ]; then
  if jq -e '(.credential_admin_enabled == true) or (.kanban_mcp_managed_grants == true) or (.kanban_mcp_tls_enabled == true) or (.kanban_mcp_enabled == true) or (.kanban_mcp_allow_n8n == true)' "$OPTIONS_FILE" >/dev/null; then
    echo "CREDENTIAL_QA_CHANNEL=DISABLED_CONFLICT"
  else
    QA_ROOT=/data/credential-qa
    QA_READY=true
    if [ ! -e "$QA_ROOT" ] && [ ! -L "$QA_ROOT" ]; then
      if ! (mkdir -m 0700 "$QA_ROOT" && chown portal:portal "$QA_ROOT"); then QA_READY=false; fi
    fi
    if [ "$QA_READY" = true ] && su-exec portal:portal env -i PATH=/usr/local/bin:/usr/bin:/bin sh /app/server/credential-identity-prepare.sh "$QA_ROOT" portal; then
      QA_PEER_CERT="$(jq -r '.credential_qa_peer_cert | if type=="string" then . else "" end' "$OPTIONS_FILE")"
      QA_PEER_SHA="$(jq -r '.credential_qa_peer_sha | if type=="string" then . else "" end' "$OPTIONS_FILE")"
      if ! su-exec portal:portal env -i PATH=/usr/local/bin:/usr/bin:/bin PORTAL_CREDENTIAL_QA_PREPARE=true PORTAL_CREDENTIAL_QA_PEER_CERT="$QA_PEER_CERT" PORTAL_CREDENTIAL_QA_PEER_SHA="$QA_PEER_SHA" node --input-type=module -e 'import {runQaChannelProbe} from "/app/server/qa-channel-probe.mjs"; await runQaChannelProbe(process.env)'; then
        echo "CREDENTIAL_QA_CHANNEL=PROBE_START_FAILED"
      fi
      unset QA_PEER_CERT QA_PEER_SHA
    else
      echo "CREDENTIAL_QA_CHANNEL=PREPARE_FAILED"
    fi
  fi
fi
# Separate disposable QA identities; do not touch the administrative store.
LIVE_DIRECT_QA="$(jq -r '.live_direct_qa // empty' "$OPTIONS_FILE")"
if [ -n "$LIVE_DIRECT_QA" ]; then
  LIVE_QA_DIR=/data/credential-live-qa
  if [ ! -e "$LIVE_QA_DIR" ] && [ ! -L "$LIVE_QA_DIR" ]; then
    mkdir -m 0700 "$LIVE_QA_DIR" && chown portal:portal "$LIVE_QA_DIR" || LIVE_DIRECT_QA=""
  fi
  if [ -L "$LIVE_QA_DIR" ] || [ ! -d "$LIVE_QA_DIR" ]; then LIVE_DIRECT_QA=""; fi
fi
SUPERVISOR_READ_TOKEN="${SUPERVISOR_TOKEN:-}"
# A credencial do Supervisor é entregue somente ao bridge dedicado.
# O papel "default" autoriza leitura de status/info, sem privilégios manager.
if [ -n "$SUPERVISOR_READ_TOKEN" ]; then
  su-exec 65534:65534 env -i \
    PATH=/usr/local/bin:/usr/bin:/bin \
    NODE_ENV=production \
    SUPERVISOR_TOKEN="$SUPERVISOR_READ_TOKEN" \
    node /app/server/supervisor-bridge.mjs &
else
  echo "[WARN] Token Supervisor ausente; inventário HA ficará indisponível" >&2
fi
# Remover aliases e token do shell antes de iniciar o BFF principal.
unset SUPERVISOR_TOKEN HASSIO_TOKEN SUPERVISOR_API SUPERVISOR_READ_TOKEN
# The staged consumer uses its own UID, root-owned code, private TLS files and no BFF environment.
EMBEDDED_CONSUMER=/data/embedded-direct-consumer
if [ -f "$EMBEDDED_CONSUMER/settings.json" ] && [ ! -L "$EMBEDDED_CONSUMER" ]; then
  (
    umask 077
    ulimit -c 0
    exec su-exec portal-consumer:portal-consumer env -i PATH=/usr/local/bin:/usr/bin:/bin \
      node /app/server/direct-consumer-launcher.mjs --embedded
  ) &
fi
# Monitor da Forja: perfil Tailscale sem segredo; opt-in permanece desativado por padrão.
FORJA_MONITOR_PROFILE=""
if [ "$(jq -r '.forja_monitor_live_enabled == true' "$OPTIONS_FILE")" = true ]; then
  MONITOR_DIR="/data/forja-monitor-tailscale-v1"
  MONITOR_PROFILE="$MONITOR_DIR/profile.json"
  MONITOR_PROFILE_CONTENT='{"mode":"live","authMode":"tailscale-app-capabilities","origin":"https://forja-01.taila6d74.ts.net:8443","connectAddress":"100.91.192.102","cacheFile":"/data/portal-cache/forja-monitor-live-v1.json"}'
  MONITOR_READY=true
  if [ -L "$MONITOR_DIR" ] || { [ -e "$MONITOR_DIR" ] && [ ! -d "$MONITOR_DIR" ]; }; then
    MONITOR_READY=false
  elif [ ! -e "$MONITOR_DIR" ]; then
    if ! mkdir -m 0700 "$MONITOR_DIR" || ! chown portal:portal "$MONITOR_DIR"; then
      MONITOR_READY=false
    fi
  fi
  if [ "$MONITOR_READY" = true ] && [ "$(stat -c '%u:%a' "$MONITOR_DIR" 2>/dev/null || true)" != "$(id -u portal):700" ]; then
    MONITOR_READY=false
  fi
  if [ "$MONITOR_READY" = true ] && [ ! -e "$MONITOR_PROFILE" ] && [ ! -L "$MONITOR_PROFILE" ]; then
    MONITOR_TMP="$MONITOR_DIR/.profile-$$"
    if (umask 077; printf '%s\n' "$MONITOR_PROFILE_CONTENT" > "$MONITOR_TMP") && chown portal:portal "$MONITOR_TMP" && chmod 0600 "$MONITOR_TMP"; then
      mv -n "$MONITOR_TMP" "$MONITOR_PROFILE" || true
      rm -f "$MONITOR_TMP"
    else
      rm -f "$MONITOR_TMP"
      MONITOR_READY=false
    fi
  fi
  if [ "$MONITOR_READY" = true ] && [ -f "$MONITOR_PROFILE" ] && [ ! -L "$MONITOR_PROFILE" ] &&
     [ "$(stat -c '%u:%a' "$MONITOR_PROFILE" 2>/dev/null || true)" = "$(id -u portal):600" ] &&
     jq -e 'type=="object" and (keys|sort)==["authMode","cacheFile","connectAddress","mode","origin"] and .mode=="live" and .authMode=="tailscale-app-capabilities" and .origin=="https://forja-01.taila6d74.ts.net:8443" and .connectAddress=="100.91.192.102" and .cacheFile=="/data/portal-cache/forja-monitor-live-v1.json"' "$MONITOR_PROFILE" >/dev/null 2>&1; then
    FORJA_MONITOR_PROFILE="$MONITOR_PROFILE"
  else
    echo "[WARN] Monitor da Forja permanece desativado: perfil Tailscale ausente ou inválido" >&2
  fi
fi
# Whitelist explícita: Node principal nunca recebe credenciais do Supervisor.
exec su-exec portal:portal env -i \
  PATH=/usr/local/bin:/usr/bin:/bin \
  NODE_ENV=production \
  PORTAL_FORJA_MONITOR_CONFIG="$FORJA_MONITOR_PROFILE" \
  PORTAL_LIVE_DIRECT_QA="$LIVE_DIRECT_QA" \
  PORTAL_MODE=ingress \
  PORTAL_HOST=0.0.0.0 \
  PORT=8099 \
  TZ="${TZ:-UTC}" \
  HA_BRIDGE_URL="http://127.0.0.1:8098" \
  GITHUB_TOKEN="$GITHUB_TOKEN" \
  GITHUB_WRITE_TOKEN="$GITHUB_WRITE_TOKEN" \
  GITHUB_PROJECTS_TOKEN="$GITHUB_PROJECTS_TOKEN" \
  N8N_BASE_URL="$N8N_BASE_URL" \
  N8N_API_KEY="$N8N_API_KEY" \
  N8N_INTERNAL_PEER="$N8N_INTERNAL_PEER" \
  FACTORY_RUNNER_DISPATCH_TOKEN="$FACTORY_RUNNER_DISPATCH_TOKEN" \
  PORTAL_GITHUB_CACHE_PATH="$CACHE_FILE" \
  PORTAL_CREDENTIAL_ADMIN_ENABLED="$CREDENTIAL_ADMIN_ENABLED" \
  PORTAL_CREDENTIAL_ADMIN_DIRECTORY="$CREDENTIAL_ADMIN_DIRECTORY" \
  PORTAL_EXTERNAL_PROFILE_ADMIN_DIRECTORY="$EXTERNAL_PROFILE_ADMIN_DIRECTORY" \
  PORTAL_KANBAN_DIRECT_ENABLED="$KANBAN_DIRECT_ENABLED" \
  PORTAL_KANBAN_MCP_MANAGED_GRANTS="$KANBAN_MCP_MANAGED_GRANTS" \
  PORTAL_KANBAN_MCP_TLS_ENABLED="$KANBAN_MCP_TLS_ENABLED" \
  PORTAL_KANBAN_MCP_ENABLED="$KANBAN_MCP_ENABLED" \
  PORTAL_KANBAN_MCP_ALLOW_N8N="$KANBAN_MCP_ALLOW_N8N" \
  PORTAL_KANBAN_MCP_GRANTS_JSON="$KANBAN_MCP_GRANTS_JSON" \
  PORTAL_KANBAN_MCP_JOURNAL_DIR="$KANBAN_MCP_JOURNAL_DIR" \
  PORTAL_KANBAN_G6_MCP_ENABLED="$KANBAN_G6_MCP_ENABLED" \
  PORTAL_KANBAN_G6_CREDENTIAL_DIRECTORY="$KANBAN_G6_CREDENTIAL_DIRECTORY" \
  PORTAL_KANBAN_G6_JOURNAL_DIR="$KANBAN_G6_JOURNAL_DIR" \
  PORTAL_KANBAN_EVENT_SYNC_ENABLED="$KANBAN_EVENT_SYNC_ENABLED" \
  PORTAL_KANBAN_EVENT_SYNC_TARGETS="$KANBAN_EVENT_SYNC_TARGETS" \
  PORTAL_KANBAN_EVENT_SYNC_JOURNAL_DIR="$KANBAN_EVENT_SYNC_JOURNAL_DIR" \
  PORTAL_KANBAN_EVENT_SYNC_AGENT_JOURNAL_DIR="$KANBAN_EVENT_SYNC_AGENT_JOURNAL_DIR" \
  PORTAL_AGENT_EVENT_POLL_JOURNAL_DIR="$AGENT_EVENT_POLL_JOURNAL_DIR" \
  node /app/server/index.mjs
