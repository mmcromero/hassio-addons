import unittest

from editorial_engagement_normalize import InsightsResponseError, normalize


class InsightsNormalizeTest(unittest.TestCase):
    def call(self, *items, requested=(("views", "day"),), scope="account",
             breakdown=None):
        return normalize({"data": list(items)}, scope=scope, entity_id="123",
                         requested=requested, sampled_at=120, not_before=30,
                         breakdown=breakdown)

    def test_numeric_total_zero_is_preserved(self):
        result = self.call({"name": "views", "period": "day",
                            "total_value": {"value": 0}})
        self.assertEqual([(x.reference_at, x.value) for x in result], [(120, 0)])

    def test_time_series_requires_offset_and_respects_start(self):
        item = {"name": "views", "period": "day", "values": [
            {"end_time": "1970-01-01T00:00:29Z", "value": 99},
            {"end_time": "1969-12-31T21:01:00-03:00", "value": 12},
            {"end_time": "1970-01-01T00:01:25", "value": 99},
            {"end_time": "1970-01-01T00:02:01Z", "value": 99},
            {"value": 99},
        ]}
        result = self.call(item)
        self.assertEqual([(x.reference_at, x.value) for x in result], [(60, 12)])

    def test_lifetime_without_time_uses_collection_slot(self):
        item = {"name": "views", "period": "lifetime", "values": [{"value": 8}]}
        result = self.call(item, requested=(("views", "lifetime"),), scope="media")
        self.assertEqual([(x.scope, x.reference_at, x.value) for x in result],
                         [("media", 120, 8)])

    def test_missing_unrequested_and_nested_values_are_not_counts(self):
        items = [{"name": "visits", "period": "day", "total_value": {"value": 5}},
                 {"name": "views", "period": "day",
                  "total_value": {"value": {"FEED": 9}}},
                 {"name": "views", "period": "day", "total_value": {"value": True}}]
        self.assertEqual(self.call(*items), [])

    def test_conflicting_response_refused(self):
        first = {"name": "views", "period": "day", "total_value": {"value": 1}}
        self.assertEqual(len(self.call(first, first)), 1)
        with self.assertRaises(InsightsResponseError):
            self.call(first, {**first, "total_value": {"value": 2}})

    def test_error_response_is_not_empty_success(self):
        with self.assertRaises(InsightsResponseError):
            normalize({"error": {"message": "sensitive"}, "data": []},
                      scope="account", entity_id="123", requested=(),
                      sampled_at=120, not_before=30)

    def test_account_breakdown_buckets_are_stored_per_bucket(self):
        item = {"name": "views", "period": "day",
                "total_value": {"value": 850, "breakdowns": [
                    {"dimension_keys": ["follower_type"], "results": [
                        {"dimension_values": ["FOLLOWER"], "value": 849},
                        {"dimension_values": ["NON_FOLLOWER"], "value": 1}]}]}}
        result = self.call(item, breakdown="follower_type")
        self.assertEqual(sorted(((tuple(sorted(x.breakdown.items())), x.value)
                                 for x in result)),
                         [((("follow_type", "FOLLOWER"),), 849),
                          ((("follow_type", "NON_FOLLOWER"),), 1)])

    def test_demographic_breakdown_buckets_are_stored(self):
        item = {"name": "engaged_audience_demographics", "period": "lifetime",
                "total_value": {"value": 100, "breakdowns": [
                    {"dimension_keys": ["age"], "results": [
                        {"dimension_values": ["25-34"], "value": 58}]}]}}
        result = self.call(item,
                           requested=(("engaged_audience_demographics", "lifetime"),),
                           breakdown="age")
        self.assertEqual([(x.breakdown, x.value) for x in result],
                         [({"age": "25-34"}, 58)])

    def test_unknown_breakdown_dimension_is_refused(self):
        item = {"name": "views", "period": "day",
                "total_value": {"value": 1, "breakdowns": []}}
        with self.assertRaises(ValueError):
            self.call(item, breakdown="source")
        with self.assertRaises(ValueError):
            self.call(item, breakdown="follower_type", scope="media")
