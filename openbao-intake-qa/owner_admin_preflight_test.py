"""Tests for proportional owner-admin setup preflight."""
from contextlib import nullcontext
import json
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

from owner_admin_preflight import OwnerAdminPreflight
from shared_credentials import SharedCredentials


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = 1000
        self.gate = OwnerAdminPreflight(self.root, clock=lambda: self.now)

    def save(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        path.chmod(0o600)

    def status(self, state="NO_SWAP_OBSERVED", swap=0, bao_swap=0,
               incident=False, ever=False, observed=1000):
        return {"state": state, "observed_at": observed,
                "metrics": {"swap_bytes": swap, "bao_swap_bytes": bao_swap},
                "prevention": False, "swap_ever_observed": ever,
                "incident_recorded": incident}

    def test_fresh_no_swap_is_allowed(self):
        self.save("memory-status.json", self.status())
        result = self.gate()
        self.assertEqual(result["state"], "NO_SWAP_OBSERVED")

    def test_fresh_swap_is_allowed_with_recorded_incident(self):
        self.save("memory-incident.json", {"state": "SWAP_DETECTED", "observed_at": 990})
        self.save("memory-status.json",
                  self.status("SWAP_DETECTED", swap=4096, bao_swap=2048,
                              incident=True, ever=True))
        result = self.gate()
        self.assertEqual(result["state"], "SWAP_DETECTED")
        self.assertEqual(result["swap_bytes"], 4096)

    def test_shared_mode_keeps_historical_incident_but_requires_current_zero_swap(self):
        self.save("memory-incident.json", {"state": "SWAP_DETECTED", "observed_at": 950})
        self.save("memory-status.json", self.status(incident=True, ever=True))
        self.assertTrue(self.gate.shared_current_memory()["incident_recorded"])
        self.save("memory-status.json", self.status("SWAP_DETECTED", swap=4096,
                                                    incident=True, ever=True))
        with self.assertRaises(ValueError):
            self.gate.shared_current_memory()
        self.save("memory-status.json", self.status(incident=True, ever=True, observed=900))
        with self.assertRaises(ValueError):
            self.gate.shared_current_memory()

    def test_stale_monitor_is_rejected(self):
        self.save("memory-status.json", self.status(observed=900))
        with self.assertRaises(ValueError):
            self.gate()

    def test_unavailable_monitor_is_rejected(self):
        self.save("memory-status.json", self.status("MONITOR_UNAVAILABLE"))
        with self.assertRaises(ValueError):
            self.gate()

    def test_swap_without_incident_is_rejected(self):
        self.save("memory-status.json",
                  self.status("SWAP_DETECTED", swap=4096, incident=True, ever=True))
        with self.assertRaises(ValueError):
            self.gate()

    def test_inconsistent_incident_flag_is_rejected(self):
        self.save("memory-incident.json", {"state": "SWAP_DETECTED", "observed_at": 990})
        self.save("memory-status.json", self.status())
        with self.assertRaises(ValueError):
            self.gate()

    def test_shared_swap_warning_applies_to_any_authorized_consumer(self):
        self.save("memory-incident.json", {"state": "SWAP_DETECTED", "observed_at": 990})
        self.save("memory-status.json", self.status("SWAP_DETECTED", swap=4096,
                                                    incident=True, ever=True))
        profiles = Mock(directory=self.root)
        profiles.locked.side_effect = nullcontext
        profiles.client.request.return_value = {"data": {
            "metadata": {"version": 1, "destroyed": False, "deletion_time": ""},
            "data": {"value": "fake-token"},
        }}
        shared = SharedCredentials(profiles, None, memory_gate=self.gate.shared_current_memory,
                                   consumer_memory_gate=self.gate)
        shared._load = Mock(return_value=(self.root, {}, Mock(path="secret")))
        shared._prepared = Mock(return_value=True)
        shared._audit = Mock()
        fingerprint = "a" * 64
        shared._read_grant = Mock(return_value={"active": True, "fingerprint": fingerprint})
        with patch("shared_credentials.identity", return_value=nullcontext("fake-session")):
            for name, app in (("github-repository-read", "central-kanban"),
                              ("github-projects-write", "central-kanban"),
                              ("another-credential", "another-app")):
                self.assertEqual(shared.consume(fingerprint, name, app)["version"], 1)
                shared._read_grant.assert_called_with(self.root, "grant-" + app)
                shared._audit.assert_any_call("memory_warning", name=name, app=app,
                                              outcome="swap_detected")
            shared._read_grant.side_effect = FileNotFoundError
            with self.assertRaisesRegex(ValueError, "SHARED_CREDENTIAL_UNAVAILABLE"):
                shared.consume(fingerprint, "another-credential", "unregistered-app")
            shared._read_grant.side_effect = None
            with self.assertRaises(ValueError):
                shared.grant("github-repository-read", "central-kanban", fingerprint)
            for grant, peer in (({"active": True, "fingerprint": fingerprint}, "b" * 64),
                                ({"active": False, "fingerprint": fingerprint}, fingerprint)):
                shared._read_grant.return_value = grant
                with self.assertRaisesRegex(ValueError, "SHARED_CREDENTIAL_UNAVAILABLE"):
                    shared.consume(peer, "github-repository-read", "central-kanban")
            shared._read_grant.return_value = {"active": True, "fingerprint": fingerprint}
            for status in (self.status("SWAP_DETECTED", swap=4096, incident=True, ever=True, observed=900),
                           self.status("SWAP_DETECTED", swap=0, incident=True, ever=True)):
                self.save("memory-status.json", status)
                with self.assertRaisesRegex(ValueError, "SHARED_CREDENTIAL_UNAVAILABLE"):
                    shared.consume(fingerprint, "github-repository-read", "central-kanban")
        self.assertEqual(profiles.client.request.call_count, 3)


if __name__ == "__main__":
    unittest.main()
