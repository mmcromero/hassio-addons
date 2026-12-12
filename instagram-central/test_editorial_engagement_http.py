from email.message import Message
from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from editorial_engagement_http import handle
from editorial_engagement_targets import Published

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

    def run_method(self, method, query="", auth=True, wall=100):
        handle(self.handler, method, SimpleNamespace(query=query),
               self.runtime, lambda *_: auth, wall=lambda: wall)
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
            "city": {"São Paulo": 26, "Rio de Janeiro": 4},
        }[a[5]]
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, account = self.run_method("GET")
        self.assertEqual(account["followers"],
                         {"available": True, "followers": 849, "nonFollowers": 1,
                          "base": 850, "reason": None})
        self.assertTrue(account["demographics"]["available"])
        self.assertEqual(account["demographics"]["age"]["25-34"], 58)
        self.assertEqual(account["demographics"]["city"]["São Paulo"], 26)
        self.assertEqual(account["demographics"]["source"], "engaged_audience")
        self.assertEqual(account["readings"][0]["title"], "Ainda é a base")
        self.assertEqual(account["readings"][2]["title"], "Quem engaja tem 25-34 anos")
        self.assertEqual(account["metrics"]["accounts_engaged"]["windowDays"], 7)
        self.assertTrue(account["audience"]["available"])
        self.assertEqual(account["audience"]["city"]["São Paulo"], 26)
        self.assertEqual(account["audience"]["source"], "followers")
        self.assertFalse(account["bestTime"]["available"])
        self.assertIn("não entrega seguidores online",
                      account["bestTime"]["reason"])
        self.assertFalse(account["retomada"]["available"])
        self.assertIn("workspace", account["retomada"]["reason"])
        self.assertIn("API da Meta", account["footer"]["text"])

    def test_account_view_follows_the_static_panel_order_with_live_data(self):
        wall = 10000000
        self.runtime.start = 8000000
        self.handler.request_configuration.return_value = {
            "instagram_account_id": "123",
            "instagram_expected_username": "umdoislab",
            "account_display_name": "UmDoisLab",
        }
        self.runtime.choices.return_value = (
            Published("a"*32, "111", "carousel", 7000000, "Capas",
                      "https://www.instagram.com/p/ABC/"),
            Published("b"*32, "222", "story", 8100000, "Story Quem Somos", None),
        )
        self.runtime.breakdowns.side_effect = lambda *a, **k: {
            "age": {"25-34": 58, "35-44": 24},
            "gender": {"M": 69, "F": 31},
            "country": {"BR": 97, "ES": 1},
            "city": {"São Paulo": 26, "Rio de Janeiro": 4},
        }[a[5]]

        def series(*args, **kw):
            if kw.get("breakdown") == {"follow_type": "FOLLOWER"}:
                return [(9900000, 600)]
            if kw.get("breakdown") == {"follow_type": "NON_FOLLOWER"}:
                return [(9900000, 400)]
            post_id, metric = args[2], args[3]
            if post_id is None:
                return {
                    "reach": [(5300000, 100), (5400000, 100), (7700000, 150),
                              (7800000, 150), (9900000, 120)],
                    "views": [(7000000, 400), (9900000, 500)],
                    "total_interactions": [(7000000, 60), (9900000, 90)],
                    "profile_views": [(5300000, 50), (7700000, 40),
                                      (7800000, 40)],
                }.get(metric, [])
            if post_id == "a" * 32:
                return {
                    "views": [(7100000, 100), (8500000, 400), (9900000, 1000)],
                    "likes": [(7100000, 5), (9900000, 20)],
                    "comments": [(7100000, 1), (9900000, 3)],
                    "shares": [(7100000, 1), (9900000, 4)],
                    "saved": [(7100000, 0), (9900000, 2)],
                    "reposts": [(7100000, 0), (9900000, 1)],
                    "profile_visits": [(9900000, 17)],
                    "profile_links_taps": [(9900000, 5)],
                }.get(metric, [])
            if post_id == "b" * 32:
                return {
                    "views": [(8200000, 50), (9900000, 300)],
                    "shares": [(9900000, 5)],
                    "reposts": [(9900000, 2)],
                }.get(metric, [])
            return []
        self.runtime.series.side_effect = series
        with patch("panel_login.admin_csrf_token", return_value="test-csrf"):
            _, account = self.run_method("GET", wall=wall)

        self.assertEqual(account["header"]["handle"], "@umdoislab")
        self.assertEqual(account["header"]["displayName"], "UmDoisLab")
        self.assertEqual(account["header"]["website"], "https://umdoislab.com.br")
        self.assertIsNone(account["header"]["followers"])
        self.assertIsNone(account["header"]["bio"])
        kpis = {kpi["key"]: kpi for kpi in account["kpis"]}
        self.assertEqual([kpi["key"] for kpi in account["kpis"]],
                         ["followers", "views", "viewers", "interactions",
                          "profileViews", "netFollowers"])
        self.assertIsNone(kpis["followers"]["value"])
        self.assertIn("não é uma métrica de Insights", kpis["followers"]["note"])
        self.assertEqual(kpis["views"]["value"], 500)
        self.assertAlmostEqual(kpis["views"]["delta"], 25.0)
        self.assertEqual(kpis["views"]["windowDays"], 7)
        self.assertEqual(kpis["viewers"]["value"], 420)
        self.assertAlmostEqual(kpis["viewers"]["delta"], 110.0)
        self.assertIn("Parcial: 3 de 28 dias", kpis["viewers"]["note"])
        self.assertEqual(kpis["interactions"]["value"], 90)
        self.assertAlmostEqual(kpis["interactions"]["delta"], 50.0)
        self.assertEqual(kpis["profileViews"]["value"], 80)
        self.assertAlmostEqual(kpis["profileViews"]["delta"], 60.0)
        self.assertIsNone(kpis["netFollowers"]["value"])

        rows = {row["key"]: row for row in account["comparison"]["rows"]}
        self.assertEqual(rows["views"]["current"], 500)
        self.assertEqual(rows["views"]["previous"], 400)
        self.assertEqual(rows["viewers"]["current"], 420)
        self.assertEqual(rows["viewers"]["previous"], 200)
        self.assertIsNone(rows["netFollowers"]["current"])
        self.assertAlmostEqual(
            account["comparison"]["engagementRate"]["current"], 75.0)
        self.assertIsNone(account["comparison"]["engagementRate"]["previous"])
        self.assertIn("Último post no feed:",
                      account["comparison"]["context"])
        self.assertIn("Histórico de 28 dias incompleto",
                      account["comparison"]["context"])

        follower_rows = account["splits"]["followerType"]["rows"]
        self.assertEqual([(row["label"], row["value"]) for row in follower_rows],
                         [("Seguidores", 600), ("Não seguidores", 400)])
        self.assertAlmostEqual(follower_rows[0]["share"], 60.0)
        self.assertEqual(account["splits"]["followerType"]["base"], 1000)
        views_rows = account["splits"]["viewsByContent"]["rows"]
        self.assertEqual([(row["label"], row["value"]) for row in views_rows],
                         [("Carrossel", 900), ("Stories", 300)])
        self.assertAlmostEqual(views_rows[0]["share"], 75.0)
        inter_rows = account["splits"]["interactionsByContent"]["rows"]
        self.assertEqual([(row["label"], row["value"]) for row in inter_rows],
                         [("Carrossel", 23)])
        self.assertAlmostEqual(inter_rows[0]["share"], 100.0)

        top = account["topContent"]["rows"]
        self.assertEqual([(row["label"], row["views"]) for row in top],
                         [("Capas", 900), ("Story Quem Somos", 300)])
        self.assertEqual(top[0]["since"], wall + 1 - 28 * 86400)
        self.assertIn("Ganhos a partir de", account["topContent"]["note"])
        best = account["bestPosts"]["rows"]
        self.assertEqual(len(best), 1)
        self.assertEqual(best[0]["label"], "Capas")
        self.assertEqual(best[0]["views"], 1000)
        self.assertEqual(best[0]["interactions"], 30)
        self.assertEqual(best[0]["likes"], 20)
        self.assertEqual(best[0]["comments"], 3)
        self.assertEqual(best[0]["shares"], 4)
        self.assertEqual(best[0]["saved"], 2)
        self.assertEqual(best[0]["reposts"], 1)
        self.assertEqual(best[0]["profileVisits"], 17)
        self.assertEqual(best[0]["profileLinksTaps"], 5)
        self.assertEqual(best[0]["permalink"], "https://www.instagram.com/p/ABC/")
