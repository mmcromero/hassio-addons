#!/bin/sh
# The test scripts use only synthetic ephemeral keys and loopback HTTPS.
set -eu
umask 077
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT HUP INT TERM
cp "$(dirname "$0")"/shared-transfer*.mjs "$root/"
cd "$root"
openssl req -x509 -newkey rsa:3072 -nodes -days 1 -subj /CN=fixture-ca -addext 'basicConstraints=critical,CA:TRUE' -keyout ca.key -out ca.pem 2>/dev/null
for n in server client; do
 openssl req -newkey rsa:3072 -nodes -subj "/CN=$n" -keyout "$n.key" -out "$n.csr" 2>/dev/null
 if [ "$n" = server ]; then printf 'subjectAltName=DNS:localhost,DNS:45c28620-openbao.local.hass.io\nextendedKeyUsage=serverAuth\n' > ext; else printf 'extendedKeyUsage=clientAuth\n' > ext; fi
 openssl x509 -req -days 1 -in "$n.csr" -CA ca.pem -CAkey ca.key -CAcreateserial -extfile ext -out "$n.pem" 2>/dev/null
done
openssl req -x509 -newkey rsa:3072 -nodes -days 1 -subj /CN=dedicated-consumer -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=clientAuth' -keyout client.key -out client.pem 2>/dev/null
node --check shared-transfer-launcher.mjs
node shared-transfer.test.mjs
node shared-transfer-contract.test.mjs
node shared-transfer-state.test.mjs

