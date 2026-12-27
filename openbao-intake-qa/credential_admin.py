"""Private administrative endpoint; clients authenticate with pinned mTLS certificates."""

import hashlib
import json
import socket
import ssl
import time
from pathlib import Path
from threading import Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from central_identity import validate_central_certificate
from external_intake import private_read
from provision import HEX, NAME, check, path_for

EXTERNAL_PROFILE_REQUEST_BYTES = 16 * 1024


class CredentialAdmin:
    """Expose only configured contracts and allowlisted lifecycle receipts."""

    def __init__(self, lifecycle, contracts, access, confirm, reconcile=None, prove_absent=None, *, projects=None, grant_readers=None, prove_legacy=None, risk_gate=None, risk_gates=None):
        self.lifecycle = lifecycle
        self.contracts = dict(contracts)
        self.access = {fingerprint: frozenset(ids) for fingerprint, ids in access.items()}
        self.confirm = confirm
        self.reconcile = reconcile
        self.prove_absent = prove_absent
        self.prove_legacy = prove_legacy
        self.risk_gate = risk_gate
        self.risk_gates = dict(risk_gates) if risk_gates is not None else None
        if self.risk_gates is not None:
            check(self.risk_gates.keys() <= self.contracts.keys())
        self.projects = dict(projects) if projects is not None else None
        if self.projects is not None:
            check(self.projects.keys() == self.contracts.keys())
            check(all(isinstance(project, str) and NAME.fullmatch(project)
                      for project in self.projects.values()))
        self._lock = Lock()
        self.grant_readers = dict(grant_readers or {})
        check(self.grant_readers.keys() <= self.contracts.keys())
        for contract_id, contract in self.contracts.items():
            check(contract_id == contract.contract_id)
            contract.binding()
        for fingerprint, ids in self.access.items():
            check(HEX.fullmatch(fingerprint) and ids <= self.contracts.keys())

    def _risk_gate_for(self, contract_id):
        if self.risk_gates is not None:
            return self.risk_gates.get(contract_id)
        return self.risk_gate

    def read_grants(self, fingerprint, request):
        check(isinstance(request, dict) and set(request) <= {"contract"})
        allowed = self.access.get(fingerprint, frozenset())
        if "contract" in request:
            contract_id = request["contract"]
            check(isinstance(contract_id, str) and contract_id in allowed and contract_id in self.grant_readers)
            keys = {contract_id}
        else:
            keys = allowed & self.grant_readers.keys()
        check(keys)
        def enabled(key):
            contract = self.contracts[key]
            if self.projects is None or contract.request.consumer != "portal-direct":
                return True
            gate = self._risk_gate_for(key)
            if gate is not None and not gate.allowed():
                return False
            enrollment = self.lifecycle.journal.enrollment(contract.binding())
            return bool(enrollment and enrollment["state"] == "active")
        grants = [grant for key in sorted(keys) if enabled(key) for grant in self.grant_readers[key]()]
        return {"version": 1, "grants": grants}

    def execute(self, fingerprint, request):
        with self._lock:
            return self._execute(fingerprint, request)

    def _execute(self, fingerprint, request):
        check(isinstance(request, dict))
        allowed = self.access.get(fingerprint, ())
        operation = request.get("operation")
        if operation == "contracts":
            check(set(request) == {"operation"} and allowed)
            return {"contracts": [
                {"id": key, "service": self.contracts[key].request.service,
                 "consumer": self.contracts[key].request.consumer,
                 "audience": self.contracts[key].request.audience,
                 "ttl": self.contracts[key].request.ttl,
                 **self._enrollment_info(self.contracts[key])}
                for key in sorted(allowed)
            ]}
        contract_id = request.get("contract")
        check(isinstance(contract_id, str) and contract_id in allowed)
        contract = self.contracts[contract_id]
        consumer = contract.request.consumer
        common = {"operation", "contract"}
        gate = self._risk_gate_for(contract_id)
        if (consumer == "portal-direct" and gate is not None and
                operation in ("authorize_consumer", "issue", "renew", "rotate", "resume", "verify")):
            check(gate.allowed())
        if self.projects is not None:
            enrollment = self.lifecycle.journal.enrollment(contract.binding())
            if operation == "register_consumer":
                project = self.projects[contract_id]
                check(set(request) == common | {"project"} and request["project"] == project)
                state = self.lifecycle.journal.change_enrollment(contract.binding(), project, "pending", fingerprint)
                return {**state, "contract": contract_id, "consumer": consumer,
                        "service": contract.request.service}
            if operation in ("authorize_consumer", "suspend_consumer"):
                check(set(request) == common and enrollment is not None)
                state = "active" if operation == "authorize_consumer" else "suspended"
                if state == "active" and enrollment["state"] == "suspended" and consumer == "portal-direct":
                    # Do not restore old active grants merely by reauthorizing a consumer.
                    check(contract_id in self.grant_readers and not self.grant_readers[contract_id]())
                value = self.lifecycle.journal.change_enrollment(
                    contract.binding(), enrollment["project"], state, fingerprint)
                return {**value, "contract": contract_id, "consumer": consumer,
                        "service": contract.request.service}
            if operation in ("issue", "renew", "rotate", "resume"):
                check(enrollment is not None and enrollment["state"] == "active")

        if operation == "issue":
            check(set(request) == common | {"operation_id"})
            path_for("operation", request["operation_id"])
            meta = self.lifecycle.start(contract, consumer, operation_id=request["operation_id"])
            self._deliver_if_pending(contract, consumer, meta["lease_id"])
            return self._status(contract, meta["lease_id"])

        if operation == "lookup":
            check(set(request) == common | {"operation_id"})
            lease = self.lifecycle.journal.issuance(contract.binding(), request["operation_id"])
            return self._status(contract, lease)

        lease = request.get("lease_id")
        if operation == "reconcile_legacy":
            check(set(request) == common | {"lease_id"} and self.prove_legacy is not None)
            path_for("lease", lease)
            return self.lifecycle.reconcile_legacy(contract, consumer, lease, fingerprint, self.prove_legacy)
        self._status(contract, lease)
        if operation == "resolve_absent":
            check(set(request) == common | {"lease_id"} and self.prove_absent is not None)
            self.lifecycle.reconcile_absent(contract, consumer, lease, self.prove_absent)
            return self._status(contract, lease)

        if operation == "history":
            check(set(request) == common | {"lease_id"})
            return {"lease_id": lease, "events": self.lifecycle.journal.history(lease)}

        if operation == "verify":
            check(set(request) == common | {"lease_id"})
            with self.lifecycle.journal.operation():
                status = self._status(contract, lease)
                meta, _, receipt = self.lifecycle.journal.read(lease)
                check(status["phase"] == "grant_published")
                check(status["expires_at"] > int(time.time() * 1000))
                check(self.confirm(contract, meta, receipt) is True)
                return {**status, "consumer_confirmed": True}

        if operation in ("status", "resume", "revoke"):
            check(set(request) == common | {"lease_id"})
            if operation == "resume":
                if consumer == "portal-direct" and self._status(contract, lease)["phase"] == "grant_published":
                    self.lifecycle.restore_direct_consumer(contract, consumer, lease)
                elif self.reconcile and self._status(contract, lease)["phase"] == "delivery_pending":
                    self.lifecycle.reconcile_delivery(contract, consumer, lease, self.reconcile)
                else:
                    self._deliver_if_pending(contract, consumer, lease)
            if operation == "revoke":
                self.lifecycle.revoke(contract, consumer, lease)
        elif operation in ("renew", "rotate"):
            check(set(request) == common | {"lease_id", "operation_id"})
            path_for("operation", request["operation_id"])
            current = self._status(contract, lease)
            check(current["phase"] in ("grant_published", "revocation_pending",
                                      "destination_denied", "consumer_removed", "destroyed"))
            # Bind the idempotency namespace to the old lease and operation kind.
            key = hashlib.sha256((operation + lease + request["operation_id"]).encode("ascii")).hexdigest()[:32]
            if current["phase"] == "destroyed":
                replacement = self.lifecycle.journal.issuance(contract.binding(), key)
                check(replacement is not None)
                return self._status(contract, replacement)
            self.lifecycle.journal.reserve_replacement(lease, key)
            replacement = self.lifecycle.start(contract, consumer, operation_id=key)["lease_id"]
            self._deliver_if_pending(contract, consumer, replacement)
            self.lifecycle.finish_rotation(
                contract, consumer, lease, replacement,
                lambda meta, receipt: self.confirm(contract, meta, receipt),
            )
            return self._status(contract, replacement)
        else:
            raise ValueError("ADMIN_OPERATION")
        return self._status(contract, lease)

    def _enrollment_info(self, contract):
        if self.projects is None:
            return {}
        enrollment = self.lifecycle.journal.enrollment(contract.binding())
        return {"project": self.projects[contract.contract_id],
                "state": enrollment["state"] if enrollment else "unregistered"}

    def _deliver_if_pending(self, contract, consumer, lease):
        phase = self._status(contract, lease)["phase"]
        if phase in ("issuing", "issued", "consumer_created"):
            self.lifecycle.deliver(contract, consumer, lease)
        else:
            check(phase != "delivery_pending")

    def _status(self, contract, lease):
        path_for("lease", lease)
        meta, phase, receipt = self.lifecycle.journal.read(lease)
        check(meta.get("contract_hash") == contract.binding())
        return {"lease_id": lease, "phase": phase, "consumer": meta["consumer"],
                "expires_at": meta["expires_at"],
                "credential_id": receipt["credential_id"] if receipt else None}


