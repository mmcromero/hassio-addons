#!/bin/sh
set -eu
umask 077
ulimit -c 0
dir=/data/openbao
if [ -L "$dir" ]; then echo 'OPENBAO_START=FAIL unsafe_data_path'; exit 1; fi
mkdir -p "$dir"
chown openbao:openbao "$dir"
chmod 0700 "$dir"
exec su-exec openbao:openbao python3 /opt/openbao-ha/runtime.py
