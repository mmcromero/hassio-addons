"""Unit tests for temporary administrative access and fail-closed state handling."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock

from admin_access import (
    AdminAccessError,
    matches_local_lease,
    parse_remote_status,
    read_local_state,
    remote_disable,
    remote_enable,
    remote_status,
    remove_local_state,
    supervisor_set_admin_access,
    validate_duration,
    write_local_state,
)


class AdminAccessTests(unittest.TestCase):
    def setUp(self):
        self.lease = {
            "status": "active",
            "lease_id": "a" * 32,
            "expires_at": 2_000_000_000,
            "duration_minutes": 30,
        }

    def test_duration_allowlist(self):
        for value in (15, 30, 60, "30"):
            self.assertEqual(validate_duration(value), int(value))
        for value in (0, 5, 90, "forever", None, True):
            with self.subTest(value=value), self.assertRaises(AdminAccessError):
                validate_duration(value)

    def test_parse_active_and_inactive_status(self):
        raw = "noise\nSSH_MCP_ADMIN_LEASE=" + json.dumps(self.lease) + "\n"
        self.assertEqual(parse_remote_status(raw), self.lease)
        self.assertEqual(parse_remote_status('SSH_MCP_ADMIN_LEASE={"status":"inactive"}'),
                         {"status": "inactive"})

    def test_parse_status_fails_closed(self):
        for raw in ("", "SSH_MCP_ADMIN_LEASE=not-json",
                    'SSH_MCP_ADMIN_LEASE={"status":"active","lease_id":"short"}',
                    'SSH_MCP_ADMIN_LEASE={"status":"unknown"}'):
            with self.subTest(raw=raw), self.assertRaises(AdminAccessError):
                parse_remote_status(raw)

    def test_local_state_round_trip_and_permissions(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "admin-lease.json"
            write_local_state(path, "active", self.lease)
            loaded = read_local_state(path)
            self.assertEqual(loaded["lease_id"], self.lease["lease_id"])
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            write_local_state(path, "expired")
            self.assertEqual(read_local_state(path)["status"], "expired")
            remove_local_state(path)
            self.assertIsNone(read_local_state(path))

    def test_local_state_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "admin-lease.json"
            target = Path(temp) / "target"
            target.write_text("{}")
            path.symlink_to(target)
            with self.assertRaises(AdminAccessError):
                read_local_state(path)

    def test_local_state_rejects_untrusted_schema(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "admin-lease.json"
            path.write_text('{"schema":"wrong","status":"active"}')
            path.chmod(0o600)
            with self.assertRaises(AdminAccessError):
                read_local_state(path)

    def test_matches_same_active_lease_only(self):
        local = {"schema": "ssh-mcp-admin-lease-v1", **self.lease}
        self.assertTrue(matches_local_lease(local, self.lease))
        changed = dict(self.lease, lease_id="b" * 32)
        self.assertFalse(matches_local_lease(local, changed))
        self.assertFalse(matches_local_lease(None, self.lease))
        self.assertFalse(matches_local_lease(dict(local, status="revoked"), self.lease))

    def test_remote_status_uses_fixed_command(self):
        runner = Mock(return_value=Mock(returncode=0, stdout='SSH_MCP_ADMIN_LEASE={"status":"inactive"}', stderr=""))
        result = remote_status("100.91.192.102", Path("/data/ssh-home/.ssh/config"), runner=runner)
        self.assertEqual(result, {"status": "inactive"})
        argv = runner.call_args.args[0]
        self.assertEqual(argv[-1], "ssh-mcp-admin-status")
        self.assertIn("StrictHostKeyChecking=yes", argv)

    def test_remote_enable_uses_fixed_duration_command(self):
        output = "SSH_MCP_ADMIN_LEASE=" + json.dumps(self.lease)
        runner = Mock(return_value=Mock(returncode=0, stdout=output, stderr=""))
        result = remote_enable("100.91.192.102", Path("/tmp/config"), 30, runner=runner)
        self.assertEqual(result["lease_id"], self.lease["lease_id"])
        self.assertEqual(runner.call_args.args[0][-1], "ssh-mcp-admin-enable-30")

    def test_remote_disable_confirms_after_disconnect(self):
        inactive = 'SSH_MCP_ADMIN_LEASE={"status":"inactive"}'
        runner = Mock(side_effect=[
            Mock(returncode=255, stdout="", stderr="connection closed"),
            Mock(returncode=0, stdout=inactive, stderr=""),
        ])
        result = remote_disable("100.91.192.102", Path("/tmp/config"), runner=runner)
        self.assertEqual(result["status"], "inactive")
        self.assertEqual(runner.call_count, 2)

    def test_supervisor_updates_only_own_option(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'{"result":"ok"}'
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        opener = Mock(return_value=response)
        supervisor_set_admin_access(False, token="test-token", opener=opener)
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "http://supervisor/addons/self/options")
        self.assertEqual(json.loads(request.data), {"options": {"admin_access": False}})
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")


if __name__ == "__main__":
    unittest.main()
