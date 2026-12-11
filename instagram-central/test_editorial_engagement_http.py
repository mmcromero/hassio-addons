from email.message import Message
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from editorial_engagement_http import handle

POST = "a" * 32


class EngagementHTTPTests(TestCase):
    def setUp(self):
        self.handler = Mock()
        self.handler.headers = Message()
        self.handler.request_configuration.return_value = {"instagram_account_id": "123"}
        self.handler.request_business.return_value = "business"
        self.handler.central_origin.return_value = True
        self.runtime = Mock(start=40)
        self.runtime.status.return_value = {"state": "ready", "lastSuccessfulCheck": 80}
        self.runtime.series.side_effect = lambda *args, **kw: [(75, 0)] if args[3] == "reach" else []
        self.runtime.request.return_value = "queued"

    def run_method(self, method, query="", auth=True):
        handle(self.handler, method, SimpleNamespace(query=query),
               self.runtime, lambda *_: auth, wall=lambda: 100)
        return self.handler.respond.call_args.args

    def set_body(self, body):
        self.handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        self.handler.headers["Content-Length"] = str(len(body))
        self.handler.rfile = BytesIO(body)

    def test_cached_get_distinguishes_zero_from_absent_and_never_queues(self):
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            status, payload = self.run_method("GET", "post=" + POST)
        self.assertEqual(status, 200)
        self.assertEqual(payload["metrics"]["reach"], {"available": True, "series": [(75, 0)]})
        self.assertEqual(payload["metrics"]["views"], {"available": False, "series": []})
        self.runtime.request.assert_not_called()
        self.runtime.status.assert_called_once_with("business", "123", POST)

    def test_rejects_unauthenticated_origin_and_nonlocal_post(self):
        self.assertEqual(self.run_method("GET", auth=False)[0], 403)
        self.handler.central_origin.return_value = False
        self.assertEqual(self.run_method("GET")[0], 403)
        self.handler.central_origin.return_value = True
        self.assertEqual(self.run_method("GET", "post=101")[0], 400)
        self.assertEqual(self.run_method("GET", "account=other")[0], 400)
        self.runtime.status.assert_not_called()

    def test_post_needs_csrf_and_passes_selected_post_to_runtime(self):
        self.set_body(("post="+POST+"&reason=manual&csrf=invalid").encode())
        with patch("panel_login.admin_csrf_valid", return_value=False):
            self.assertEqual(self.run_method("POST")[0], 403)
        self.runtime.request.assert_not_called()
        self.handler.headers = Message()
        self.set_body(("post="+POST+"&reason=manual&csrf=valid").encode())
        with patch("panel_login.admin_csrf_valid", return_value=True):
            self.assertEqual(self.run_method("POST"), (202, {"request": "queued"}))
        self.handler.central_origin.assert_called_with({"instagram_account_id": "123"}, write=True)
        self.runtime.request.assert_called_once_with("business", "123", POST, reason="manual")

    def test_duplicate_fields_do_not_reach_runtime(self):
        self.set_body(b"csrf=A&csrf=B&reason=manual")
        self.assertEqual(self.run_method("POST")[0], 400)
        self.runtime.request.assert_not_called()

    def test_account_total_window_is_explicit_and_never_attached_to_media(self):
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, account = self.run_method("GET")
            _, media = self.run_method("GET", "post=" + POST)
        for name in ("views", "total_interactions", "profile_links_taps"):
            self.assertEqual(account["metrics"][name]["windowDays"], 7)
        self.assertNotIn("windowDays", account["metrics"]["reach"])
        self.assertNotIn("windowDays", media["metrics"]["views"])

    def test_viewers_card_reads_reach_and_post_accounts_engaged_stays_empty(self):
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, media = self.run_method("GET", "post=" + POST)
        self.assertEqual(media["metrics"]["viewers"],
                         {"available": True, "series": [(75, 0)],
                          "note": "Contas únicas que viram (estimado) — no app "
                                  "do Instagram aparece como Espectadores."})
        self.assertEqual(media["metrics"]["accounts_engaged"]["available"], False)
        self.assertIn("não entrega contas engajadas por post",
                      media["metrics"]["accounts_engaged"]["note"])

    def test_post_sections_carry_card_totals_and_honest_gaps(self):
        self.runtime.selected_post.return_value = SimpleNamespace(
            label="Porta Beck", format="carousel", published_at=70,
            permalink="https://www.instagram.com/p/DgyIALVDDwC/")
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, media = self.run_method("GET", "post=" + POST)
        self.assertEqual([p["name"] for p in media["post"]["products"]],
                         ["Bender", "Cartucho 12", "Disco Voador", "Homer Capeta",
                          "Caneta Posca"])
        self.assertEqual(media["post"]["products"][1]["note"],
                         "cartucho de espingarda calibre 12")
        self.assertEqual(media["post"]["permalink"],
                         "https://www.instagram.com/p/DgyIALVDDwC/")
        self.assertEqual(media["totals"],
                         {"totalInteractions": None, "engagementRate": None})
        self.assertEqual(media["firstHour"]["buckets"], [None, None, None, None])
        for section in ("followers", "source", "demographics"):
            self.assertFalse(media[section]["available"])
            self.assertIn("API da Meta", media[section]["reason"])
        self.assertEqual(media["readings"], [None, None, None])

    def test_post_totals_sum_parts_and_first_hour_uses_stored_samples(self):
        self.runtime.selected_post.return_value = SimpleNamespace(
            label="Porta Beck", format="carousel", published_at=70,
            permalink="https://www.instagram.com/p/DgyIALVDDwC/")
        def series(*args, **kw):
            if args[3] == "reach":
                return [(75, 850)]
            if args[3] == "views" and args[4] == "lifetime" and kw.get("start") == 70:
                return [(70, 0), (970, 318), (1870, 574), (2770, 739), (3670, 850)]
            return {"likes": [(75, 17)], "comments": [(75, 0)], "shares": [(75, 1)],
                    "saved": [(75, 1)], "reposts": [(75, 0)]}.get(args[3], [])
        self.runtime.series.side_effect = series
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, media = self.run_method("GET", "post=" + POST)
        self.assertEqual(media["totals"]["totalInteractions"], 19)
        self.assertAlmostEqual(media["totals"]["engagementRate"], 19 / 850 * 100)
        self.assertEqual(media["firstHour"]["buckets"], [318, 256, 165, 111])
        self.assertEqual(media["readings"][1]["title"], "A primeira hora manda")

    def test_account_sections_carry_follower_split_and_demographics(self):
        def series(*args, **kw):
            if kw.get("breakdown") == {"follow_type": "FOLLOWER"}:
                return [(75, 849)]
            if kw.get("breakdown") == {"follow_type": "NON_FOLLOWER"}:
                return [(75, 1)]
            return [(75, 0)] if args[3] == "reach" else []
        self.runtime.series.side_effect = series
        self.runtime.breakdowns.side_effect = lambda *a, **k: {
            "age": {"25-34": 58, "35-44": 24, "18-24": 14},
            "gender": {"M": 69, "F": 31},
            "country": {"BR": 97, "ES": 1},
        }[a[5]]
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, account = self.run_method("GET")
        self.assertEqual(account["followers"],
                         {"available": True, "followers": 849, "nonFollowers": 1,
                          "base": 850, "reason": None})
        self.assertTrue(account["demographics"]["available"])
        self.assertEqual(account["demographics"]["age"]["25-34"], 58)
        self.assertEqual(account["demographics"]["source"], "engaged_audience")
        self.assertEqual(account["readings"][0]["title"], "Ainda é a base")
        self.assertEqual(account["readings"][2]["title"], "Quem engaja tem 25-34 anos")
        self.assertEqual(account["metrics"]["accounts_engaged"]["windowDays"], 7)
