#!/bin/sh
set -eu
umask 077
root=/data/live-qa
[ ! -L "$root" ] || exit 1
if [ ! -e "$root" ]; then mkdir -m 0700 "$root";chown openbao:openbao "$root";fi
[ "$(stat -c '%u:%a' "$root")" = "$(id -u openbao):700" ] || exit 1
stage=$(mktemp /data/.live-qa-options-XXXXXX)
trap 'rm -f "$stage"' EXIT
python3 -c 'import json,pathlib,sys; o=json.loads(pathlib.Path("/data/options.json").read_text()); pathlib.Path(sys.argv[1]).write_text(json.dumps({"stage":o["stage"],"peers":o.get("peers","")}))' "$stage"
chown openbao:openbao "$stage";chmod 600 "$stage";mv -f "$stage" "$root/options.json"
trap - EXIT
exec su-exec openbao:openbao env -i PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin python3 /opt/qa/live.py
