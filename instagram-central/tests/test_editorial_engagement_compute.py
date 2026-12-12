import unittest

from editorial_engagement_compute import (
    delta_pct, engagement_rate, first_hour_buckets, latest_in_window,
    lifetime_gain, quick_reads, ranked_shares, shares, total_interactions,
    window_sum)


class ComputeTests(unittest.TestCase):
    def test_window_sum_counts_days_and_refuses_an_empty_window(self):
        self.assertEqual(window_sum([(100, 10), (200, 20), (300, 30)], 150, 350),
                         (50, 2))
        self.assertEqual(window_sum([(100, 10)], 200, 300), (None, 0))
        self.assertEqual(window_sum([], 0, 10), (None, 0))

    def test_latest_in_window_takes_the_last_sample_inside(self):
        self.assertEqual(latest_in_window([(100, 7), (200, 8), (300, 9)], 150, 250), 8)
        self.assertIsNone(latest_in_window([(100, 7)], 200, 300))

    def test_delta_pct_needs_a_nonzero_previous(self):
        self.assertAlmostEqual(delta_pct(150, 100), 50.0)
        self.assertAlmostEqual(delta_pct(50, 100), -50.0)
        self.assertIsNone(delta_pct(50, 0))
        self.assertIsNone(delta_pct(50, None))
        self.assertIsNone(delta_pct(None, 100))

    def test_lifetime_gain_uses_the_sample_before_the_window(self):
        series = [(100, 10), (200, 40), (300, 90), (400, 120)]
        self.assertEqual(lifetime_gain(series, 250, 500, 50), (80, 250))

    def test_lifetime_gain_starts_at_zero_for_media_published_inside(self):
        series = [(300, 25), (400, 60)]
        self.assertEqual(lifetime_gain(series, 100, 500, 280), (60, 280))

    def test_lifetime_gain_declares_a_shorter_span_without_baseline(self):
        series = [(300, 25), (400, 60)]
        self.assertEqual(lifetime_gain(series, 100, 500, 50), (35, 300))
        self.assertIsNone(lifetime_gain(series, 500, 600, 50))

    def test_ranked_shares_sort_and_declare_the_known_base(self):
        rows, base = ranked_shares({"A": 30, "B": 10, "C": 0})
        self.assertEqual(base, 40)
        self.assertEqual([row[0] for row in rows], ["A", "B", "C"])
        self.assertAlmostEqual(rows[0][2], 75.0)
        self.assertEqual(ranked_shares({}), ([], None))

    def test_total_sums_parts_and_refuses_a_missing_part(self):
        parts = {"likes": 17, "comments": 0, "shares": 1, "saved": 1, "reposts": 0}
        self.assertEqual(total_interactions(parts), 19)
        self.assertIsNone(total_interactions({**parts, "shares": None}))
        self.assertIsNone(total_interactions({**parts, "likes": True}))

    def test_engagement_rate_needs_reach(self):
        self.assertAlmostEqual(engagement_rate(19, 850), 2.235294117647059, places=6)
        self.assertIsNone(engagement_rate(19, 0))
        self.assertIsNone(engagement_rate(19, None))
        self.assertIsNone(engagement_rate(None, 850))

    def test_first_hour_buckets_use_deltas_of_lifetime_samples(self):
        # Prototype snapshot: 318 / 256 / 165 / 111 views per quarter.
        published = 1000
        series = [(1000, 0), (1900, 318), (2800, 574), (3700, 739), (4600, 850)]
        self.assertEqual(first_hour_buckets(series, published), [318, 256, 165, 111])
        # A quarter with no sample at or before its end stays unknown.
        self.assertEqual(first_hour_buckets([(1000, 0), (1900, 318)], published),
                         [318, None, None, None])
        self.assertEqual(first_hour_buckets([], published), [None, None, None, None])

    def test_first_hour_bucket_without_opening_sample_is_unknown(self):
        # First sample inside the second quarter: the views gained before
        # it cannot be split from the first quarter.
        self.assertEqual(first_hour_buckets([(2500, 500)], 1000),
                         [None, None, None, None])

    def test_shares_declare_the_known_base_and_never_rescale(self):
        # Prototype inconsistency: Feed 627 + Perfil 3 = 630, not 850.
        # The base is 630; the 220 unexplained views are not rescaled in.
        result, base = shares([627, 3])
        self.assertEqual(base, 630)
        self.assertAlmostEqual(result[0][1], 99.52380952380953, places=6)
        self.assertAlmostEqual(result[1][1], 0.47619047619047616, places=6)
        result, base = shares([627, None])
        self.assertEqual(base, 627)
        self.assertEqual(result[1], (None, None))

    def test_quick_reads_come_from_real_numbers_only(self):
        readings = quick_reads(
            follower_share={"followers": 849, "non_followers": 1},
            first_hour={"buckets": [318, 256, 165, 111]},
            top_age={"bucket": "25-34", "share": 58.3})
        self.assertEqual(readings[0]["title"], "Ainda é a base")
        self.assertIn("99,9%", readings[0]["text"])
        self.assertEqual(readings[1]["title"], "A primeira hora manda")
        self.assertIn("37,4%", readings[1]["text"])
        self.assertEqual(readings[2]["title"], "Quem engaja tem 25-34 anos")
        self.assertIn("58,3%", readings[2]["text"])
        self.assertEqual(quick_reads(follower_share=None, first_hour=None,
                                     top_age=None), [None, None, None])

    def test_quick_reads_post_scope_names_the_post(self):
        readings = quick_reads(
            follower_share={"followers": 629, "non_followers": 50},
            first_hour={"buckets": [157, 186, 163, 87]},
            top_age={"bucket": "25-34", "share": 59.6}, scope="post")
        self.assertEqual(readings[0]["title"], "Ainda é a base")
        self.assertIn("deste post", readings[0]["text"])
        self.assertEqual(readings[2]["title"], "Quem viu tem 25-34 anos")
        self.assertIn("de quem viu este post", readings[2]["text"])


if __name__ == "__main__":
    unittest.main()
