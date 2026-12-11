from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch

from editorial_core import EditorialStore
from editorial_engagement_collect import Query
from editorial_engagement_runtime import Runtime

POST = "0" * 31 + "1"


class RuntimeTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.stores = {b: EditorialStore(self.root / b) for b in ("one", "two")}
        with self.stores["one"]._tx() as db:
            db.execute("""INSERT INTO posts
                (id,format,caption,created_at,state,publication_phase,remote_id,
                 publication_account_id,remote_details)
                VALUES (?,'carousel','',100,'published','done','300','101',
                        '{"timestamp":150}')""", (POST,))
        self.credentials = {
            ("one", "101"): {"purpose": "instagram_insights", "business_id": "one",
                             "account_id": "101", "version": "v27.0", "mode": "instagram",
                             "access_token": "synthetic-value"}
        }
        self.accounts = [("one", "101"), ("two", "102")]
        self.calls = []

        def make_reader(mode, version, token, ids):
            def read(path, params):
                self.calls.append((path, frozenset(ids), mode, version))
                return {"data": [{"name": "views", "period": "lifetime" if "300" in ids else "day",
                                  "total_value": {"value": 0 if "300" in ids else 3}}]}
            return read

        def queries(account, post):
            return (Query("media", post.remote_id, ("views",), "lifetime",
                          published_at=post.published_at) if post else
                    Query("account", account, ("views",), "day", "total_value"),)

        self.runtime = Runtime(accounts=lambda: self.accounts, store=self.stores.__getitem__,
                               credential=lambda b, a: self.credentials.get((b, a)),
                               queries=queries, open_db=lambda: sqlite3.connect(self.root / "test.db"),
                               start=125, wall=lambda: 200, monotonic=lambda: 200,
                               make_reader=make_reader)
        self.runtime.worker.initialize()

    def test_cache_account_and_media_collected_without_open_page(self):
        self.assertTrue(self.runtime.schedule.tick())
        self.assertTrue(self.runtime.schedule.tick())
        self.assertFalse(self.runtime.schedule.tick())
        self.assertEqual([p for p, *_ in self.calls], ["/101/insights", "/300/insights"])
        self.assertEqual(self.runtime.series("one","101",POST,"views","lifetime",start=125,end=201),
                         [(200, 0)])
        self.assertEqual(self.runtime.series("one","101",None,"views","day",start=125,end=201),
                         [(200, 3)])
        self.assertEqual(self.runtime.status("one","101",POST)["lastSuccessfulCheck"], 200)
        self.assertFalse(self.runtime.status("two","102")["configured"])

    def test_refuses_unowned_posts_and_ambiguous_account_mapping(self):
        with self.assertRaises(ValueError):
            self.runtime.request("two", "102", POST, reason="manual")
        self.accounts.append(("two", "101"))
        self.assertFalse(self.runtime.schedule.tick())
        self.assertEqual(self.calls, [])

    def test_revalidates_credential_when_job_is_claimed(self):
        self.assertEqual(self.runtime.request("one", "101", POST, reason="manual"), "queued")
        self.credentials.clear()
        self.assertTrue(self.runtime.schedule.tick())
        self.assertEqual(self.calls, [])
        self.assertEqual(self.runtime.request("one", "101", None, reason="manual"), "not_configured")

    def test_manual_refresh_on_post_requests_it_and_its_account(self):
        with patch.object(self.runtime.schedule, "request", return_value="queued") as request:
            self.assertEqual(self.runtime.request("one", "101", POST, reason="manual"), "queued")
            self.assertEqual(request.call_args_list, [
                call(("101", "300"), reason="manual"),
                call(("101", None), reason="manual"),
            ])
            request.reset_mock()
            self.runtime.request("one", "101", POST, reason="open")
            request.assert_called_once_with(("101", "300"), reason="open")
            request.reset_mock()
            self.runtime.request("one", "101", None, reason="manual")
            request.assert_called_once_with(("101", None), reason="manual")

    def test_manual_post_refresh_collects_both_without_waiting_for_periodic_scan(self):
        self.runtime.schedule.next_scan = 500
        self.assertEqual(self.runtime.request("one", "101", POST, reason="manual"), "queued")
        self.assertTrue(self.runtime.schedule.tick())
        self.assertTrue(self.runtime.schedule.tick())
        self.assertFalse(self.runtime.schedule.tick())
        self.assertEqual([path for path, *_ in self.calls], ["/300/insights", "/101/insights"])
