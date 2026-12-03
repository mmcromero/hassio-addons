#!/bin/sh
# Prepare ONLY a disposable local TLS identity. No network, secrets in stdout,
# service activation, bootstrap, or modification of existing administrative files.
set -eu
umask 077
[ "$#" -eq 2 ] || exit 2
root=$1
role=$2
case "$role" in
  portal) host=45c28620-portal-governanca ;;
  openbao) host=45c28620-openbao ;;
  *) exit 2 ;;
esac
[ -d "$root" ] && [ ! -L "$root" ] && [ "$(stat -c '%u:%a' "$root")" = "$(id -u):700" ] || exit 3
lock="$root/.prepare-lock"
mkdir "$lock" || exit 4
stage=
cleanup() {
  if [ -n "$stage" ]; then
    rm -f "$stage/server.pem" "$stage/server-key.pem" "$stage/client.pem" "$stage/client-key.pem"
    rmdir "$stage"
  fi
  rmdir "$lock"
}
trap cleanup EXIT
trap 'exit 5' HUP INT TERM
identity="$root/identity-v1"
verify_identity() {
  dir=$1
  [ -d "$dir" ] && [ ! -L "$dir" ] && [ "$(stat -c '%u:%a' "$dir")" = "$(id -u):700" ] || return 1
  for kind in server client; do
    cert="$dir/$kind.pem"
    key="$dir/$kind-key.pem"
    for file in "$cert" "$key"; do
      [ -f "$file" ] && [ ! -L "$file" ] && [ "$(stat -c '%u:%a' "$file")" = "$(id -u):600" ] || return 1
    done
    pub_cert=$(openssl x509 -in "$cert" -pubkey -noout 2>/dev/null) || return 1
    pub_key=$(openssl pkey -in "$key" -pubout 2>/dev/null) || return 1
    [ -n "$pub_cert" ] && [ "$pub_cert" = "$pub_key" ] || return 1
    openssl x509 -in "$cert" -checkend 600 -noout >/dev/null 2>&1 || return 1
    openssl verify -CAfile "$cert" -purpose "ssl$kind" -verify_hostname "$host" "$cert" >/dev/null 2>&1 || return 1
  done
  [ "$(openssl x509 -in "$dir/server.pem" -pubkey -noout)" != "$(openssl x509 -in "$dir/client.pem" -pubkey -noout)" ] || return 1
}
if [ -e "$identity" ] || [ -L "$identity" ]; then
  verify_identity "$identity" || exit 6
else
  stage=$(mktemp -d "$root/.identity-XXXXXX")
  for kind in server client; do
    openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 2 \
      -subj "/CN=$host" -addext "subjectAltName=DNS:$host" \
      -addext 'basicConstraints=critical,CA:FALSE' \
      -addext 'keyUsage=critical,digitalSignature,keyEncipherment' \
      -addext "extendedKeyUsage=${kind}Auth" \
      -keyout "$stage/$kind-key.pem" -out "$stage/$kind.pem" >/dev/null 2>&1
    chmod 600 "$stage/$kind-key.pem" "$stage/$kind.pem"
  done
  verify_identity "$stage" || exit 6
  [ ! -e "$identity" ] && [ ! -L "$identity" ] || exit 6
  mv "$stage" "$identity"
  stage=
fi
for kind in server client; do
  fingerprint=$(openssl x509 -in "$identity/$kind.pem" -noout -fingerprint -sha256 | cut -d= -f2 | tr -d ':')
  [ "${#fingerprint}" -eq 64 ] || exit 6
  public=$(openssl x509 -in "$identity/$kind.pem" -outform DER | openssl base64 -A)
  [ "${#public}" -ge 100 ] && [ "${#public}" -le 8192 ] || exit 6
  printf 'CREDENTIAL_QA_PUBLIC_IDENTITY role=%s kind=%s sha256=%s cert_der_base64=%s\n' "$role" "$kind" "$fingerprint" "$public"
done
printf 'CREDENTIAL_QA_IDENTITY_PREPARE=PASS role=%s scope=synthetic-only\n' "$role"
