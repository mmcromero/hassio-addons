"""Unit tests for the remote lease client and the own Supervisor options."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from admin_access import (
    AdminAccessError,
    parse_remote_status,
    remote_disable,
    remote_enable,
    remote_status,
    supervisor_apply_options,
    supervisor_read_options,
    validate_duration,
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

    def _self_options(self, enabled=True, **more):
        return {"mode":"universal", "host":"example.test", "ssh_user":"ssh_mcp", "ssh_port":22,
                "admin_access":enabled, "admin_access_duration":"60", "admin_access_indefinite":False, **more}

    def _requester(self, *answers):
        return Mock(side_effect=[{"result":"ok"} if a is None else {"data":{"options":a}} for a in answers])

    def test_options_saved_before_this_version_are_never_indefinite(self):
        old=self._self_options();del old["admin_access_indefinite"];old["admin_access_duration"]=30
        self.assertEqual(supervisor_read_options(self._requester(old)),
                         self._self_options(admin_access_duration="30"))

    def test_apply_writes_once_and_reads_back(self):
        before=self._self_options(False);after=self._self_options(admin_access_indefinite=True)
        requester=self._requester(before,None,after)
        supervisor_apply_options(before,after,requester)
        self.assertEqual(requester.call_args_list[1].args,("POST","/addons/self/options",{"options":after}))
        same=self._requester(before,before);supervisor_apply_options(before,before,same)
        self.assertTrue(all(c.args[0]=="GET" for c in same.call_args_list))

    def test_apply_fails_closed(self):
        before=self._self_options();after=self._self_options(False)
        for answers,calls in (((self._self_options(ssh_port=2222),),1),((before,None,before),3),(({**before,"unexpected":"x"},),1)):
            requester=self._requester(*answers)
            with self.assertRaises(AdminAccessError):supervisor_apply_options(before,after,requester)
            self.assertEqual(requester.call_count,calls)
        # Only the owner's switches: never the target, account or mode.
        requester=Mock()
        with self.assertRaises(AdminAccessError):supervisor_apply_options(before,{**after,"host":"10.0.0.9"},requester)
        requester.assert_not_called()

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


if __name__ == "__main__":
    unittest.main()

