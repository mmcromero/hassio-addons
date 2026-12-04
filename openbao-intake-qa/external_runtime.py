"""Optional technical mTLS delivery. The pilot listener has its own trust material."""

import json
import ssl
from pathlib import Path

from credential_admin import create_server
from external_intake import private_read
from external_profiles import ExternalProfiles
from direct_risk_gate import DirectRiskGate
from owner_recovery import private_dir
from provision import check
from runtime import Client


def external_server(root, profiles):
    directory = root / "external-delivery"
    private_dir(directory)
    settings = json.loads(private_read(directory / "delivery.json", 4096))
    check(isinstance(settings, dict) and set(settings) == {"bind", "port"}
          and settings["bind"] in ("127.0.0.1", "0.0.0.0")
          and type(settings["port"]) is int and 1024 <= settings["port"] <= 65535)
    for name in ("clients.pem", "server.pem", "server-key.pem"):
        private_read(directory / name)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=str(directory / "clients.pem"))
    context.load_cert_chain(directory / "server.pem", directory / "server-key.pem")
    context.verify_mode = ssl.CERT_REQUIRED
    return create_server((settings["bind"], settings["port"]), context, None, external=profiles)


def run(root):
    directory = root / "external-admin"
    risk = DirectRiskGate(root, directory)
    def healthy():
        check(risk.allowed())
    profiles = ExternalProfiles(Client(8200, root / "tls"), directory, gate=healthy)
    with external_server(root, profiles) as server:
        print("EXTERNAL_DELIVERY=READY", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    try:
        run(Path("/data/openbao"))
    except Exception:
        print("EXTERNAL_DELIVERY=UNAVAILABLE", flush=True)
        raise SystemExit(1) from None
