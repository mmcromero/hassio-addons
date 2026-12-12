import unittest

from editorial_engagement_compute import (
    engagement_rate, first_hour_buckets, quick_reads, shares, total_interactions)


class ComputeTests(unittest.TestCase):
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
