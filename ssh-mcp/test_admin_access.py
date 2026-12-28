"""Unit tests for temporary administrative access and fail-closed state handling."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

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

    def _self_options(self, enabled=True):
        return {"mode":"universal", "host":"example.test", "ssh_user":"ssh_mcp", "ssh_port":22,
                "admin_access":enabled, "admin_access_duration":"60"}

    def test_supervisor_updates_only_own_option(self):
        before=self._self_options()
        after={**before,"admin_access":False}
        requester=Mock(side_effect=[{"data":{"options":before}}, {"data":{"options":before}},
                                    {"result":"ok"}, {"data":{"options":after}}])
        self.assertTrue(supervisor_set_admin_access(False, requester=requester))
        self.assertEqual(requester.call_args_list[2].args,("POST","/addons/self/options",{"options":after}))
        self.assertEqual(requester.call_args_list[3].args,("GET","/addons/self/info"))

    def test_supervisor_never_enables_or_overwrites_changed_options(self):
        requester=Mock()
        with self.assertRaises(AdminAccessError):supervisor_set_admin_access(True,requester=requester)
        requester.assert_not_called()
        before=self._self_options()
        requester=Mock(side_effect=[{"data":{"options":before}}, {"data":{"options":{**before,"ssh_port":2222}}}])
        with self.assertRaises(AdminAccessError):supervisor_set_admin_access(False,requester=requester)
        self.assertEqual(requester.call_count,2)

    def test_supervisor_unconfirmed_and_unknown_fields_fail_closed(self):
        before=self._self_options()
        requester=Mock(side_effect=[{"data":{"options":before}}, {"data":{"options":before}},
                                    {"result":"ok"}, {"data":{"options":before}}])
        with self.assertRaises(AdminAccessError):supervisor_set_admin_access(False,requester=requester)
        requester=Mock(return_value={"data":{"options":{**before,"unexpected":"value"}}})
        with self.assertRaises(AdminAccessError):supervisor_set_admin_access(False,requester=requester)
        self.assertEqual(requester.call_count,1)

    def test_native_socket_preferred_and_no_token_transmitted(self):
        from admin_access import _supervisor_request
        response=MagicMock();response.status=200;response.read.return_value=b'{"result":"ok","data":{}}'
        response.__enter__.return_value=response
        with patch.dict(os.environ,{"SUPERVISOR_SOCKET":"/run/app/supervisor.sock","SUPERVISOR_TOKEN":"not-transmitted"}), \
             patch("admin_access._SupervisorSocket") as native, patch("admin_access.http.client.HTTPConnection") as tcp:
            conn=native.return_value;conn.getresponse.return_value=response
            self.assertEqual(_supervisor_request("GET","/addons/self/info")["result"],"ok")
            native.assert_called_once_with("/run/app/supervisor.sock");tcp.assert_not_called()
            self.assertNotIn("Authorization",conn.request.call_args.kwargs["headers"])
            conn.close.assert_called_once()

    def test_supervisor_already_disabled_no_post(self):
        requester=Mock(return_value={"data":{"options":self._self_options(False)}})
        self.assertTrue(supervisor_set_admin_access(False,requester=requester))
        requester.assert_called_once_with("GET","/addons/self/info")


if __name__ == "__main__":
    unittest.main()

