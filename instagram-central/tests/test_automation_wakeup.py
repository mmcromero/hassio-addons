"""Offline tests for the Central-to-n8n event dispatcher."""
import json
import threading
import unittest
from urllib.error import URLError

from automation_wakeup import AutomationWakeup, N8N_WEBHOOK_URL


class FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class AutomationWakeupTests(unittest.TestCase):
    def test_sends_only_generic_event_with_existing_bridge_header(self):
        captured = {}
        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["headers"] = {k.lower(): v for k, v in request.header_items()}
            captured["body"] = json.loads(request.data)
            captured["timeout"] = timeout
            return FakeResponse()

        dispatcher = AutomationWakeup(
            lambda: {"bridge_secret": "x" * 40},
            opener=opener,
        )
        dispatch_id = "a" * 32
        self.assertEqual(dispatcher.send_once(dispatch_id), "sent")
        self.assertEqual(captured["url"], N8N_WEBHOOK_URL)
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["headers"]["x-instagram-bridge-secret"], "x" * 40)
        self.assertEqual(captured["body"], {
            "event": "instagram.inbound.available",
            "dispatchId": dispatch_id,
        })
        self.assertEqual(captured["timeout"], 3)
        self.assertNotIn("messageText", captured["body"])
        self.assertNotIn("senderId", captured["body"])

    def test_missing_bridge_secret_does_not_send(self):
        calls = []
        dispatcher = AutomationWakeup(lambda: {}, opener=lambda *a, **k: calls.append((a, k)))
        self.assertEqual(dispatcher.send_once("b" * 32), "not_configured")
        self.assertEqual(calls, [])

    def test_worker_retries_delivery_and_accepts_only_current_completion(self):
        calls = []
        delivered = threading.Event()
        holder = {}

        def opener(request, timeout):
            payload = json.loads(request.data)
            calls.append(payload["dispatchId"])
            if len(calls) == 1:
                raise URLError("synthetic offline")
            self.assertTrue(holder["dispatcher"].complete(payload["dispatchId"]))
            delivered.set()
            return FakeResponse()

        dispatcher = AutomationWakeup(
            lambda: {"bridge_secret": "y" * 40},
            opener=opener,
            completion_timeout_seconds=0.5,
            retry_initial_seconds=0.01,
            retry_max_seconds=0.02,
        )
        holder["dispatcher"] = dispatcher
        worker = threading.Thread(target=dispatcher.run, daemon=True)
        worker.start()
        dispatcher.notify()
        self.assertTrue(delivered.wait(1))
        dispatcher.stop()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertTrue(dispatcher.complete(calls[0]))
        self.assertFalse(dispatcher.complete("z" * 32))


if __name__ == "__main__":
    unittest.main()
