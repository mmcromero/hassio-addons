#!/bin/sh
set -eu
umask 077
ulimit -c 0
root=/data/kanban-gateway
[ ! -L "$root" ] || exit 1
if [ ! -e "$root" ];then mkdir -m 0700 "$root";chown node:node "$root";fi
[ "$(stat -c '%u:%a' "$root")" = "$(id -u node):700" ] || exit 1
stage=$(mktemp /data/.kanban-options-XXXXXX)
trap 'rm -f "$stage"' EXIT
jq -ce '{funnel_enabled:(.funnel_enabled==true),prepare_tunnel:(.prepare_tunnel==true),central_shared_backend:(.central_shared_backend==true),central_catalog_server_cert:(.central_catalog_server_cert//""),consumer_cert:(.consumer_cert//""),consumer_sha256:(.consumer_sha256//"")}' /data/options.json >"$stage"
chown node:node "$stage";chmod 600 "$stage";mv -f "$stage" "$root/options.json"
trap - EXIT
exec su-exec node:node env -i PATH=/usr/local/bin:/usr/bin:/bin node /app/addon/launcher.mjs
