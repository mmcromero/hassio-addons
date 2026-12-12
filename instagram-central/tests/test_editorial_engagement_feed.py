import io
import json
import os
import sqlite3
import tempfile
import unittest

from editorial_engagement_feed import (
    prepare_feed, read_feed, validate_feed, write_feed)
from editorial_engagement_http import (
    _overlay_fed_metrics, _post_sections, handle_feed)

ACCOUNT = "17841454345931235"
REMOTE = "18113584300897831"
FED_AT = 1765560000


def full_payload():
    """Today's real Capas numbers, as fed by Clit via instagram-cli."""
    return {
        "version": 1, "remote_id": REMOTE,
        "metrics": {"viewers": 279, "accounts_engaged": 13, "views": 679,
                    "likes": 11, "comments": 3, "shares": 2, "saved": 2,
                    "reposts": 3, "follows": 0, "profile_visits": 6,
                    "profile_activity": 7},
        "first_hour": [157, 186, 163, 87],
        "breakdowns": {
            "follower_type": {"unit": "count",
                              "values": {"FOLLOWER": 629, "NON_FOLLOWER": 50}},
            "source": {"unit": "count",
                       "values": {"feed": 613, "stories": 50, "profile": 10}},
            "age": {"unit": "percent",
                    "values": {"25-34": 59.6, "35-44": 23.5,
                               "18-24": 14.0, "45-54": 2.9}},
            "gender": {"unit": "percent", "values": {"M": 73.9, "F": 26.1}},
            "country": {"unit": "percent",
                        "values": {"BR": 98.2, "ES": 0.6, "DE": 0.6,
                                   "PT": 0.5, "CO": 0.1}},
        },
    }


class FeedValidationTests(unittest.TestCase):
    def test_valid_full_payload_passes_through(self):
        clean = validate_feed(full_payload())
        self.assertEqual(clean["remote_id"], REMOTE)
        self.assertEqual(clean["metrics"]["viewers"], 279)
        self.assertEqual(clean["first_hour"], [157, 186, 163, 87])
        self.assertEqual(clean["breakdowns"]["age"]["values"]["25-34"], 59.6)

    def test_rejects_bad_version_id_and_empty(self):
        bad = full_payload()
        bad["version"] = 2
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["remote_id"] = "abc"
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["surprise"] = 1
        self.assertRaises(ValueError, validate_feed, bad)
        self.assertRaises(ValueError, validate_feed,
                          {"version": 1, "remote_id": REMOTE})

    def test_rejects_negative_unknown_and_bad_sums(self):
        bad = full_payload()
        bad["metrics"]["likes"] = -1
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["metrics"]["invented"] = 5
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["metrics"]["likes"] = True
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["first_hour"] = [1, 2, 3]
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["first_hour"] = [None, None, None, None]
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["breakdowns"]["age"]["values"]["25-34"] = 90.0
        self.assertRaises(ValueError, validate_feed, bad)
        bad = full_payload()
        bad["breakdowns"]["country"]["values"]["BRA"] = 1.0
        self.assertRaises(ValueError, validate_feed, bad)


class FeedStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        prepare_feed(self.db)

    def tearDown(self):
        self.db.close()

    def test_round_trip_and_upsert(self):
        self.assertIsNone(read_feed(self.db, ACCOUNT, REMOTE))
        write_feed(self.db, ACCOUNT, REMOTE, full_payload(), FED_AT)
        found = read_feed(self.db, ACCOUNT, REMOTE)
        self.assertIsNotNone(found)
        payload, fed_at, fed_by = found
        self.assertEqual(payload["metrics"]["views"], 679)
        self.assertEqual(fed_at, FED_AT)
        self.assertEqual(fed_by, "clit")
        newer = full_payload()
        newer["metrics"]["views"] = 700
        write_feed(self.db, ACCOUNT, REMOTE, newer, FED_AT + 60)
        payload, fed_at, _ = read_feed(self.db, ACCOUNT, REMOTE)
        self.assertEqual(payload["metrics"]["views"], 700)
        self.assertEqual(fed_at, FED_AT + 60)

    def test_mismatched_remote_is_refused(self):
        self.assertRaises(ValueError, write_feed, self.db, ACCOUNT, "999",
                          full_payload(), FED_AT)


