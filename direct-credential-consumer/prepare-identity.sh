#!/bin/sh
# Generate distinct identities only once. No export of private material or replacement of existing keys.
set -eu
umask 077
root=$1
[ "$root" = /data/direct-consumer ] && [ ! -L "$root" ] && [ "$(stat -c '%u:%a' "$root")" = "$(id -u):700" ] || exit 1
lock=$root/.prepare-lock
mkdir "$lock"
stage=$(mktemp -d "$root/.identity-XXXXXX")
trap 'rm -f "$stage"/*.pem;rmdir "$stage";rmdir "$lock"' EXIT
for kind in server client;do
 cert=$root/$kind.pem;key=$root/$kind-key.pem
 if [ -e "$cert" ] || [ -e "$key" ] || [ -L "$cert" ] || [ -L "$key" ];then
  [ -f "$cert" ] && [ -f "$key" ] && [ ! -L "$cert" ] && [ ! -L "$key" ] || exit 1
  continue
 fi
 openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 90 -subj /CN=45c28620-direct-credential-consumer \
  -addext 'subjectAltName=DNS:45c28620-direct-credential-consumer' \
  -addext 'basicConstraints=critical,CA:FALSE' \
  -addext 'keyUsage=critical,digitalSignature,keyEncipherment' \
  -addext "extendedKeyUsage=${kind}Auth" \
  -keyout "$stage/$kind-key.pem" -out "$stage/$kind.pem" >/dev/null 2>&1
 chmod 600 "$stage/$kind-key.pem" "$stage/$kind.pem"
 # A partial move fails closed on next startup. Never overwrite an existing identity.
 [ ! -e "$cert" ] && [ ! -e "$key" ] && [ ! -L "$cert" ] && [ ! -L "$key" ] || exit 1
 mv "$stage/$kind-key.pem" "$key";mv "$stage/$kind.pem" "$cert"
done
