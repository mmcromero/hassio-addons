#!/bin/bash
set -euo pipefail
root=/config/bridge
# First start never initializes, fetches, rebuilds or replaces the remote.
# The operator provisions the complete already-synchronized mirror, then sets ready.
if [[ ! -f "$root/ready" || ! -f "$root/settings.json" || ! -d "$root/db" || ! -d "$root/vault/40-Agentes" || ! -f /config/identities.json || ! -f /config/allowed_hosts ]]; then
    echo "MEMORIA=AWAITING_PROVISION"
    while [[ ! -f "$root/ready" ]]; do sleep 5; done
fi
for f in "$root/settings.json" /config/identities.json /config/allowed_hosts; do test -f "$f"; done
test -d "$root/db" && test -d "$root/vault/40-Agentes" && test -d "$root/tmp"
# Existing CouchDB TLS name is resolved to its verified host-local listener.
# Exact mapping is written by the operator; never disable TLS validation.
if [[ -s /config/sync_host ]]; then
    read -r sync_host < /config/sync_host
    [[ "$sync_host" == *.* && "$sync_host" != *[!a-zA-Z0-9.-]* ]]
    printf '127.0.0.1 %s\n' "$sync_host" >> /etc/hosts
fi
umask 027
node /app/dist/index.cjs "$root/db" --vault "$root/vault" --settings "$root/settings.json" daemon &
sync_pid=$!
pub_pid= mcp_pid= project_pid= delegated_pid= delegated_project_pid= pubdir=
cleanup() {
    for pid in "$sync_pid" "${mcp_pid:-}" "${project_pid:-}" "${delegated_pid:-}" "${delegated_project_pid:-}" "${pub_pid:-}"; do
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
    done
    for pid in "$sync_pid" "${mcp_pid:-}" "${project_pid:-}" "${delegated_pid:-}" "${delegated_project_pid:-}" "${pub_pid:-}"; do
        if [[ -n "$pid" ]]; then wait "$pid" 2>/dev/null || true; fi
    done
    if [[ -n "$pubdir" ]]; then rm -f "$pubdir/socket"; rmdir "$pubdir"; fi
}
trap cleanup EXIT
trap 'exit 0' TERM INT
export MEMORIA_VAULT="$root/vault" MEMORIA_TEMP_DIR="$root/tmp"
export MEMORIA_IDENTITIES_FILE=/config/identities.json
export MEMORIA_ALLOWED_HOSTS="$(cat /config/allowed_hosts)"
export MEMORIA_HOST=127.0.0.1 MEMORIA_PORT=8789
# Legacy worker starts exactly as before and is independent of the optional
# private publisher's health. Failure never routes writes to the public API.
MEMORIA_DELEGATED_MTLS=0 MEMORIA_PROJECT_PRIVATE=0 setpriv --reuid=10001 --regid=10001 --clear-groups --no-new-privs /opt/memoria/bin/python /opt/memoria/server.py &
mcp_pid=$!
# Optional dedicated transport; failure never disables an existing listener.
if [[ -e /config/delegated-mtls/config.json ]]; then
    MEMORIA_DELEGATED_MTLS=1 MEMORIA_PROJECT_PRIVATE=0 setpriv --reuid=10001 --regid=10001 --clear-groups --no-new-privs /opt/memoria/bin/python /opt/memoria/server.py &
    delegated_pid=$!
fi
if pubdir=$(mktemp -d /run/memoria-publisher.XXXXXX) && chown root:10001 "$pubdir" && chmod 0750 "$pubdir"; then
    export MEMORIA_PUBLISHER_SOCKET="$pubdir/socket"
    /opt/memoria/bin/python -I -B -c 'import sys; sys.path.insert(0,"/opt/memoria"); from wiki_ipc import main; main()' "$MEMORIA_PUBLISHER_SOCKET" &
    pub_pid=$!
    # Bounded readiness; no privilege fallback.
    for i in {1..50}; do
        [[ -S "$MEMORIA_PUBLISHER_SOCKET" && "$(stat -c %a "$MEMORIA_PUBLISHER_SOCKET")" == 660 ]] && break
        kill -0 "$pub_pid" 2>/dev/null || break
        sleep .1
    done
    if [[ -S "$MEMORIA_PUBLISHER_SOCKET" && "$(stat -c %a "$MEMORIA_PUBLISHER_SOCKET")" == 660 ]]; then
        MEMORIA_DELEGATED_MTLS=0 MEMORIA_PROJECT_PRIVATE=1 setpriv --reuid=10001 --regid=10001 --clear-groups --no-new-privs /opt/memoria/bin/python /opt/memoria/server.py &
        project_pid=$!
        # Require private listener to reject unauthenticated calls; no tokens.
        private_ready=0
        for i in {1..30}; do
            kill -0 "$project_pid" 2>/dev/null || break
            if /opt/memoria/bin/python -I -B -c 'import http.client; c=http.client.HTTPConnection("127.0.0.1",18789,timeout=.2); c.request("GET","/mcp"); assert c.getresponse().status==401' >/dev/null 2>&1; then
                private_ready=1;break
            fi
            sleep .1
        done
        if [[ "$private_ready" == 1 ]] && kill -0 "$project_pid" 2>/dev/null; then
            echo "MEMORIA=PROJECT_PRIVATE_READY_18789"
            if [[ -n "$delegated_pid" ]]; then
                MEMORIA_DELEGATED_MTLS=1 MEMORIA_PROJECT_PRIVATE=1 setpriv --reuid=10001 --regid=10001 --clear-groups --no-new-privs /opt/memoria/bin/python /opt/memoria/server.py &
                delegated_project_pid=$!
            fi
        else
            kill "$project_pid" 2>/dev/null || true
            echo "MEMORIA=PROJECT_PRIVATE_UNAVAILABLE"
        fi
    else
        echo "MEMORIA=PROJECT_PRIVATE_UNAVAILABLE"
    fi
else
    echo "MEMORIA=PROJECT_PRIVATE_UNAVAILABLE"
fi
echo "MEMORIA=SERVICES_STARTED"
# Existing service failures preserve previous supervision behavior.
# Private publisher failure returns unavailable to its callers only.
wait -n "$sync_pid" "$mcp_pid"
echo "MEMORIA=SERVICE_EXIT"
exit 1