class FeedMergeTests(unittest.TestCase):
    def test_fed_fills_gaps_and_live_wins(self):
        metrics = {
            "viewers": {"available": False, "series": []},
            "likes": {"available": True, "series": [[1000, 11]]},
        }
        _overlay_fed_metrics(metrics, {"metrics": {"viewers": 279, "likes": 99}},
                             FED_AT)
        self.assertTrue(metrics["viewers"]["available"])
        self.assertEqual(metrics["viewers"]["series"], [[FED_AT, 279]])
        self.assertEqual(metrics["viewers"]["source"], "clit")
        self.assertEqual(metrics["viewers"]["fedAt"], FED_AT)
        self.assertEqual(metrics["likes"]["series"], [[1000, 11]])
        self.assertEqual(metrics["likes"]["source"], "live")

    def test_post_sections_use_fed_where_api_cannot(self):
        class Info:
            published_at = 1000
            label = "Capas"
            format = "carousel"
            permalink = "https://www.instagram.com/p/Dg0s1skCbp0/"

        class Runtime:
            def selected_post(self, business, account, post):
                return Info()

            def series(self, business, account, post, name, window,
                       start, end):
                return []

        metrics = {
            "likes": {"available": True, "series": [[1000, 11]]},
            "comments": {"available": True, "series": [[1000, 3]]},
            "shares": {"available": True, "series": [[1000, 2]]},
            "saved": {"available": True, "series": [[1000, 2]]},
            "reposts": {"available": True, "series": [[1000, 3]]},
            "reach": {"available": True, "series": [[1000, 679]]},
        }
        fed = validate_feed(full_payload())
        sections = _post_sections(Runtime(), "umdoislab", ACCOUNT,
                                  "a" * 32, metrics, fed=fed, fed_at=FED_AT)
        self.assertEqual(sections["totals"]["totalInteractions"], 21)
        self.assertEqual(sections["firstHour"]["buckets"], [157, 186, 163, 87])
        self.assertEqual(sections["firstHour"]["source"], "clit")
        self.assertEqual(sections["firstHour"]["fedAt"], FED_AT)
        followers = sections["followers"]
        self.assertTrue(followers["available"])
        self.assertEqual((followers["followers"], followers["nonFollowers"],
                          followers["base"]), (629, 50, 679))
        self.assertEqual(followers["source"], "clit")
        source = sections["source"]
        self.assertTrue(source["available"])
        self.assertEqual(source["values"]["feed"], 613)
        self.assertEqual(source["base"], 673)
        demo = sections["demographics"]
        self.assertTrue(demo["available"])
        self.assertEqual(demo["origin"], "post")
        # A unidade "percent" do feed chega à renderização: é ela que faz o
        # frontend usar 100 como denominador das barras de idade/país.
        self.assertEqual(demo["unit"], "percent")
        self.assertEqual(demo["age"]["25-34"], 59.6)
        self.assertEqual(demo["gender"]["M"], 73.9)
        self.assertEqual(demo["country"]["BR"], 98.2)
        readings = sections["readings"]
        self.assertEqual(readings[0]["title"], "Ainda é a base")
        self.assertIn("deste post", readings[0]["text"])
        self.assertEqual(readings[2]["title"], "Quem viu tem 25-34 anos")


class _Post:
    def __init__(self, remote_id):
        self.remote_id = remote_id


class _Handler:
    def __init__(self, key, body, content_type="application/json"):
        self.headers = {"X-API-Key": key, "Content-Type": content_type,
                        "Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)
        self.responses = []

    def request_configuration(self):
        return {"instagram_account_id": ACCOUNT}

    def request_business(self):
        return "umdoislab"

    def respond(self, status, payload):
        self.responses.append((status, payload))
        return status, payload


class _Runtime:
    def __init__(self, path, remotes):
        self._path = path
        self._remotes = remotes

    def choices(self, business, account):
        return [_Post(remote) for remote in self._remotes]

    def open_db(self):
        return sqlite3.connect(self._path)


class FeedEndpointTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp()
        os.close(handle)
        self.addCleanup(os.unlink, self.path)
        self.key = "k" * 32
        self.settings = lambda: {"insights_feed_api_key": self.key}

    def _call(self, key, payload, remotes=(REMOTE,), settings=None):
        body = json.dumps(payload).encode("utf-8")
        handler = _Handler(key, body)
        runtime = _Runtime(self.path, remotes)
        handle_feed(handler, None, runtime, settings or self.settings,
                    wall=lambda: FED_AT)
        return handler.responses[-1]

    def test_accepts_valid_feed_for_a_published_post(self):
        status, payload = self._call(self.key, full_payload())
        self.assertEqual(status, 200)
        self.assertEqual(payload["remote_id"], REMOTE)
        self.assertEqual(payload["fed_at"], FED_AT)
        with sqlite3.connect(self.path) as db:
            found = read_feed(db, ACCOUNT, REMOTE)
        self.assertEqual(found[0]["metrics"]["views"], 679)

    def test_rejects_wrong_key_missing_key_and_unknown_post(self):
        self.assertEqual(self._call("k" * 31, full_payload())[0], 403)
        self.assertEqual(
            self._call(self.key, full_payload(), settings=lambda: {})[0], 403)
        self.assertEqual(
            self._call(self.key, full_payload(), remotes=("999",))[0], 404)

    def test_rejects_bad_payload(self):
        bad = full_payload()
        bad["metrics"]["likes"] = -1
        self.assertEqual(self._call(self.key, bad)[0], 400)


if __name__ == "__main__":
    unittest.main()
