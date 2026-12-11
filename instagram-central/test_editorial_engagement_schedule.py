import unittest
from types import SimpleNamespace

from editorial_engagement_refresh import Refresh
from editorial_engagement_schedule import Schedule


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.clock = lambda: self.now
        self.refresh = Refresh(interval=900, cooldown=45, wall=self.clock,
                               monotonic=self.clock)
        self.account = ("100", None)
        self.media = ("100", "200")
        self.seen = []
        self.checked = {}

        def step():
            job = self.refresh.claim()
            if job is None:
                return False
            self.seen.append(job.target)
            self.checked[job.target] = self.now
            self.refresh.finish(job, success=True)
            return True

        worker = SimpleNamespace(step=step, status=lambda target: {
            "lastSuccessfulCheck": self.checked.get(target)})
        self.schedule = Schedule(worker, self.refresh,
                                 lambda: [self.account, self.media],
                                 wall=self.clock, monotonic=self.clock)

    def test_periodic_does_not_require_open_page_and_honors_interval(self):
        self.assertTrue(self.schedule.tick())
        self.assertTrue(self.schedule.tick())
        self.assertFalse(self.schedule.tick())
        self.now += 899
        self.assertFalse(self.schedule.tick())
        self.now += 1
        self.assertTrue(self.schedule.tick())
        self.assertEqual(self.seen, [self.account, self.media, self.account])

    def test_restart_retains_freshness_but_manual_is_prioritized(self):
        self.checked[self.account] = self.now - 30
        self.assertEqual(self.schedule.request(self.account, reason="open"), "fresh")
        self.assertEqual(self.schedule.request(self.account, reason="manual"), "queued")
        self.schedule.tick()
        self.schedule.tick()
        self.assertEqual(self.seen, [self.account, self.media])

    def test_provider_backoff_preserves_queued_work(self):
        self.refresh.request(self.account, reason="manual")
        job = self.refresh.claim()
        self.refresh.finish(job, success=False, retry_after=120)
        self.now += 120
        self.assertTrue(self.schedule.tick())
        self.assertEqual(self.seen, [self.account])

    def test_registry_failure_does_not_block_manual_work(self):
        def unavailable():
            raise ValueError("unavailable")
        self.schedule.eligible_targets = unavailable
        self.schedule.request(self.media, reason="manual")
        self.assertTrue(self.schedule.tick())
        self.assertEqual(self.seen, [self.media])


if __name__ == "__main__":
    unittest.main()
