#!/bin/sh
set -eu
umask 077
ulimit -c 0
dir=/data/openbao
test ! -L "$dir"
mkdir -p "$dir"
chown openbao:openbao "$dir"
chmod 0700 "$dir"
exec su-exec openbao:openbao python3 /opt/openbao-ha/backup_ops.py
