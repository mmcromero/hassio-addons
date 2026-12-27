"""Opt-in composition of the OpenBao administrative process."""

import json
import secrets
import signal
import ssl
import os
import stat
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from backup_scheduler import open_private
from credential_admin import CredentialAdmin, create_server
from credential_journal import CredentialJournal
from credential_lifecycle import Lifecycle
from lease_identity import LeaseIdentity
from service_identity import ServiceIdentity
from direct_risk_gate import DirectRiskGate
from owner_pilot_gate import OwnerPilotGate
from owner_admin_preflight import OwnerAdminPreflight
from shared_owner_warning_policy import SharedOwnerWarningPolicy
import hashlib
from n8n_lifecycle import SecureN8n
from direct_delivery import DirectDelivery
from direct_maintenance import DirectMaintenance
from external_profiles import ExternalProfileAdmin, ExternalProfiles
from portal_grants import PortalGrants
from provision import check
from runtime import Client, NoRedirect


def read_private(path):
    with open_private(path) as source:
        return source.read().strip()


class ConsumerProof:
    """Delegate observations to an authenticated, explicitly configured fixture executor."""

    def __init__(self, origin, ca, cert, key):
        parsed = urllib.parse.urlsplit(origin)
        check(parsed.scheme == "https" and parsed.hostname and parsed.path in ("", "/")
              and not (parsed.username or parsed.password or parsed.query or parsed.fragment))
        self.url = origin.rstrip("/") + "/v1/credential-proof"
        tls = ssl.create_default_context(cafile=str(ca))
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(cert, key)
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                              urllib.request.HTTPSHandler(context=tls))

    def observe(self, mode, meta, credential_id):
        nonce = secrets.token_hex(16)
        body = {"mode": mode, "nonce": nonce, "lease_id": meta["lease_id"],
                "credential_id": credential_id, "token_hash": meta["token_hash"]}
        request = urllib.request.Request(self.url, data=json.dumps(body).encode("ascii"),
                                         headers={"Content-Type": "application/json"})
        with self.http.open(request, timeout=10) as response:
            raw = response.read(4097)
            check(response.status == 200 and len(raw) <= 4096)
        return json.loads(raw) == {"nonce": nonce, "lease_id": meta["lease_id"],
                                   "credential_id": credential_id, "observation": mode}


