from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from editorial_engagement_collect import Query, RateLimited
from editorial_engagement_refresh import Refresh
from editorial_engagement_store import read_series
from editorial_engagement_worker import Plan, Worker


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.now = 120
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "test.db"
        self.target = ("101", None)

    def build(self, resolver):
        refresh = Refresh(monotonic=lambda: self.now, wall=lambda: self.now)
        worker = Worker(refresh, lambda: sqlite3.connect(self.path), resolver,
                        wall=lambda: self.now)
        worker.initialize()
        return worker

    def plan(self, get):
        return Plan("101", (Query("account", "101", ("views",), "day"),),
                    frozenset(), 60, get)

    def test_successful_empty_read_is_recorded_across_restart(self):
        worker = self.build(lambda _: self.plan(lambda *_: {"data": []}))
        self.assertFalse(worker.step())
        worker.refresh.request(self.target, reason="manual")
        self.assertTrue(worker.step())
        restarted = self.build(lambda _: None)
        self.assertEqual(restarted.status(self.target),
                         {"state": "ready", "lastSuccessfulCheck": 120})
        self.assertEqual(restarted.status(("102", None)),
                         {"state": "initial", "lastSuccessfulCheck": None})

    def test_rate_limit_keeps_last_good_check_and_defers_next_attempt(self):
        worker = self.build(lambda _: self.plan(lambda *_: {"data": []}))
        worker.refresh.request(self.target, reason="manual")
        worker.step()
        self.now = 180
        def limited(*_):
            raise RateLimited(100)
        worker.resolve_plan = lambda _: self.plan(limited)
        worker.refresh.request(self.target, reason="manual")
        worker.step()
        self.assertEqual(worker.status(self.target),
                         {"state": "stale_error", "lastSuccessfulCheck": 120})
        self.now = 250
        self.assertEqual(worker.refresh.request(self.target, reason="manual"), "cooldown")

    def test_wrong_account_plan_never_reads(self):
        calls = []
        def fail_on_read(*args):
            calls.append(args)
            return {"data": []}
        worker = self.build(lambda _: self.plan(fail_on_read))
        worker.refresh.request(("102", None), reason="manual")
        worker.step()
        self.assertIsNone(worker.status(("102", None))["lastSuccessfulCheck"])
        self.assertEqual(calls, [])

    def test_partial_check_records_success_without_discarding_missing_metrics(self):
        queries = (Query("account", "101", ("views",), "day"),
                   Query("account", "101", ("profile_views",), "day"))

        def get(_, params):
            if params["metric"] == "profile_views":
                raise RuntimeError("unavailable")
            return {"data": [{"name": "views", "period": "day",
                              "total_value": {"value": 0}}]}

        worker = self.build(lambda _: Plan("101", queries, frozenset(), 60, get))
        worker.refresh.request(self.target, reason="manual")
        self.assertTrue(worker.step())
        self.assertEqual(worker.status(self.target),
                         {"state": "partial", "lastSuccessfulCheck": 120})
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(read_series(db, "101", "account", "101", "views",
                                         "day", start=60, end=121), [(120, 0)])
            self.assertEqual(read_series(db, "101", "account", "101", "profile_views",
                                         "day", start=60, end=121), [])
        restarted = self.build(lambda _: None)
        self.assertEqual(restarted.status(self.target)["lastSuccessfulCheck"], 120)
