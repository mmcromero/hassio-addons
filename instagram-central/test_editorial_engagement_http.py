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
