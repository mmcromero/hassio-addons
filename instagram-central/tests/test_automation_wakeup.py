"""Offline tests for durable event dispatch and temporary HMAC signatures."""
import json
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from unittest.mock import patch

from automation_wakeup import AutomationWakeup, N8N_WEBHOOK_URL, enqueue, ensure_schema


class FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TempDatabase:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def __call__(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("""CREATE TABLE IF NOT EXISTS inbound (
            recipient_id TEXT NOT NULL,sender_id TEXT NOT NULL,message_id TEXT NOT NULL,
            processed_at TEXT,claim_until TEXT,source TEXT,message_at TEXT,
            PRIMARY KEY(recipient_id,sender_id,message_id))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS handoff (
            recipient_id TEXT NOT NULL,sender_id TEXT NOT NULL,state TEXT NOT NULL,
            updated_at TEXT NOT NULL,PRIMARY KEY(recipient_id,sender_id))""")
        ensure_schema(conn)
        try:
            with conn:
                yield conn
        finally:
            conn.close()


class AutomationWakeupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.database = TempDatabase(Path(self.tmp.name) / "instagram.sqlite3")
        self.secret = "x" * 40
        with self.database() as conn:
            conn.execute("""INSERT INTO inbound
                (recipient_id,sender_id,message_id,source,message_at)
                VALUES('business-1','12345678','m1','webhook','2026-12-04T10:00:00+00:00')""")
            self.dispatch_id = enqueue(conn, "business-1", "12345678", "m1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sends_generic_event_with_temporary_hmac_and_no_master_header(self):
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["headers"] = {k.lower(): v for k, v in request.header_items()}
            captured["body"] = json.loads(request.data)
            captured["timeout"] = timeout
            return FakeResponse()

        dispatcher = AutomationWakeup(
            lambda: {"bridge_secret": self.secret},
            self.database,
            opener=opener,
        )
        self.assertEqual(dispatcher.send_once(self.dispatch_id), "sent")
        payload = captured["body"]
        self.assertEqual(captured["url"], N8N_WEBHOOK_URL)
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(set(payload), {"event", "dispatchId", "timestamp", "signature"})
        self.assertEqual(payload["event"], "instagram.inbound.available")
        self.assertEqual(payload["dispatchId"], self.dispatch_id)
        self.assertNotIn("x-instagram-bridge-secret", captured["headers"])
        self.assertEqual(captured["headers"]["content-type"], "application/json")
        self.assertEqual(captured["timeout"], 3)
        self.assertTrue(dispatcher.verify(payload, {"bridge_secret": self.secret}))
        altered = dict(payload, signature="0" * 64)
        self.assertFalse(dispatcher.verify(altered, {"bridge_secret": self.secret}))

    def test_missing_bridge_secret_does_not_send(self):
        calls = []
        dispatcher = AutomationWakeup(
            lambda: {}, self.database,
            opener=lambda *a, **k: calls.append((a, k)))
        self.assertEqual(dispatcher.send_once(self.dispatch_id), "not_configured")
        self.assertEqual(calls, [])

    def test_complete_refuses_an_unprocessed_dispatch(self):
        dispatcher = AutomationWakeup(lambda: {"bridge_secret": self.secret}, self.database)
        self.assertFalse(dispatcher.complete(self.dispatch_id))

    def test_outbox_retry_survives_a_new_worker_instance(self):
        first = AutomationWakeup(
            lambda: {"bridge_secret": self.secret}, self.database,
            retry_initial_seconds=0.01, retry_max_seconds=0.02)
        item = first._claim_next_due()
        self.assertEqual(item, (self.dispatch_id, 1))
        first._schedule_retry(self.dispatch_id, item[1], "synthetic_failure")
        time.sleep(0.02)
        second = AutomationWakeup(
            lambda: {"bridge_secret": self.secret}, self.database)
        resumed = second._claim_next_due()
        self.assertEqual(resumed, (self.dispatch_id, 2))

    def test_next_wait_does_not_spin_on_later_same_conversation_dispatch(self):
        with self.database() as conn:
            later_dispatch = enqueue(conn, "business-1", "12345678", "m2")
            lease_until = (datetime.now(timezone.utc) + timedelta(seconds=5)).isoformat()
            now = datetime.now(timezone.utc).isoformat()
            conn.execute("""UPDATE automation_outbox SET state='awaiting_ack',
                lease_until=?,updated_at=? WHERE dispatch_id=?""",
                (lease_until,now,self.dispatch_id))
            conn.execute("""UPDATE automation_outbox SET state='pending',
                next_attempt_at=?,lease_until=NULL,updated_at=? WHERE dispatch_id=?""",
                (now,now,later_dispatch))
        dispatcher = AutomationWakeup(
            lambda: {"bridge_secret": self.secret}, self.database)
        self.assertGreater(dispatcher._next_wait_seconds(), 4.0)

    def test_worker_retries_delivery_and_accepts_only_current_completion(self):
        calls = []
        completions = []
        waits = []
        now = datetime.now(timezone.utc) + timedelta(seconds=1)

        def opener(request, timeout):
            payload = json.loads(request.data)
            calls.append(payload["dispatchId"])
            if len(calls) == 1:
                raise URLError("synthetic offline")
            with self.database() as conn:
                conn.execute("""UPDATE inbound SET processed_at=?
                    WHERE recipient_id='business-1' AND sender_id='12345678' AND message_id='m1'""",
                    ("2026-12-04T10:01:00+00:00",))
            completions.append(dispatcher.complete(payload["dispatchId"]))
            dispatcher.stop()
            return FakeResponse()

        dispatcher = AutomationWakeup(
            lambda: {"bridge_secret": self.secret},
            self.database,
            opener=opener,
            completion_timeout_seconds=0.5,
            retry_initial_seconds=0.01,
            retry_max_seconds=0.02,
        )
        def virtual_wait(seconds):
            nonlocal now
            waits.append(seconds)
            self.assertEqual(len(waits), 1)
            self.assertIsNotNone(seconds)
            with self.database() as conn:
                state, attempts, retry_at = conn.execute("""SELECT state,attempts,next_attempt_at
                    FROM automation_outbox WHERE dispatch_id=?""", (self.dispatch_id,)).fetchone()
            retry = datetime.fromisoformat(retry_at)
            self.assertEqual((state, attempts), ("pending", 1))
            self.assertAlmostEqual((retry - now).total_seconds(), 0.01)
            self.assertGreaterEqual(seconds, (retry - now).total_seconds())
            now += timedelta(seconds=seconds)
            return False

        # Real worker, outbox and acknowledgment; only the wait and UTC clock
        # are controlled so ARM64 emulation cannot change the retry timing.
        with patch("automation_wakeup._utc_now", side_effect=lambda: now), \
             patch.object(dispatcher._wake, "wait", side_effect=virtual_wait):
            dispatcher.run()
        self.assertEqual(completions, [True])
        self.assertEqual(len(waits), 1)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertTrue(dispatcher.complete(calls[0]))
        self.assertFalse(dispatcher.complete("z" * 32))


if __name__ == "__main__":
    unittest.main()
