#!/bin/sh
set -eu

OPTIONS_FILE="/data/options.json"
DATA_DIR="/data/central-kanban"
RUNTIME_OPTIONS="$DATA_DIR/options.json"
TEMP_OPTIONS="$DATA_DIR/options.json.tmp"

if [ -L "$OPTIONS_FILE" ] || [ ! -r "$OPTIONS_FILE" ]; then
  echo "[ERROR] Opções do add-on indisponíveis; início recusado" >&2
  exit 1
fi
if [ -L "$DATA_DIR" ] || { [ -e "$DATA_DIR" ] && [ ! -d "$DATA_DIR" ]; }; then
  echo "[ERROR] Diretório de dados da Central Kanban inválido" >&2
  exit 1
fi
mkdir -p "$DATA_DIR"
chown kanban:kanban "$DATA_DIR"
chmod 0700 "$DATA_DIR"

for directory in "$DATA_DIR/credential-admin" "$DATA_DIR/g6-credentials" "$DATA_DIR/vault-read"; do
  if [ -L "$directory" ] || { [ -e "$directory" ] && [ ! -d "$directory" ]; }; then
    echo "[ERROR] Diretório privado inválido: $directory" >&2
    exit 1
  fi
  mkdir -p "$directory"
  chown kanban:kanban "$directory"
  chmod 0700 "$directory"
done

prepare_private_files() {
  directory="$1"
  shift
  for name in "$@"; do
    file="$directory/$name"
    if [ -L "$file" ] || { [ -e "$file" ] && [ ! -f "$file" ]; }; then
      echo "[ERROR] Arquivo privado inválido: $file" >&2
      exit 1
    fi
    if [ -f "$file" ]; then
      chown kanban:kanban "$file"
      chmod 0600 "$file"
    fi
  done
}
prepare_private_files "$DATA_DIR/credential-admin" \
  origin reauth ca.pem client.pem client-key.pem mcp-server.pem mcp-server-key.pem \
  proof-ca.pem proof-fingerprint direct-consumer-ca.pem direct-consumer-fingerprint
prepare_private_files "$DATA_DIR/g6-credentials" origin ca.pem client.pem client-key.pem

if [ -L "$RUNTIME_OPTIONS" ] || { [ -e "$RUNTIME_OPTIONS" ] && [ ! -f "$RUNTIME_OPTIONS" ]; }; then
  echo "[ERROR] Arquivo de opções privado inválido" >&2
  exit 1
fi
if [ -L "$TEMP_OPTIONS" ] || { [ -e "$TEMP_OPTIONS" ] && [ ! -f "$TEMP_OPTIONS" ]; }; then
  echo "[ERROR] Arquivo temporário de opções inválido" >&2
  exit 1
fi
rm -f "$TEMP_OPTIONS"
cp "$OPTIONS_FILE" "$TEMP_OPTIONS"
chown kanban:kanban "$TEMP_OPTIONS"
chmod 0600 "$TEMP_OPTIONS"
mv -f "$TEMP_OPTIONS" "$RUNTIME_OPTIONS"

unset OPTIONS_FILE TEMP_OPTIONS
exec su -s /bin/sh -c "umask 077; exec env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_ENV=production CENTRAL_KANBAN_OPTIONS='$RUNTIME_OPTIONS' PORT=8099 node /app/server/index.mjs" kanban
