import sqlite3
import unittest

from editorial_engagement_store import (
    Snapshot, prepare, read_latest_breakdowns, read_series, write_snapshots)


class EngagementStoreTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        prepare(self.db)
        prepare(self.db)

    def add(self, account="101", *, at=10, value=0, kind="media",
            entity="777", period="lifetime", **dimensions):
        write_snapshots(self.db, account, [
            Snapshot(kind, entity, "views", period, at, value, dimensions),
        ])

    def series(self, account="101", *, start=0, end=20, limit=500,
               kind="media", entity="777", period="lifetime", **dimensions):
        return read_series(self.db, account, kind, entity, "views", period,
                           start=start, end=end, limit=limit, breakdown=dimensions)

    def test_retry_upserts_and_absence_is_not_zero(self):
        self.assertEqual(self.series(), [])
        self.add()
        self.add()
        self.assertEqual(self.series(), [(10, 0)])
        self.add(value=9)
        self.assertEqual(self.series(), [(10, 9)])

    def test_tenants_and_scopes_are_separate(self):
        self.add(value=2)
        self.add("102", value=3)
        self.add(kind="account", entity="101", value=4)
        self.assertEqual(self.series(), [(10, 2)])
        self.assertEqual(self.series("102"), [(10, 3)])
        self.assertEqual(self.series(kind="account", entity="101"), [(10, 4)])
        with self.assertRaises(ValueError):
            self.add(kind="account", entity="102")

    def test_breakdowns_and_periods_never_mix(self):
        self.add(value=2)
        self.add(value=6, source="FEED", follow_type="FOLLOWER")
        self.add(value=7, follow_type="FOLLOWER", source="FEED")
        self.add(value=8, period="day")
        self.assertEqual(self.series(), [(10, 2)])
        self.assertEqual(self.series(follow_type="FOLLOWER", source="FEED"), [(10, 7)])
        self.assertEqual(self.series(period="day"), [(10, 8)])

    def test_range_and_latest_points_in_chronological_order(self):
        for at in (1, 2, 3, 4, 10):
            self.add(at=at, value=at)
        self.assertEqual(self.series(start=2, end=10, limit=2), [(3, 3), (4, 4)])
        with self.assertRaises(ValueError):
            self.series(start=10, end=10)

    def test_rejects_non_numeric_invalid_date_and_unknown_dimension(self):
        for bad in (None, True, "8", float("nan"), float("inf"), 2**70):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.add(value=bad)
        with self.assertRaises(ValueError):
            self.add(email="private@example.com")
        with self.assertRaises(ValueError):
            self.add(at=-1)
        self.assertEqual(self.series(), [])

    def test_validates_complete_batch_before_writing(self):
        with self.assertRaises(ValueError):
            write_snapshots(self.db, "101", [
                Snapshot("media", "777", "views", "lifetime", 10, 1),
                Snapshot("media", "777", "views", "lifetime", 20, None),
            ])
        self.assertEqual(self.series(), [])

    def test_latest_breakdowns_use_only_the_newest_slot(self):
        write_snapshots(self.db, "101", [
            Snapshot("account", "101", "engaged_audience_demographics", "lifetime",
                     10, 40, {"age": "25-34"}),
            Snapshot("account", "101", "engaged_audience_demographics", "lifetime",
                     10, 20, {"age": "35-44"}),
            Snapshot("account", "101", "engaged_audience_demographics", "lifetime",
                     12, 58, {"age": "25-34"}),
            Snapshot("account", "101", "engaged_audience_demographics", "lifetime",
                     12, 24, {"age": "35-44"}),
        ])
        self.assertEqual(read_latest_breakdowns(
            self.db, "101", "account", "101", "engaged_audience_demographics",
            "lifetime", "age", start=0, end=20),
            {"25-34": 58, "35-44": 24})
        self.assertEqual(read_latest_breakdowns(
            self.db, "101", "account", "101", "engaged_audience_demographics",
            "lifetime", "gender", start=0, end=20), {})
        with self.assertRaises(ValueError):
            read_latest_breakdowns(self.db, "101", "account", "101",
                                   "engaged_audience_demographics", "lifetime",
                                   "email", start=0, end=20)


if __name__ == "__main__":
    unittest.main()
