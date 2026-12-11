import unittest

from editorial_engagement_refresh import Refresh


class RefreshTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.clock = Refresh(monotonic=lambda: self.now, wall=lambda: 2000 + self.now)
        self.a, self.b = ("10", None), ("10", "20")

    def test_stale_open_and_periodic_share_one_job(self):
        self.assertEqual(self.clock.status(self.a)["state"], "initial")
        self.assertEqual(self.clock.request(self.a, reason="open"), "queued")
        self.assertEqual(self.clock.request(self.a, reason="periodic"), "queued")
        job = self.clock.claim()
        self.assertEqual(self.clock.request(self.a, reason="manual"), "running")
        self.assertIsNone(self.clock.claim())
        self.assertTrue(self.clock.finish(job, success=True))
        self.now = 500
        self.assertEqual(self.clock.request(self.a, reason="open"), "fresh")
        self.now = 900
        self.assertEqual(self.clock.request(self.a, reason="periodic"), "queued")

    def test_manual_promotes_existing_job_without_duplicate(self):
        self.clock.request(self.a, reason="periodic")
        self.clock.request(self.b, reason="periodic")
        self.clock.request(self.b, reason="manual")
        job = self.clock.claim()
        self.assertEqual(job.target, self.b)
        self.clock.finish(job, success=True)
        self.assertEqual(self.clock.claim().target, self.a)

    def test_manual_respects_cooldown_and_retry_after(self):
        self.clock.request(self.a, reason="manual")
        self.clock.finish(self.clock.claim(), success=True)
        self.assertEqual(self.clock.request(self.a, reason="manual"), "cooldown")
        self.now = 45
        self.clock.request(self.a, reason="manual")
        job = self.clock.claim()
        self.clock.finish(job, success=False, retry_after=120)
        self.assertEqual(self.clock.status(self.a),
                         {"lastSuccessfulCheck": 2000, "state": "stale_error"})
        self.now = 164
        self.assertEqual(self.clock.request(self.a, reason="manual"), "cooldown")
        self.now = 165
        self.assertEqual(self.clock.request(self.a, reason="manual"), "queued")

    def test_old_job_cannot_mark_new_job_complete(self):
        self.clock.request(self.a, reason="manual")
        previous = self.clock.claim()
        self.clock.finish(previous, success=True)
        self.now = 45
        self.clock.request(self.a, reason="manual")
        self.assertIsNotNone(self.clock.claim())
        self.assertFalse(self.clock.finish(previous, success=True))
        self.assertEqual(self.clock.status(self.a)["state"], "refreshing")

    def test_remote_retry_after_defers_other_waiting_targets(self):
        self.clock.request(self.a, reason="periodic")
        self.clock.request(self.b, reason="periodic")
        job = self.clock.claim()
        self.clock.finish(job, success=False, retry_after=120)
        self.assertIsNone(self.clock.claim())
        self.now = 120
        self.assertEqual(self.clock.claim().target, self.b)
