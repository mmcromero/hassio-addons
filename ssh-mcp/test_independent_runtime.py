"""Closed native-only startup; no external network or real credentials in tests."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import run

class IndependentRuntimeTests(unittest.TestCase):
    def test_rejects_legacy_and_admin_modes(self):
        for opts in ({"mode":"active"},{"mode":"unknown"},{"mode":"qualification","admin_access":True}):
            with self.assertRaises(SystemExit):
                run.selected_mode(opts)
        self.assertEqual(run.selected_mode({"mode":"universal","tunnel_id":"old-unused"}),"universal")
        self.assertEqual(run.selected_mode({"mode":"qualification"}),"qualification")

    def test_native_start_ignores_legacy_option_and_fails_on_unexpected_listener_exit(self):
        proc=Mock()
        proc.poll.return_value=0
        proc.returncode=0
        with patch.object(run,"read_options",return_value={"mode":"universal","tunnel_id":"old-unused"}), \
             patch.object(run,"setup_ssh",return_value="100.91.192.102") as setup, \
             patch.object(run,"prepare_profile",return_value=(False,False)), \
             patch.object(run,"read_token",return_value="fixture") as read, \
             patch.object(run,"launch_http",return_value=proc) as launch, \
             patch.object(run,"run_checked"), patch.object(run.signal,"signal"), \
             patch.object(run,"stop_process") as stop, patch.object(run,"_stop_requested",False):
            self.assertEqual(run.main(),1)
            self.assertEqual(read.call_args.args,(run.CFG/"universal-http-token",))
            self.assertEqual(launch.call_args.args,("100.91.192.102","fixture",False))
            setup.assert_called_once()
            stop.assert_called_once_with(proc)

    def test_universal_never_generates_a_replacement_key(self):
        with patch.object(run,"dedicated_key",side_effect=SystemExit("missing key")) as key:
            with self.assertRaises(SystemExit):
                run.setup_ssh({})
            key.assert_called_once_with()

    def test_qualification_never_launches_network_service(self):
        with patch.object(run,"read_options",return_value={"mode":"qualification"}), \
             patch.object(run,"dedicated_key") as key, patch.object(run,"launch_http") as launch, \
             patch.object(run,"run_checked"), patch.object(run.signal,"signal"), patch.object(run,"_stop_requested",True):
            self.assertEqual(run.main(),0)
            key.assert_called_once_with(allow_create=True)
            launch.assert_not_called()

    def test_stale_local_true_cannot_reenable_when_supervisor_off(self):
        opts={"mode":"universal","host":"example.test","ssh_user":"ssh_mcp","ssh_port":22,
              "admin_access":True,"admin_access_duration":60}
        with patch.object(run,"supervisor_read_options",return_value={**opts,"admin_access":False}), \
             patch.object(run,"read_local_state",return_value=None), \
             patch.object(run,"remote_status",return_value={"status":"inactive"}), \
             patch.object(run,"remove_local_state"), patch.object(run,"remote_enable") as enable:
            self.assertEqual(run.prepare_profile(opts,"example.test"),(False,False))
            enable.assert_not_called()

    def test_expiration_clears_receipt_only_after_supervisor_readback(self):
        with patch.object(run,"supervisor_set_admin_access",return_value=True), \
             patch.object(run,"remove_local_state") as clear:
            self.assertTrue(run.supervisor_disable_admin());clear.assert_called_once_with(run.STATE)
        with patch.object(run,"supervisor_set_admin_access",side_effect=run.AdminAccessError("failed")), \
             patch.object(run,"remove_local_state") as clear:
            self.assertFalse(run.supervisor_disable_admin());clear.assert_not_called()

    def test_native_runtime_contains_no_legacy_transport_or_credential(self):
        code=Path(run.__file__).read_text()
        for forbidden in ("tunnel-client","tunnel-api-key","CONTROL_PLANE_API_KEY","launch_tunnel"):
            self.assertNotIn(forbidden,code)

if __name__=="__main__":
    unittest.main()