def create_server(address, context, admin, *, external=None, profile_admin=None, extra_client_ca_file=None, context_factory=None):
    check(context.verify_mode == ssl.CERT_REQUIRED)
    check(not (external is not None and (admin is not None or profile_admin is not None)))
    check(any(value is not None for value in (admin, external, profile_admin)))
    check((extra_client_ca_file is None) == (context_factory is None))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if external is not None:
        allowed = ("/v1/external-credential",)
    else:
        paths = []
        if admin is not None:
            paths.extend(("/v1/credentials", "/v1/credential-grants"))
        if profile_admin is not None:
            paths.append("/v1/external-profiles")
        allowed = tuple(paths)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(20)
            super().setup()

        def log_message(self, *_):
            pass

        def do_POST(self):
            status, response = self._dispatch()
            payload = json.dumps(response, separators=(",", ":")).encode("ascii")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _dispatch(self):
            if self.path not in allowed or "Origin" in self.headers:
                return 403, {"error": "ADMIN_FORBIDDEN"}
            fingerprint = hashlib.sha256(self.connection.getpeercert(binary_form=True)).hexdigest()
            if self.path == "/v1/external-profiles":
                if profile_admin is None or not profile_admin.allows(fingerprint):
                    return 403, {"error": "ADMIN_FORBIDDEN"}
            elif external is None:
                if admin is None or fingerprint not in admin.access:
                    return 403, {"error": "ADMIN_FORBIDDEN"}
            try:
                sizes = self.headers.get_all("Content-Length", [])
                check(len(sizes) == 1 and "Transfer-Encoding" not in self.headers)
                size = int(sizes[0])
                request_limit = EXTERNAL_PROFILE_REQUEST_BYTES if self.path == "/v1/external-profiles" else 4096
                check(0 < size <= request_limit and self.headers.get_content_type() == "application/json")
                body = self.rfile.read(size)
                check(len(body) == size)
                request = json.loads(body)
                if self.path == "/v1/external-profiles":
                    return 200, profile_admin.execute(fingerprint, request)
                if external is not None:
                    try:
                        return 200, external.consume(fingerprint, request)
                    except Exception:
                        return 409, {"error": "EXTERNAL_CREDENTIAL_UNAVAILABLE"}
                if self.path == "/v1/credential-grants":
                    return 200, admin.read_grants(fingerprint, request)
                return 200, admin.execute(fingerprint, request)
            except (ValueError, KeyError, TypeError):
                return 409, {"error": "ADMIN_REJECTED_OR_RECONCILE"}
            except Exception:
                return 503, {"error": "ADMIN_UNAVAILABLE_RECONCILE"}

    extra_path = Path(extra_client_ca_file) if extra_client_ca_file is not None else None
    loaded_extra = None
    active_context = context

    def tls_context():
        nonlocal loaded_extra, active_context
        if extra_path is None:
            return context
        try:
            info = extra_path.lstat()
            stamp = (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
        except OSError:
            loaded_extra = None
            active_context = context
            return context
        if stamp == loaded_extra:
            return active_context
        loaded_extra = stamp
        try:
            certificate = private_read(extra_path, 8192).decode("ascii")
            validate_central_certificate(extra_path.parent, certificate)
            candidate = context_factory()
            candidate.minimum_version = context.minimum_version
            check(candidate.verify_mode == ssl.CERT_REQUIRED)
            candidate.load_verify_locations(cadata=certificate)
        except (OSError, ValueError, UnicodeError):
            active_context = context
            print("CENTRAL_CLIENT_TRUST=REJECTED", flush=True)
        else:
            active_context = candidate
        return active_context

    class Server(ThreadingHTTPServer):
        def get_request(self):
            stream, peer = super().get_request()
            stream.settimeout(5)
            try:
                return tls_context().wrap_socket(stream, server_side=True), peer
            except (ssl.SSLError, socket.timeout, OSError, ValueError):
                stream.close()
                raise

    return Server(address, Handler)
