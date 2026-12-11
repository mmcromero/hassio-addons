import sqlite3
import unittest

from editorial_engagement_collect import Collection, Query, collect
from editorial_engagement_store import prepare, read_series


class EngagementCollectionTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        prepare(self.db)
        self.media = Query("media", "990", ("views",), "lifetime", published_at=70)
        self.account = Query("account", "101", ("views",), "day", "total_value")
        self.calls = []

    def collect(self, queries, get=None, slot=120):
        return collect(self.db, "101", queries=queries, authorized_media={"990"},
                       start=60, slot=slot, get=get or self.response)

    def response(self, path, params):
        self.calls.append((path, params))
        if path == "/990/insights":
            return {"data": [{"name": "views", "period": "lifetime",
                              "values": [{"value": 7}]}]}
        return {"data": [{"name": "views", "period": "day",
                          "total_value": {"value": 0}}]}

    def test_account_and_media_are_read_and_persisted(self):
        self.assertEqual(self.collect([self.media, self.account]),
                         Collection(2, 2, 0, 0, 2))
        self.assertEqual(self.calls, [
            ("/990/insights", {"metric": "views"}),
            ("/101/insights", {"metric": "views", "period": "day",
                              "since": "60", "until": "120",
                              "metric_type": "total_value"})])
        self.assertEqual(read_series(self.db, "101", "media", "990", "views",
                                     "lifetime", start=60, end=121), [(120, 7)])
        self.assertEqual(read_series(self.db, "101", "account", "101", "views",
                                     "day", start=60, end=121), [(120, 0)])

    def test_pre_launch_posts_never_fetched(self):
        old = Query("media", "990", ("views",), "lifetime", published_at=59)
        self.assertEqual(self.collect([old]), Collection(0, 0, 0, 1, 0))
        self.assertEqual(self.calls, [])

    def test_other_accounts_and_media_refused_before_transport(self):
        for invalid in (Query("account", "102", ("views",), "day"),
                        Query("media", "991", ("views",), "lifetime", published_at=70)):
            with self.assertRaises(ValueError):
                self.collect([self.media, invalid])
        self.assertEqual(self.calls, [])

    def test_partial_failure_keeps_last_good_result(self):
        self.collect([self.media])
        def partial(path, params):
            if path == "/990/insights":
                raise RuntimeError("data not suitable for logging")
            return self.response(path, params)
        self.assertEqual(self.collect([self.media, self.account], partial, slot=180),
                         Collection(2, 1, 1, 0, 1))
        self.assertEqual(read_series(self.db, "101", "media", "990", "views",
                                     "lifetime", start=60, end=181), [(120, 7)])

    def test_bio_clicks_only_use_explicit_breakdown_bucket(self):
        q = Query("media", "990", ("profile_activity",), "lifetime",
                  published_at=70, breakdown="action_type")
        def fetch(path, params):
            self.assertEqual(path, "/990/insights")
            self.assertEqual(params, {"metric": "profile_activity", "breakdown": "action_type"})
            return {"data": [{"name": "profile_activity", "period": "lifetime",
                    "values": [{"value": 9}],
                    "total_value": {"value": 9, "breakdowns": [
                        {"dimension_keys": ["action_type"], "results": [
                            {"dimension_values": ["email"], "value": 9},
                            {"dimension_values": ["BIO_LINK_CLICKED"], "value": 0}]}]}}]}
        self.assertEqual(self.collect([q], fetch).samples, 1)
        self.assertEqual(read_series(self.db, "101", "media", "990", "profile_links_taps",
                                     "lifetime", start=60, end=121), [(120, 0)])
        self.assertEqual(self.collect([q], lambda *_: {"data": [
            {"name": "profile_activity", "period": "lifetime",
             "total_value": {"value": 9}}]}, slot=180).samples, 0)

    def test_bio_clicks_record_positive_bucket_from_provider_example_shape(self):
        q = Query("media", "990", ("profile_activity",), "lifetime",
                  published_at=70, breakdown="action_type")
        result = {"data": [{"name": "profile_activity", "period": "lifetime",
                  "total_value": {"value": 5, "breakdowns": [
                      {"dimension_keys": ["action_type"], "results": [
                          {"dimension_values": ["bio_link_clicked"], "value": 2},
                          {"dimension_values": ["text"], "value": 3}]}]}}]}
        self.assertEqual(self.collect([q], lambda *_: result).samples, 1)
        self.assertEqual(read_series(self.db, "101", "media", "990", "profile_links_taps",
                                     "lifetime", start=60, end=121), [(120, 2)])

    def test_breakdown_rejected_before_transport_for_other_metrics(self):
        q = Query("media", "990", ("views",), "lifetime",
                  published_at=70, breakdown="action_type")
        with self.assertRaises(ValueError):
            self.collect([q])
        self.assertEqual(self.calls, [])

    def test_account_follower_split_uses_breakdown_without_since(self):
        q = Query("account", "101", ("views",), "day", "total_value",
                  window_days=7, breakdown="follower_type")
        def fetch(path, params):
            self.assertEqual(params, {"metric": "views", "period": "day",
                                      "metric_type": "total_value",
                                      "breakdown": "follower_type",
                                      "since": "60", "until": "120"})
            return {"data": [{"name": "views", "period": "day",
                    "total_value": {"value": 850, "breakdowns": [
                        {"dimension_keys": ["follower_type"], "results": [
                            {"dimension_values": ["FOLLOWER"], "value": 849},
                            {"dimension_values": ["NON_FOLLOWER"], "value": 1}]}]}}]}
        self.assertEqual(self.collect([q], fetch).samples, 2)
        self.assertEqual(read_series(self.db, "101", "account", "101", "views",
                                     "day", start=60, end=121,
                                     breakdown={"follow_type": "FOLLOWER"}), [(120, 849)])
        self.assertEqual(read_series(self.db, "101", "account", "101", "views",
                                     "day", start=60, end=121,
                                     breakdown={"follow_type": "NON_FOLLOWER"}), [(120, 1)])

    def test_demographics_use_lifetime_timeframe_and_no_range(self):
        q = Query("account", "101", ("engaged_audience_demographics",), "lifetime",
                  "total_value", breakdown="age", timeframe="this_month")
        def fetch(path, params):
            self.assertEqual(params, {"metric": "engaged_audience_demographics",
                                      "period": "lifetime",
                                      "metric_type": "total_value",
                                      "breakdown": "age", "timeframe": "this_month"})
            return {"data": [{"name": "engaged_audience_demographics",
                    "period": "lifetime",
                    "total_value": {"value": 100, "breakdowns": [
                        {"dimension_keys": ["age"], "results": [
                            {"dimension_values": ["25-34"], "value": 58},
                            {"dimension_values": ["35-44"], "value": 24}]}]}}]}
        self.assertEqual(self.collect([q], fetch).samples, 2)
        self.assertEqual(read_series(self.db, "101", "account", "101",
                                     "engaged_audience_demographics", "lifetime",
                                     start=60, end=121, breakdown={"age": "25-34"}),
                         [(120, 58)])

    def test_media_follower_split_and_demographics_are_refused(self):
        for invalid in (
                Query("media", "990", ("views",), "lifetime", published_at=70,
                      breakdown="follower_type"),
                Query("account", "101", ("views",), "lifetime", "total_value",
                      breakdown="age", timeframe="this_month"),
                Query("account", "101", ("engaged_audience_demographics",), "lifetime",
                      "total_value", breakdown="age", timeframe="last_year"),
                Query("account", "101", ("engaged_audience_demographics",), "lifetime",
                      "total_value", breakdown="age", timeframe="this_month",
                      window_days=7)):
            with self.assertRaises(ValueError):
                self.collect([invalid])
        self.assertEqual(self.calls, [])