def run(directory, bao_port=8200):
    status = directory.lstat()
    check(stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid() and status.st_mode & 0o077 == 0)
    settings = json.loads(read_private(directory / "admin.json"))
    base = {"bind", "port", "portal_fingerprint", "jwt_issuer", "jwt_audience", "proof_origin"}
    custom_targets = "grant_targets" in settings
    common = base if custom_targets else base | {"project", "ttl"}
    direct = settings.get("delivery_mode") == "direct"
    expected = common | ({"delivery_mode", "direct_origin"} if direct else {"n8n_origin"})
    maintain = direct and "maintenance_operation_id" in settings
    fixture_writes = settings.get("direct_fixture_writes", False)
    check(type(fixture_writes) is bool and (direct or "direct_fixture_writes" not in settings))
    if custom_targets:
        check(isinstance(settings["grant_targets"], list) and not fixture_writes)
    optional = {"maintenance_operation_id"} if maintain else set()
    if custom_targets:
        optional.add("grant_targets")
    if direct and "direct_fixture_writes" in settings:
        optional.add("direct_fixture_writes")
    service_jwt = settings.get("service_identity_mode") == "jwt"
    if "service_identity_mode" in settings:
        check(direct and service_jwt)
        optional.add("service_identity_mode")
    owner_pilot = settings.get("owner_pilot",False)
    check(type(owner_pilot) is bool and (not owner_pilot or direct and service_jwt and not maintain))
    if "owner_pilot" in settings:optional.add("owner_pilot")
    check(set(settings) == expected | optional)
    check(settings["bind"] in ("0.0.0.0", "127.0.0.1"))
    check(type(settings["port"]) is int and 1024 <= settings["port"] <= 65535)
    private_keys = ("server-key.pem", "proof-key.pem", "lease-signing.pem") + (("direct-key.pem",) if direct else ())
    # Validate keys without loading their contents into the configuration or logs.
    for filename in private_keys:
        with open_private(directory / filename):
            pass

    client = Client(bao_port, directory.parent / "tls")
    if service_jwt:
        issuer = ServiceIdentity(client, "issuer", directory / "issuer-signing.pem")
        revoker = ServiceIdentity(client, "revoker", directory / "revoker-signing.pem")
    else:
        issuer = read_private(directory / "issuer-token")
        revoker = read_private(directory / "revoker-token")
    identities = LeaseIdentity(client, directory / "lease-signing.pem",
                               settings["jwt_issuer"], settings["jwt_audience"], service="portal-kanban-mcp")
    proof = ConsumerProof(settings["proof_origin"], directory / "proof-ca.pem",
                          directory / "proof-client.pem", directory / "proof-key.pem")
    project_id = None if custom_targets else settings["project"]
    target_configs = settings["grant_targets"] if custom_targets else None
    if direct:
        check(urllib.parse.urlsplit(settings["direct_origin"]).hostname != urllib.parse.urlsplit(settings["proof_origin"]).hostname)
        delivery = DirectDelivery(settings["direct_origin"], directory / "direct-ca.pem",
                                  directory / "direct-client.pem", directory / "direct-key.pem")
        def observe(mode, meta, cid):
            if mode == "used":
                return delivery.probe(meta, mode) and proof.observe(mode, meta, cid)
            check(mode == "denied")
            try:
                if delivery.probe(meta, mode) and proof.observe(mode, meta, cid):
                    return True
            except Exception:
                pass
            return proof.observe("grant_absent", meta, cid)
        grants = PortalGrants(directory / "grants", project_id,
                              lambda meta: observe("denied", meta, meta["lease_id"][:16]),
                              consumer="portal-direct",
                              fixture_writes=fixture_writes if not custom_targets else False,
                              targets=target_configs)
        reconcile = lambda _, meta: delivery.reconcile(meta)
        legacy = None
    else:
        delivery = SecureN8n(settings["n8n_origin"], read_private(directory / "n8n-key"),
                             ca=directory / "n8n-ca.pem")
        observe = proof.observe
        grants = PortalGrants(directory / "grants", project_id,
                              lambda meta: observe("denied", meta, delivery.identity(meta)["id"]),
                              targets=target_configs)
        reconcile = lambda _, meta: delivery.reconcile(meta, lambda value, cid: proof.observe("delivered", value, cid))
        legacy = lambda _, meta: delivery.prove_ownership(meta, lambda value, cid: proof.observe("delivered", value, cid))

    if custom_targets:
        contracts = {target_id: grants.contract(delivery, target_id=target_id) for target_id in grants.targets}
        projects = {target_id: target["project_id"] for target_id, target in grants.targets.items()}
    else:
        contract = grants.contract(delivery, settings["ttl"])
        contracts = {contract.contract_id: contract}
        projects = {contract.contract_id: settings["project"]}
    grant_readers = {target_id: (lambda target_id=target_id: grants.read_active(target_id)) for target_id in contracts}
    maintenance_contract = None
    if maintain:
        check(len(contracts) == 1)
        maintenance_contract = next(iter(contracts.values()))

    lifecycle = Lifecycle(client, issuer, revoker, identities.reader, identities.revoke,
                          CredentialJournal(directory), retire_reader=identities.retire)
    access = {settings["portal_fingerprint"]: set(contracts)}
    owner_fp = None
    pilot_contract = None
    pilot_project = None
    risk = DirectRiskGate(directory.parent, directory) if service_jwt else None
    risk_gates = None
    if owner_pilot:
        pilot_ids = [target_id for target_id, project in projects.items() if project == "poc-kanban-mcp-001"]
        check(len(pilot_ids) == 1)
        pilot_id = pilot_ids[0]
        pilot_contract = contracts[pilot_id]
        pilot_project = projects[pilot_id]
        pilot_target = grants.targets[pilot_id]
        required_write_ops = {"ensure_board", "add_issue", "edit_draft", "move", "reorder", "configure_columns"}
        check(required_write_ops <= set(pilot_target["operations"]))
        check(read_private(directory / "owner-pilot-marker") == "fixture-21")
        risk_gates = {
            target_id: DirectRiskGate(directory.parent, directory)
            for target_id in contracts
        }
        risk_gates[pilot_id] = OwnerPilotGate(directory.parent, directory)
        risk = None
        owner_fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert((directory / "server.pem").read_text())).hexdigest()
        check(owner_fp not in access)
        access[owner_fp] = {pilot_id}
    admin = CredentialAdmin(
        lifecycle, contracts, access,
        lambda _, meta, receipt: observe("used", meta, receipt["credential_id"]),
        reconcile=reconcile, projects=projects, grant_readers=grant_readers,
        prove_legacy=legacy, risk_gate=risk, risk_gates=risk_gates,
    )
    # The owner-only inventory shares the already-established Portal mTLS listener.
    # It is not a second listener and does not alter the consumer/pilot risk gates.
    profile_admin = None
    profiles_directory = directory.parent / "external-admin"
    try:
        profiles_status = profiles_directory.lstat()
        check(stat.S_ISDIR(profiles_status.st_mode) and profiles_status.st_uid == os.getuid()
              and profiles_status.st_mode & 0o077 == 0)
        profiles = ExternalProfiles(
            client, profiles_directory,
            gate=DirectRiskGate(directory.parent, profiles_directory).allowed,
        )
        # The Central uses only the explicit console operations, with the same
        # owner-panel gates. The Portal transport and its legacy policy do not change.
        strict_risk = DirectRiskGate(directory.parent, profiles_directory)
        strict_preflight = OwnerPilotGate(directory.parent, directory)

        def console_gate():
            strict_preflight.preflight()
            check(strict_risk.allowed())

        personal = os.environ.get("OPENBAO_KANBAN_PERSONAL_READ") == "true"
        shared_memory = (OwnerAdminPreflight(directory.parent).shared_current_memory
                         if os.environ.get("OPENBAO_SHARED_CURRENT_MEMORY") == "true" else None)
        owner_warning_policy = None
        try:
            entries = json.loads(os.environ.get('OPENBAO_SHARED_OWNER_WARNING_GRANTS', '[]'))
            if shared_memory is not None:
                owner_warning_policy = SharedOwnerWarningPolicy(directory.parent, entries)
            elif entries:
                print('SHARED_OWNER_WARNING_POLICY=REQUIRES_SHARED_MODE', flush=True)
        except Exception:
            print('SHARED_OWNER_WARNING_POLICY=INVALID_STRICT_DEFAULT', flush=True)
        console_profiles = ExternalProfiles(
            client, profiles_directory, gate=console_gate,
            kanban_preflight=OwnerAdminPreflight(directory.parent) if personal else None,
            shared_memory_gate=shared_memory,
            shared_owner_warning_policy=owner_warning_policy,
        )
        profile_admin = ExternalProfileAdmin(
            profiles, settings["portal_fingerprint"], additional_certificate=directory / "central-client.pem",
            console_profiles=console_profiles,
        )
        print("EXTERNAL_NAMESPACE=" + ("READY" if profiles.ready() else "WAITING_OWNER"), flush=True)
    except FileNotFoundError:
        pass
    except Exception:
        print("EXTERNAL_PORTAL_ADMIN=UNAVAILABLE", flush=True)
    def portal_tls_context():
        tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile=directory / "portal-ca.pem")
        tls.load_cert_chain(directory / "server.pem", directory / "server-key.pem")
        tls.verify_mode = ssl.CERT_REQUIRED
        return tls

    with create_server((settings["bind"], settings["port"]), portal_tls_context(), admin,
                       profile_admin=profile_admin, extra_client_ca_file=directory / "central-client.pem",
                       context_factory=portal_tls_context) as server:
        worker = threading.Thread(target=server.serve_forever)
        stopped = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stopped.set())
        maintenance = None
        maintenance_thread = None
        if maintain:
            maintenance = DirectMaintenance(admin, settings["portal_fingerprint"], maintenance_contract,
                                            directory, settings["maintenance_operation_id"],
                                            lead_seconds=min(240, maintenance_contract.request.ttl - 30))
            def maintain_loop():
                while not stopped.is_set():
                    try:
                        state = maintenance.tick()
                        print("DIRECT_MAINTENANCE="+state, flush=True)
                    except Exception:
                        print("DIRECT_MAINTENANCE=RECONCILE", flush=True)
                    if stopped.wait(30):
                        return
            maintenance_thread = threading.Thread(target=maintain_loop, daemon=True)
        if owner_pilot:
            def pilot_loop():
                last=None
                while not stopped.is_set():
                    state="WAITING_OWNER"
                    try:
                        op=risk.seed_id()
                        if op and risk.allowed():
                            cid=pilot_contract.contract_id;binding=pilot_contract.binding()
                            def ac(operation,**args):return admin.execute(owner_fp,{"contract":cid,"operation":operation,**args})
                            e=lifecycle.journal.enrollment(binding)
                            if e is None:ac("register_consumer",project=pilot_project);e=lifecycle.journal.enrollment(binding)
                            if e["state"]=="pending":ac("authorize_consumer");e=lifecycle.journal.enrollment(binding)
                            if e["state"]=="active":
                                lid=lifecycle.journal.issuance(binding,op)
                                if lid is None:ac("issue",operation_id=op)
                                else:
                                    phase=ac("status",lease_id=lid)["phase"]
                                    if phase in ("issuing","issued","consumer_created"):ac("issue",operation_id=op)
                                    elif phase=="delivery_pending":ac("resume",lease_id=lid)
                                m=DirectMaintenance(admin,owner_fp,pilot_contract,directory,op,lead_seconds=min(240,pilot_contract.request.ttl-30))
                                state=m.tick()
                            else:state="SUSPENDED"
                        elif op:state="RISK_BLOCKED"
                    except Exception:state="RECONCILE"
                    if state!=last:print("OWNER_PILOT_STATE="+state,flush=True);last=state
                    if stopped.wait(30):return
            maintenance_thread=threading.Thread(target=pilot_loop,daemon=True)
        worker.start()
        if maintenance_thread:
            maintenance_thread.start()
        try:
            print("OPENBAO_CREDENTIAL_ADMIN=READY", flush=True)
            if profile_admin is not None:
                print("EXTERNAL_PORTAL_ADMIN=LISTENING", flush=True)
            while worker.is_alive() and not stopped.wait(1):
                pass
        finally:
            stopped.set()
            server.shutdown()
            worker.join()
            if maintenance_thread:
                maintenance_thread.join(timeout=10)


if __name__ == "__main__":
    import sys
    try:
        run(Path(sys.argv[1]))
    except Exception:
        print("OPENBAO_CREDENTIAL_ADMIN=FAIL", flush=True)
        raise SystemExit(1) from None
