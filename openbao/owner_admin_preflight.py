"""Proportional preflight for the one-time owner administration setup.

The owner explicitly accepts residual swap risk for manual credential inventory.
This gate requires a fresh, trustworthy memory sample but does not require swap=0.
It is deliberately separate from OwnerPilotGate and DirectRiskGate.
"""
import json
import time
from pathlib import Path

from external_intake import private_read
from provision import check


class OwnerAdminPreflight:
    def __init__(self, root, *, clock=time.time):
        self.root = Path(root)
        self.clock = clock

    def __call__(self):
        status = json.loads(private_read(self.root / "memory-status.json", 16384))
        check(isinstance(status, dict) and
              set(status) == {"state", "observed_at", "metrics", "prevention",
                              "swap_ever_observed", "incident_recorded"})
        check(status["state"] in ("NO_SWAP_OBSERVED", "SWAP_DETECTED"))
        observed = status["observed_at"]
        check(type(observed) is int and self.clock() - 45 <= observed <= self.clock() + 5)
        check(status["prevention"] is False)
        check(type(status["swap_ever_observed"]) is bool and
              type(status["incident_recorded"]) is bool)
        metrics = status["metrics"]
        check(isinstance(metrics, dict))
        swap = metrics.get("swap_bytes")
        bao_swap = metrics.get("bao_swap_bytes")
        check(type(swap) is int and swap >= 0 and
              type(bao_swap) is int and bao_swap >= 0)
        try:
            incident = private_read(self.root / "memory-incident.json", 16384)
        except FileNotFoundError:
            incident = None
        check(status["incident_recorded"] == (incident is not None))
        check(not status["swap_ever_observed"] or incident is not None)
        if status["state"] == "NO_SWAP_OBSERVED":
            check(swap == 0 and bao_swap == 0)
        else:
            check(swap > 0 or bao_swap > 0)
            check(incident is not None)
        return {"state": status["state"], "swap_bytes": swap,
                "bao_swap_bytes": bao_swap, "incident_recorded": incident is not None}


    def shared_current_memory(self):
        """Opt-in for shared credentials; a prior incident remains auditable."""
        status = self()
        check(status["state"] == "NO_SWAP_OBSERVED"
              and status["swap_bytes"] == 0 and status["bao_swap_bytes"] == 0)
        return status
