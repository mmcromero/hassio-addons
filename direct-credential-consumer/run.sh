#!/bin/sh
set -eu
umask 077
ulimit -c 0
shared_mode="$(jq -r '.shared_transfer_mode // "disabled"' /data/options.json)"
if [ "$shared_mode" != disabled ]; then exec /app/shared-transfer/shared-transfer-run.sh; fi
root=/data/direct-consumer
[ ! -L "$root" ] || exit 1
if [ ! -e "$root" ]; then mkdir -m 0700 "$root";chown node:node "$root";fi
[ -d "$root" ] && [ "$(stat -c '%u:%a' "$root")" = "$(id -u node):700" ] || exit 1
# Supervisor options contain only public certificates, fingerprints and flags.
# Copy an explicit allowlist into a private file; no host, token or key options.
stage=$(mktemp /data/.direct-options-XXXXXX)
trap 'rm -f "$stage"' EXIT HUP INT TERM
jq -ce '{enabled:(.enabled==true),prepare_identity:(.prepare_identity==true),delivery_cert:(.delivery_cert//""),delivery_sha256:(.delivery_sha256//""),agent_cert:(.agent_cert//""),agent_sha256:(.agent_sha256//""),portal_cert:(.portal_cert//""),portal_sha256:(.portal_sha256//"")}' /data/options.json >"$stage"
chown node:node "$stage";chmod 600 "$stage"
[ ! -L /data/direct-consumer-options.json ] || exit 1
mv "$stage" /data/direct-consumer-options.json
trap - EXIT HUP INT TERM
if jq -e '.prepare_identity == true and .enabled == false' /data/direct-consumer-options.json >/dev/null;then
 su-exec node:node sh /app/prepare-identity.sh "$root"
fi
exec su-exec node:node env -i PATH=/usr/local/bin:/usr/bin:/bin node /app/direct-consumer-launcher.mjs
