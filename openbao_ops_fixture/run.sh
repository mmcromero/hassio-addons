#!/bin/sh
set -eu
umask 077
ulimit -c 0
dir=/data/openbao
test ! -L "$dir"
mkdir -p "$dir"
chown openbao:openbao "$dir"
chmod 0700 "$dir"
# The sole option is a public certificate, never credential material.
python3 -c 'import json; from pathlib import Path; x=json.loads(Path("/data/options.json").read_text()); Path("/data/openbao/public-options.json").write_text(json.dumps({"trusted_cert":x.get("trusted_cert","")}))'
chown openbao:openbao "$dir/public-options.json"
chmod 0600 "$dir/public-options.json"
exec su-exec openbao:openbao python3 /opt/openbao-ha/ops.py
