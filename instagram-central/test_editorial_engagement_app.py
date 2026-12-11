from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from editorial_engagement_app import START, create, plans
from editorial_engagement_collect import _request
from editorial_engagement_targets import Published


class AppTests(TestCase):
    def test_initial_plans_do_not_mix_post_types_or_use_unbounded_ranges(self):
        account = plans("123", None)[0]
        url, params = _request(account, "123", START, START + 80 * 86400, frozenset())
        self.assertEqual(url, "/123/insights")
        self.assertEqual(params["since"], str(START + 73 * 86400))
        self.assertEqual(params["period"], "day")
        post = Published("0"*32, "345", "carousel", START)
        metrics = plans("123", post)[0].metrics
        self.assertIn("saved", metrics)
        self.assertNotIn("viewers", metrics)
        story = Published("1"*32, "346", "story", START)
        self.assertNotIn("saved", plans("123", story)[0].metrics)

    def test_account_totals_use_separate_bounded_requests_without_aliasing(self):
        slot = START + 10 * 86400
        rows = {_request(q, "123", START, slot, frozenset())[1]["metric"]:
                _request(q, "123", START, slot, frozenset())[1]
                for q in plans("123", None)}
        self.assertEqual(set(rows), {"reach", "profile_views", "views",
                                     "total_interactions", "profile_links_taps"})
        self.assertEqual(rows["reach"]["metric_type"], "time_series")
        self.assertNotIn("metric_type", rows["profile_views"])
        for metric in ("views", "total_interactions", "profile_links_taps"):
            self.assertEqual(rows[metric], {"metric": metric, "period": "day",
                             "metric_type": "total_value",
                             "since": str(START + 3 * 86400), "until": str(slot)})

    def test_native_schedule_can_initialize_without_token(self):
        with TemporaryDirectory() as root:
            service = create(root=root, settings=lambda: {"insights_interval_minutes": 20},
                             accounts=lambda: [("store", "123")], store=None,
                             credential=lambda *_: None)
            service.worker.initialize()
            self.assertEqual(service.refresh.interval, 1200)
            self.assertFalse(service.schedule.tick())
            self.assertFalse(service.status("store","123")["configured"])
            self.assertTrue((Path(root) / "editorial-engagement.sqlite3").is_file())

    def test_profile_action_breakdown_is_separate_and_not_sent_for_reels(self):
        for fmt, count in (("carousel", 2), ("story", 2), ("reel", 1)):
            post = Published("0"*32, "345", fmt, START)
            queries = plans("123", post)
            self.assertEqual(len(queries), count)
            self.assertIsNone(queries[0].breakdown)
            if count == 2:
                _, params = _request(queries[1], "123", START, START + 900, {"345"})
                self.assertEqual(params, {"metric": "profile_activity", "breakdown": "action_type"})
