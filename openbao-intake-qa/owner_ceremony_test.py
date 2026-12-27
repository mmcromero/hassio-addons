"""Critical owner ceremony tests against the OpenBao executable in the build."""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import init_custody
from owner_pilot_gate import OwnerPilotGate
from owner_recovery import OwnerRecovery, RecoveryError, save
from runtime import Client, configure, stop, tls

os.umask(0o077)


def expect_error(code, action):
    try:
        action()
    except RecoveryError as exc:
        assert str(exc) == code
    else:
        raise AssertionError("operation should fail closed")


def launch(cfg, client, output):
    with output.open("ab") as log:
        process = subprocess.Popen(["bao", "server", "-config", str(cfg)], stdout=log, stderr=log)
    try:
        for _ in range(90):
            assert process.poll() is None
            try:
                client.request("sys/init")
                return process
            except OSError:
                time.sleep(0.5)
        raise AssertionError("OpenBao startup timeout")
    except BaseException:
        stop(process)
        raise


def fixture(base, port):
    base.mkdir()
    owner = base / "owner"
    admin = base / "admin"
    owner.mkdir()
    admin.mkdir()
    for role in ("lease", "issuer", "revoker", "snapshot"):
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                        "-out", str(admin / (role + "-signing.pem"))],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    tls(base / "tls")
    cfg = configure(base / "storage", base / "tls", port)
    c = Client(port, base / "tls")
    return cfg, c, OwnerRecovery(c, owner, admin)


def ceremony(base):
    cfg, client, r = fixture(base, 18541)
    log = base / "server.log"
    proc = launch(cfg, client, log)
    gate = OwnerPilotGate(base, r.admin)
    state_file = base / "memory-status.json"
    try:
        assert r.state()["phase"] == "NOT_PREPARED"
        interrupted = r.generate()
        assert r.state()["phase"] == "DOWNLOAD_PENDING"
        owner_file = r.generate(replace=True)
        expect_error("RECOVERY_IDENTITY_MISMATCH", lambda: r.confirm(interrupted))
        expect_error("RECOVERY_FILE_INVALID", lambda: r.confirm(b"invalid file"))
        assert client.request("sys/init")["initialized"] is False
        r.confirm(owner_file)
        assert r.state()["phase"] == "RECOVERY_PREPARED"
        memory = {"state": "NO_SWAP_OBSERVED", "observed_at": int(time.time()) - 600,
                  "metrics": {"swap_bytes": 0, "bao_swap_bytes": 0},
                  "incident_recorded": False, "swap_ever_observed": False}
        state_file.write_text(json.dumps(memory))
        expect_error("MEMORY_PREFLIGHT_BLOCKED", lambda: r.activate(owner_file, preflight=gate.preflight))
        assert not r.custody.exists()
        memory["observed_at"] = int(time.time())
        state_file.write_text(json.dumps(memory))
        write = init_custody.write_private

        def dispatch_not_started(directory, name, value):
            if name == "initialization-dispatched.json":
                raise OSError("simulated pre-dispatch interruption")
            return write(directory, name, value)

        with patch.object(init_custody, "write_private", dispatch_not_started):
            expect_error("INIT_INTERRUPTED", lambda: r.activate(owner_file, preflight=gate.preflight))
        assert r.state()["phase"] == "INIT_PREPARED"

        with patch.object(init_custody.os, "rename", side_effect=OSError("simulated promotion failure")):
            expect_error("INIT_INTERRUPTED", lambda: r.activate(owner_file, preflight=gate.preflight))
        assert r.state()["phase"] == "INITIALIZED_SEALED" and r.pending.exists()
        assert 'failed to unlock initialization lock' in log.read_text()
        assert 'cannot find peer' in log.read_text()
        print("RAFT_SINGLE_PEER_UNLOCK_WARNING_WITH_INIT_COMMITTED=PASS")

        with patch.object(r, "custody_material", side_effect=AssertionError("unseal-only must not open root token")):
            assert r.unseal_only(owner_file) == "UNSEALED_ONLY"
        assert r.state()["phase"] == "INITIALIZED_UNSEALED"
        assert r.bundle.exists() and not r.pending.exists()
        assert not r.bootstrap.exists() and not r.configured.exists() and not r.done.exists()
        print("OWNER_UNSEAL_ONLY_WITHOUT_PILOT_BOOTSTRAP=PASS")

        put = client.put
        failed = False

        def put_fault(path, token, data, **kwargs):
            nonlocal failed
            result = put(path, token, data, **kwargs)
            if path == "sys/auth/credential-service-issuer" and not failed:
                failed = True
                raise OSError("simulated bootstrap response loss")
            return result

        with patch.object(client, "put", put_fault):
            try:
                r.activate(owner_file)
            except OSError:
                pass
            else:
                raise AssertionError("bootstrap fault must interrupt")
        assert failed and r.bundle.exists() and r.state()["phase"] == "BOOTSTRAP_PARTIAL"

        def revoke_fault(path, token, data, **kwargs):
            result = put(path, token, data, **kwargs)
            if path == "auth/token/revoke-self":
                raise OSError("simulated revoke response loss")
            return result

        def receipt_fault(path, data):
            if path == r.done:
                raise OSError("simulated final receipt failure")
            return save(path, data)

        with patch.object(client, "put", revoke_fault), patch("owner_recovery.save", receipt_fault):
            try:
                r.activate(owner_file)
            except OSError:
                pass
            else:
                raise AssertionError("receipt fault must interrupt")
        assert r.configured.exists() and not r.done.exists()
        assert r.activate(owner_file) == "INITIALIZED"
        assert r.state()["phase"] == "BOOTSTRAP_COMPLETE" and not gate.allowed()
        memory["observed_at"] = int(time.time())
        state_file.write_text(json.dumps(memory))
        gate.approve_from_owner_panel()
        assert gate.allowed()
        assert r.activate(owner_file) == "UNSEALED"
        stop(proc)
        proc = launch(cfg, client, log)
        assert r.state()["phase"] == "INITIALIZED_SEALED"
        assert r.activate(owner_file) == "UNSEALED"
        for p in r.dir.rglob("*"):
            if p.is_file():
                assert owner_file not in p.read_bytes()
        assert owner_file not in log.read_bytes()
    finally:
        stop(proc)


def missing_init_response(base):
    cfg, client, r = fixture(base, 18542)
    proc = launch(cfg, client, base / "server.log")
    try:
        key = r.generate()
        r.confirm(key)
        put = client.put
        posts = 0

        def drop_result(path, token, data, **kwargs):
            nonlocal posts
            result = put(path, token, data, **kwargs)
            if path == "sys/init":
                posts += 1
                raise OSError("simulated loss after server commits")
            return result

        with patch.object(client, "put", drop_result):
            expect_error("INIT_INTERRUPTED", lambda: r.activate(key))
            assert r.state()["phase"] == "RECOVERY_REQUIRED"
            expect_error("RECOVERY_REQUIRED", lambda: r.activate(key))
        assert posts == 1
    finally:
        stop(proc)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="openbao-ceremony-") as tmp:
        root = Path(tmp)
        ceremony(root / "recovery")
        missing_init_response(root / "lost-response")
    print("OWNER_CEREMONY_REAL_OPENBAO=PASS")
