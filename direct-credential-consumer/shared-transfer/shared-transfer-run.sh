#!/bin/sh
# Shared transfer mode is mutually exclusive with legacy Kanban runtime.
set -eu
umask 077
ulimit -c 0
d=/data/shared-transfer
o=/config/shared-transfer
mode="$(jq -er '.shared_transfer_mode' /data/options.json)"
[ "$mode" = prepare ] || [ "$mode" = stage ] || [ "$mode" = export ]
jq -e '(.enabled==false) and (.prepare_identity==false)' /data/options.json >/dev/null
for x in "$d" "$o"; do
 [ ! -L "$x" ] || exit 1
 if [ ! -e "$x" ]; then mkdir -m 0700 "$x";chown node:node "$x";fi
 [ -d "$x" ] && [ "$(stat -c '%u:%a' "$x")" = "$(id -u node):700" ] || exit 1
done
if [ "$mode" = prepare ]; then
 if [ ! -e "$d/client.pem" ] && [ ! -e "$d/client-key.pem" ]; then
  su-exec node:node openssl req -x509 -newkey rsa:3072 -nodes -days 90 -subj /CN=Direct-Shared-Transfer-Consumer -addext 'basicConstraints=critical,CA:FALSE' -addext 'keyUsage=critical,digitalSignature,keyEncipherment' -addext 'extendedKeyUsage=clientAuth' -keyout "$d/client-key.pem" -out "$d/client.pem" 2>/dev/null
  chmod 600 "$d/client.pem" "$d/client-key.pem"
 fi
 for f in "$d/client.pem" "$d/client-key.pem";do [ -f "$f" ] && [ ! -L "$f" ] && [ "$(stat -c '%u:%a' "$f")" = "$(id -u node):600" ] || exit 1;done
 [ "$(openssl x509 -in "$d/client.pem" -pubkey -noout)" = "$(openssl pkey -in "$d/client-key.pem" -pubout)" ] || exit 1
 exec su-exec node:node node /app/shared-transfer/shared-transfer-stage.mjs prepare
fi
if [ "$mode" = stage ]; then
 t=$(mktemp /data/.shared-options-XXXXXX)
 trap 'rm -f "$t"' EXIT HUP INT TERM
 jq -er '.shared_transfer_config' /data/options.json > "$t"
 chown node:node "$t";chmod 600 "$t"
 [ ! -L /data/shared-transfer-options.json ] || exit 1
 mv "$t" /data/shared-transfer-options.json
 trap - EXIT HUP INT TERM
 exec su-exec node:node node /app/shared-transfer/shared-transfer-stage.mjs stage
fi
exec su-exec node:node node /app/shared-transfer/shared-transfer-launcher.mjs
