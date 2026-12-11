from io import BytesIO
from unittest import TestCase

from editorial_engagement_collect import RateLimited
from editorial_engagement_graph import GraphUnavailable, reader


class Response(BytesIO):
    def __init__(self, status, body, headers):
        super().__init__(body)
        self.status, self.headers = status, headers

    def getheader(self, name):
        return self.headers.get(name)


class GraphReadTests(TestCase):
    def bind(self, status=200, body=b'{"data":[]}', headers=None, *, mode="instagram"):
        requests = []

        class Fake:
            def __init__(self, host, timeout):
                requests.append((host, timeout))

            def request(self, *args, **kw):
                requests.append((args, kw))

            def getresponse(self):
                return Response(status, body, headers or {})

            def close(self):
                pass

        return reader(mode, "v27.0", "synthetic-test-token", {"123"},
                      connection=Fake, now=lambda: 0), requests

    def test_get_uses_fixed_host_and_bearer_only(self):
        get, calls = self.bind(mode="facebook")
        self.assertEqual(get("/123/insights", {"metric": "views"}), {"data": []})
        self.assertEqual(calls[0], ("graph.facebook.com", 12))
        args, kw = calls[1]
        self.assertEqual(args, ("GET", "/v27.0/123/insights?metric=views"))
        self.assertEqual(kw["headers"]["Authorization"], "Bearer synthetic-test-token")

    def test_invalid_paths_and_query_credentials_never_call_network(self):
        get, calls = self.bind()
        with self.assertRaises(ValueError):
            get("/456/insights", {"metric": "views"})
        with self.assertRaises(ValueError):
            get("/123/insights", {"metric": "views", "access_token": "secret"})
        with self.assertRaises(ValueError):
            get("/123/insights", {"metric": "views", "breakdown": "source"})
        with self.assertRaises(ValueError):
            get("/123/insights", {"metric": "views", "timeframe": "this_month"})
        with self.assertRaises(ValueError):
            get("/123/insights", {"metric": "profile_activity",
                                  "breakdown": "follower_type"})
        self.assertEqual(calls, [])

    def test_account_breakdown_and_demographics_timeframe_are_sent(self):
        get, calls = self.bind()
        self.assertEqual(get("/123/insights", {"metric": "views",
                                              "breakdown": "follower_type"}),
                         {"data": []})
        self.assertEqual(get("/123/insights",
                             {"metric": "engaged_audience_demographics",
                              "breakdown": "age", "timeframe": "this_month"}),
                         {"data": []})
        self.assertIn("breakdown=follower_type", calls[1][0][1])
        self.assertIn("timeframe=this_month", calls[3][0][1])

    def test_redirect_not_followed_and_response_limited(self):
        get, calls = self.bind(302, headers={"Location": "https://other.example"})
        with self.assertRaisesRegex(GraphUnavailable, "redirect refused"):
            get("/123/insights", {"metric": "views"})
        self.assertEqual(len(calls), 2)
        get, _ = self.bind(body=b" " * (1024 * 1024 + 1))
        with self.assertRaisesRegex(GraphUnavailable, "too large"):
            get("/123/insights", {"metric": "views"})

    def test_http_and_graph_throttling(self):
        for get, wait in ((self.bind(429, headers={"Retry-After": "120"})[0], 120),
                          (self.bind(400, b'{"error":{"code":4}}')[0], 900),
                          (self.bind(429, headers={
                              "Retry-After": "Thu, 01 Jan 1970 00:02:30 GMT"
                          })[0], 150)):
            with self.assertRaises(RateLimited) as ctx:
                get("/123/insights", {"metric": "views"})
            self.assertEqual(ctx.exception.retry_after, wait)

    def test_provider_error_does_not_surface_body_or_token(self):
        get, _ = self.bind(403, b'{"error":{"message":"raw-private-body"}}')
        with self.assertRaises(GraphUnavailable) as ctx:
            get("/123/insights", {"metric": "views"})
        self.assertNotIn("raw-private-body", str(ctx.exception))
        self.assertNotIn("synthetic-test-token", str(ctx.exception))
