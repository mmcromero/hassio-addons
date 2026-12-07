"""Optional technical mTLS delivery. The pilot listener has its own trust material."""

import json
import os
import ssl
import sys
from pathlib import Path

from credential_admin import create_server
from external_intake import private_read
from external_profiles import ExternalProfileAdmin, ExternalProfiles
from direct_risk_gate import DirectRiskGate
from owner_recovery import private_dir
from owner_admin_preflight import OwnerAdminPreflight
from provision import check
from runtime import Client


def external_server(root, profiles):
    return make_server(root / "external-delivery", "delivery.json", profiles, administrative=False)


def portal_admin_server(root, profiles):
    return make_server(root / "external-portal-admin", "admin.json", profiles, administrative=True)


def make_server(directory, filename, profiles, *, administrative):
    private_dir(directory)
    settings = json.loads(private_read(directory / filename, 4096))
    keys = {"bind", "port", "fingerprint"} if administrative else {"bind", "port"}
    check(isinstance(settings, dict) and set(settings) == keys
          and settings["bind"] in ("127.0.0.1", "0.0.0.0")
          and type(settings["port"]) is int and 1024 <= settings["port"] <= 65535)
    for name in ("clients.pem", "server.pem", "server-key.pem"):
        private_read(directory / name)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=str(directory / "clients.pem"))
    if administrative:
        context.verify_flags |= ssl.VERIFY_X509_STRICT
    context.load_cert_chain(directory / "server.pem", directory / "server-key.pem")
    context.verify_mode = ssl.CERT_REQUIRED
    address = (settings["bind"], settings["port"])
    if administrative:
        return create_server(address, context, None,
                             profile_admin=ExternalProfileAdmin(profiles, settings["fingerprint"]))
    return create_server(address, context, None, external=profiles)


def run(root, administrative=False):
    directory = root / "external-admin"
    risk = DirectRiskGate(root, directory)
    def healthy():
        check(risk.allowed())
    personal = not administrative and os.environ.get("OPENBAO_KANBAN_PERSONAL_READ") == "true"
    preflight = OwnerAdminPreflight(root)
    shared_mode = not administrative and os.environ.get("OPENBAO_SHARED_CURRENT_MEMORY") == "true"
    profiles = ExternalProfiles(Client(8200, root / "tls"), directory, gate=healthy,
                                kanban_preflight=preflight if personal else None,
                                shared_memory_gate=preflight.shared_current_memory if shared_mode else None,
                                shared_consumer_memory_gate=preflight if shared_mode else None)
    serve = portal_admin_server if administrative else external_server
    with serve(root, profiles) as server:
        print("EXTERNAL_PORTAL_ADMIN=READY" if administrative else "EXTERNAL_DELIVERY=READY", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    administrative = sys.argv[1:] == ["portal-admin"]
    try:
        check(not sys.argv[1:] or administrative)
        run(Path("/data/openbao"), administrative)
    except Exception:
        print("EXTERNAL_PORTAL_ADMIN=UNAVAILABLE" if administrative else "EXTERNAL_DELIVERY=UNAVAILABLE", flush=True)
        raise SystemExit(1) from None
