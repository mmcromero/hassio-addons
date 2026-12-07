"""Local compatibility check through the real OpenBao and recovery ceremony."""
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import socket
import time
import tempfile
import unittest
from unittest.mock import patch

from init_custody import initialize
from owner_ceremony_test import fixture, launch
from owner_recovery import keyring, RecoveryError
from runtime import configure, stop, wait_unsealed
from static_seal import configuration, KEY_DIR, KEY_FILE

os.umask(0o077)


class NativeAutoUnseal(unittest.TestCase):
    def test_local_key_is_persistent_never_recreated_after_loss(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertEqual(configuration(root, enabled=False), "")
            raft = root / "service" / "raft"
            raft.mkdir(parents=True, mode=0o700)
            (raft / "fixture.db").write_bytes(b"fixture")
            block = configuration(root, enabled=True)
            self.assertEqual((root / KEY_DIR / "pre-migration-raft" / "fixture.db").read_bytes(), b"fixture")
            key = root / KEY_DIR / KEY_FILE
            self.assertEqual(key.stat().st_size, 32)
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            self.assertEqual(configuration(root, enabled=False), block)
            key.unlink()
            with self.assertRaises((ValueError, OSError)):
                configuration(root, enabled=True)
            self.assertFalse(key.exists())

    def test_owner_file_migrates_existing_raft_and_next_start_needs_no_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "vault"
            for _ in range(20):
                with socket.socket() as sock, socket.socket() as cluster:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                    try:
                        cluster.bind(("127.0.0.1", port + 1))
                    except OSError:
                        continue
                    break
            else:
                self.fail("no free adjacent loopback ports")
            _, c, recovery = fixture(root, port)
            service = root / "service"
            cfg = configure(service, root / "tls", port)
            log = root / "bao.log"
            proc = launch(cfg, c, log)
            try:
                stack = ExitStack()
                self.addCleanup(stack.close)
                if os.environ.get("OPENBAO_TEST_NO_GPG_AGENT") == "1":
                    # The cloud sandbox cannot launch gpg-agent. Keep the
                    # real Raft/seal API and use fixture owner proof only here.
                    owner_file = b"synthetic-owner-file"
                    recovery.public.touch(mode=0o600)
                    recovery.custody.mkdir(mode=0o700)
                    recovery.bundle.touch(mode=0o600)
                    init = c.put("sys/init", None, {"secret_shares":1,"secret_threshold":1})
                    token = init["root_token"]
                    def proof(home, raw, public):
                        if raw != owner_file:
                            raise RecoveryError("RECOVERY_FILE_INVALID")
                    stack.enter_context(patch.object(recovery, "open_key", side_effect=proof))
                    stack.enter_context(patch.object(recovery, "custody_share", return_value=init["keys_base64"][0]))
                    recovery.unseal_only(owner_file)
                else:
                    owner_file = recovery.generate()
                    recovery.confirm(owner_file)
                    recovery.custody.mkdir(mode=0o700, exist_ok=True)
                    initialize(c, recovery.custody, [recovery.public], recovery.public, 1, single_owner=True)
                    recovery.unseal_only(owner_file)
                    with keyring() as home:
                        recovery.open_key(home, owner_file, recovery.public)
                        _, token = recovery.custody_material(home)
                c.put("sys/mounts/existing", token, {"type":"kv", "options":{"version":"2"}})
                c.put("existing/data/credential", token, {"data":{"value":"already-stored"}})
                stop(proc)
                seal = configuration(root, enabled=True)
                key = root / KEY_DIR / KEY_FILE
                fingerprint = hashlib.sha256(key.read_bytes()).digest()
                cfg = configure(service, root / "tls", port, seal_config=seal)
                proc = launch(cfg, c, log)
                status = c.request("sys/seal-status")
                self.assertTrue(status["migration"] and status["sealed"])
                with self.assertRaises(RecoveryError):
                    recovery.unseal_only(b"not-the-owner-file")
                self.assertTrue(c.request("sys/seal-status")["sealed"])
                self.assertEqual(recovery.unseal_only(owner_file), "LOCAL_AUTO_UNSEAL_MIGRATED")
                for _ in range(40):
                    if not c.request("sys/seal-status")["migration"]:
                        break
                    time.sleep(0.25)
                self.assertFalse(c.request("sys/seal-status")["migration"])
                stop(proc)
                # Rebuild configuration exactly as the app does on another
                # restart, including if Supervisor reset the setup option.
                cfg = configure(service, root / "tls", port, seal_config=configuration(root, enabled=False))
                proc = launch(cfg, c, log)
                wait_unsealed(c)
                status = c.request("sys/seal-status")
                self.assertFalse(status["sealed"] or status["migration"])
                self.assertEqual(c.request("existing/data/credential", token)["data"]["data"]["value"],"already-stored")
                self.assertEqual(hashlib.sha256(key.read_bytes()).digest(),fingerprint)
                self.assertNotIn(owner_file, log.read_bytes())
                self.assertNotIn(key.read_bytes(), log.read_bytes())
            finally:
                stop(proc)


if __name__ == "__main__":
    unittest.main()
