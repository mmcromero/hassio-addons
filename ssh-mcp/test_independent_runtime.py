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
        with patch.object(run,"read_options",return_value={"mode":"universal","tunnel_id":"old-unused"}), \
             patch.object(run,"setup_ssh",return_value="100.91.192.102") as setup, \
             patch.object(run,"read_token",return_value="fixture") as read, \
             patch.object(run,"Listener") as listener, patch.object(run,"OwnerWindow") as window, \
             patch.object(run,"create_panel"), patch.object(run,"OLD_STATE"), \
             patch.object(run,"run_checked"), patch.object(run.signal,"signal"), patch.object(run,"_stop_requested",False):
            listener.return_value.failed.return_value=1
            self.assertEqual(run.main(),1)
            self.assertEqual(read.call_args.args,(run.CFG/"universal-http-token",))
            self.assertEqual(listener.call_args.args,("100.91.192.102","fixture"))
            setup.assert_called_once();window.return_value.stop.assert_called_once_with();listener.return_value.close.assert_called_once_with()

    def test_universal_never_generates_a_replacement_key(self):
        with patch.object(run,"dedicated_key",side_effect=SystemExit("missing key")) as key:
            with self.assertRaises(SystemExit):
                run.setup_ssh({})
            key.assert_called_once_with()

    def test_qualification_never_launches_network_service(self):
        with patch.object(run,"read_options",return_value={"mode":"qualification"}), \
             patch.object(run,"dedicated_key") as key, patch.object(run,"Listener") as launch, \
             patch.object(run,"run_checked"), patch.object(run.signal,"signal"), patch.object(run,"_stop_requested",True):
            self.assertEqual(run.main(),0)
            key.assert_called_once_with(allow_create=True)
            launch.assert_not_called()

    def test_native_runtime_contains_no_legacy_transport_or_credential(self):
        code=Path(run.__file__).read_text()
        for forbidden in ("tunnel-client","tunnel-api-key","CONTROL_PLANE_API_KEY","launch_tunnel"):
            self.assertNotIn(forbidden,code)

if __name__=="__main__":
    unittest.main()


